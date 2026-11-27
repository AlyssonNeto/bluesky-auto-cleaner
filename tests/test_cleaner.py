import contextlib
from datetime import datetime, timezone
import io
import json
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlsplit

from cleaner import (ApiError, CleanerError, Client, Config, NoRedirect, POST,
                     REPOST, clean, https_origin, main)

NOW = datetime(2026, 11, 27, tzinfo=timezone.utc)
DID = "did:plc:example"


def record(key="old", collection=POST, date="2025-01-01T00:00:00Z", reply=False):
    value = {"$type": collection, "createdAt": date, "text": "NÃO PUBLICAR"}
    if reply:
        value["reply"] = {"root": {}, "parent": {}}
    return {"uri": f"at://{DID}/{collection}/{key}", "cid": "version-1", "value": value}


def fake_client(records, pinned=None):
    client = Mock(did=DID)
    client.pinned.return_value = pinned
    client.head.return_value = "commit-1"
    client.records.side_effect = lambda collection: [r for r in records if r["value"]["$type"] == collection]
    return client


class RulesTests(unittest.TestCase):
    def test_dry_run_never_deletes_and_counts_all_types(self):
        client = fake_client([record(), record("reply", reply=True), record("repost", REPOST)])
        result = clean(client, Config(replies=True, reposts=True), now=NOW)
        self.assertEqual(result["elegiveis"], 3)
        self.assertEqual([result[k] for k in ("posts", "respostas", "reposts")], [1, 1, 1])
        client.delete.assert_not_called()

    def test_default_keeps_replies_and_reposts(self):
        client = fake_client([record(), record("reply", reply=True), record("repost", REPOST)])
        self.assertEqual(clean(client, Config(), now=NOW)["elegiveis"], 1)

    def test_retention_boundary_invalid_and_future_dates(self):
        dates = ["2026-10-28T00:00:00Z", "2026-10-27T23:59:59Z", "invalid",
                 "2027-01-01T00:00:00Z", "2025-01-01T00:00:00", None,
                 "2026-10-28T01:00:00+01:00"]
        client = fake_client([record(str(i), date=d) for i, d in enumerate(dates)])
        self.assertEqual(clean(client, Config(), now=NOW)["elegiveis"], 1)

    def test_pinned_post_preserved(self):
        old = record()
        client = fake_client([old], pinned=old["uri"])
        self.assertEqual(clean(client, Config(), execute=True, now=NOW)["elegiveis"], 0)
        client.delete.assert_not_called()

    def test_pin_changed_during_scan(self):
        old = record()
        client = fake_client([old])
        client.pinned.side_effect = [None, old["uri"]]
        result = clean(client, Config(), execute=True, now=NOW)
        self.assertEqual(result["fixados_preservados"], 1)
        client.delete.assert_not_called()

    def test_profile_failure_stops_deletion(self):
        client = fake_client([record()])
        client.pinned.side_effect = ApiError(503, "Unavailable")
        with self.assertRaises(ApiError):
            clean(client, Config(), execute=True, now=NOW)
        client.delete.assert_not_called()

    def test_later_page_failure_stops_all_deletion(self):
        client = fake_client([])
        def pages(collection):
            yield record()
            raise CleanerError("Página indisponível")
        client.records.side_effect = pages
        with self.assertRaises(CleanerError):
            clean(client, Config(), execute=True, now=NOW)
        client.delete.assert_not_called()

    def test_limit_and_duplicate_records(self):
        client = fake_client([record(), record(), record("second")])
        result = clean(client, Config(max_deletions=1), execute=True, now=NOW)
        self.assertEqual(result["analisados"], 2)
        self.assertEqual(result["elegiveis"], 2)
        self.assertEqual(result["excluidos"], 1)
        client.delete.assert_called_once_with(record(), POST, "commit-1")

    def test_wrong_account_and_invalid_key_refused(self):
        for uri in ("at://did:plc:other/" + POST + "/x", f"at://{DID}/{POST}/../x"):
            item = record()
            item["uri"] = uri
            client = fake_client([item])
            with self.assertRaises(CleanerError):
                clean(client, Config(), execute=True, now=NOW)
            client.delete.assert_not_called()

    def test_all_categories_disabled(self):
        client = fake_client([record()])
        self.assertEqual(clean(client, Config(posts=False), now=NOW)["elegiveis"], 0)
        client.records.assert_not_called()

    def test_invalid_configuration(self):
        for env in ({"RETENCAO_DIAS": "0"}, {"RETENCAO_DIAS": "-1"},
                    {"RETENCAO_DIAS": "abc"}, {"EXCLUIR_POSTS": "sim"},
                    {"LIMITE_EXCLUSOES": "1001"}):
            with self.assertRaises(CleanerError):
                Config.from_env(env)


class ApiTests(unittest.TestCase):
    def test_pagination_does_not_stop_at_recent_records(self):
        client = Client()
        client.did = DID
        client.request = Mock(side_effect=[
            {"records": [record("new", date="2026-11-26T00:00:00Z")], "cursor": "next"},
            {"records": [record()]},
        ])
        self.assertEqual(len(list(client.records(POST))), 2)
        self.assertEqual(client.request.call_args.kwargs["params"]["cursor"], "next")

    def test_repeated_cursor_rejected(self):
        client = Client()
        client.request = Mock(return_value={"records": [], "cursor": "same"})
        with self.assertRaises(CleanerError):
            list(client.records(POST))

    def test_only_missing_profile_is_treated_as_no_pin(self):
        client = Client()
        client.request = Mock(side_effect=ApiError(400, "RecordNotFound"))
        self.assertIsNone(client.pinned())
        client.request.side_effect = ApiError(401, "AuthenticationRequired")
        with self.assertRaises(ApiError):
            client.pinned()

    def test_delete_uses_record_and_commit_guards(self):
        client = Client(sleep=Mock())
        client.did = DID
        client.request = Mock(return_value={})
        client.delete(record(), POST, "head-cid")
        body = client.request.call_args.kwargs["body"]
        self.assertEqual(body, {"repo": DID, "collection": POST, "rkey": "old",
                                "swapRecord": "version-1", "swapCommit": "head-cid"})

    def test_login_uses_pds_from_validated_session(self):
        client = Client()
        client.request = Mock(return_value={"did": DID, "accessJwt": "fake-session",
            "didDoc": {"id": DID, "service": [{"id": "#atproto_pds",
                "type": "AtprotoPersonalDataServer", "serviceEndpoint": "https://example.test"}]}})
        client.login("example.test", "fake-password")
        self.assertEqual(client.service, "https://example.test")
        self.assertEqual(client.did, DID)

    def test_https_and_no_redirects(self):
        for url in ("http://example.test", "https://user:password@example.test", "https://example.test/path"):
            with self.assertRaises(CleanerError):
                https_origin(url)
        self.assertIsNone(NoRedirect().redirect_request(None, None, 302, "", {}, "https://other.test"))

    def test_get_retries_429_and_encodes_cursor(self):
        response = Mock()
        response.__enter__ = Mock(return_value=response)
        response.__exit__ = Mock(return_value=False)
        response.read.return_value = b'{"records": []}'
        opener = Mock()
        opener.open.side_effect = [HTTPError("https://example.test", 429, "", {"Retry-After": "1"}, io.BytesIO(b'{}')), response]
        sleep = Mock()
        client = Client(opener=opener, sleep=sleep)
        self.assertEqual(client.request("com.atproto.repo.listRecords", {"cursor": "a&b"}), {"records": []})
        sleep.assert_called_once_with(1)
        request = opener.open.call_args.args[0]
        self.assertEqual(parse_qs(urlsplit(request.full_url).query)["cursor"], ["a&b"])

    def test_writes_not_retried_and_errors_do_not_leak(self):
        opener = Mock()
        opener.open.side_effect = HTTPError("https://example.test", 500, "secret", {},
                                           io.BytesIO(b'{"error":"PRIVATE","message":"secret"}'))
        client = Client(opener=opener)
        with self.assertRaises(ApiError) as caught:
            client.request("com.atproto.repo.deleteRecord", body={})
        self.assertNotIn("secret", str(caught.exception))
        self.assertNotIn("PRIVATE", str(caught.exception))
        self.assertEqual(opener.open.call_count, 1)

    def test_network_failure_is_sanitized(self):
        opener = Mock()
        opener.open.side_effect = URLError("secret")
        with self.assertRaises(CleanerError) as caught:
            Client(opener=opener).request("method")
        self.assertNotIn("secret", str(caught.exception))


class CliTests(unittest.TestCase):
    @patch.dict("os.environ", {}, clear=True)
    @patch("sys.argv", ["cleaner.py", "--execute"])
    @patch("cleaner.Client")
    def test_execute_requires_activation_before_login(self, client):
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(main(), 1)
        client.assert_not_called()

    @patch.dict("os.environ", {"BLUESKY_HANDLE": "example.test", "BLUESKY_APP_PASSWORD": "fake"}, clear=True)
    @patch("sys.argv", ["cleaner.py"])
    @patch("cleaner.Client")
    def test_end_to_end_simulation_outputs_counts_only(self, factory):
        client = fake_client([record()])
        factory.return_value = client
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            self.assertEqual(main(), 0)
        self.assertIn("SIMULAÇÃO", output.getvalue())
        self.assertNotIn("NÃO PUBLICAR", output.getvalue())
        self.assertNotIn(DID, output.getvalue())
        client.delete.assert_not_called()


if __name__ == "__main__":
    unittest.main()
