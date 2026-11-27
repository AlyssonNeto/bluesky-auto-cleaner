"""Limpeza conservadora do Bluesky, usando apenas a biblioteca padrão."""

import argparse
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import re
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

POST = "app.bsky.feed.post"
REPOST = "app.bsky.feed.repost"
PROFILE = "app.bsky.actor.profile"


class CleanerError(Exception):
    """Erro seguro para exibição pública (sem conteúdo recebido da API)."""


class ApiError(CleanerError):
    def __init__(self, status, code):
        self.status = status
        self.code = code
        super().__init__(f"API respondeu HTTP {status}. Verifique acesso e tente novamente.")


def boolean(env, name, default):
    value = env.get(name, "").strip().lower() or default
    if value not in ("true", "false"):
        raise CleanerError(f"{name}: use true ou false.")
    return value == "true"


def integer(env, name, default, maximum):
    value = env.get(name, "").strip() or str(default)
    if not re.fullmatch(r"[0-9]+", value) or not 1 <= int(value) <= maximum:
        raise CleanerError(f"{name}: use um inteiro entre 1 e {maximum}.")
    return int(value)


@dataclass(frozen=True)
class Config:
    days: int = 30
    posts: bool = True
    replies: bool = False
    reposts: bool = False
    max_deletions: int = 100

    @classmethod
    def from_env(cls, env):
        return cls(integer(env, "RETENCAO_DIAS", 30, 36500),
                   boolean(env, "EXCLUIR_POSTS", "true"),
                   boolean(env, "EXCLUIR_RESPOSTAS", "false"),
                   boolean(env, "EXCLUIR_REPOSTS", "false"),
                   integer(env, "LIMITE_EXCLUSOES", 100, 1000))


def https_origin(value):
    parsed = urlsplit(value)
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username
            or parsed.password or parsed.query or parsed.fragment
            or parsed.path not in ("", "/")):
        raise CleanerError("Servidor inválido: use uma origem HTTPS sem caminho.")
    return value.rstrip("/")


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # Nunca encaminhar senha ou Authorization para um redirecionamento.
        return None


class Client:
    def __init__(self, service="https://bsky.social", opener=None, sleep=time.sleep):
        self.service = https_origin(service)
        self.opener = opener or build_opener(NoRedirect())
        self.sleep = sleep
        self.token = None
        self.did = None

    def request(self, method, params=None, body=None):
        url = self.service + "/xrpc/" + method
        if params:
            url += "?" + urlencode(params)
        headers = {"Accept": "application/json", "User-Agent": "bluesky-auto-cleaner/1.0"}
        if self.token:
            headers["Authorization"] = "Bearer " + self.token
        data = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(body).encode("utf-8")
        for attempt in range(4):
            try:
                with self.opener.open(Request(url, data=data, headers=headers), timeout=30) as response:
                    raw = response.read()
                    result = json.loads(raw) if raw else {}
                    if not isinstance(result, dict):
                        raise CleanerError("Resposta inesperada da API; operação interrompida.")
                    return result
            except HTTPError as error:
                # Apenas leituras são repetidas automaticamente: uma escrita pode
                # ter sido concluída mesmo quando sua resposta se perdeu.
                if body is None and (error.code == 429 or error.code >= 500) and attempt < 3:
                    retry = error.headers.get("Retry-After", "")
                    if retry.isdigit() and int(retry) > 60:
                        raise CleanerError("Limite da API atingido. Tente novamente mais tarde.") from None
                    self.sleep(int(retry) if retry.isdigit() else 2 ** attempt)
                    continue
                try:
                    code = json.loads(error.read()).get("error", "")
                except (ValueError, AttributeError):
                    code = ""
                raise ApiError(error.code, code) from None
            except (URLError, TimeoutError, OSError):
                raise CleanerError("Falha de conexão. Operação interrompida; tente novamente mais tarde.") from None
            except ValueError:
                raise CleanerError("Resposta inválida da API; operação interrompida.") from None

    def login(self, identifier, password):
        if not identifier or not password:
            raise CleanerError("Cadastre BLUESKY_HANDLE e BLUESKY_APP_PASSWORD nos Secrets.")
        session = self.request("com.atproto.server.createSession",
                               body={"identifier": identifier, "password": password})
        did = session.get("did")
        token = session.get("accessJwt")
        if not isinstance(did, str) or not did.startswith("did:") or not isinstance(token, str) or not token:
            raise CleanerError("Sessão inválida retornada pelo servidor.")
        # A sessão indica o PDS que hospeda a conta (inclusive contas migradas).
        doc = session.get("didDoc", {})
        if doc.get("id") != did:
            raise CleanerError("Não foi possível confirmar o servidor da conta.")
        services = [s.get("serviceEndpoint") for s in doc.get("service", [])
                    if s.get("type") == "AtprotoPersonalDataServer"
                    and s.get("id") in ("#atproto_pds", did + "#atproto_pds")]
        if len(services) != 1 or not isinstance(services[0], str):
            raise CleanerError("Servidor da conta ausente ou ambíguo.")
        self.service = https_origin(services[0])
        self.did, self.token = did, token

    def records(self, collection):
        cursor = None
        seen = set()
        while True:
            params = {"repo": self.did, "collection": collection, "limit": 100}
            if cursor:
                params["cursor"] = cursor
            page = self.request("com.atproto.repo.listRecords", params=params)
            records = page.get("records")
            if not isinstance(records, list):
                raise CleanerError("Página inválida; nenhuma exclusão será iniciada.")
            yield from records
            cursor = page.get("cursor")
            if not cursor:
                return
            if not isinstance(cursor, str) or cursor in seen:
                raise CleanerError("Paginação repetida ou inválida; operação interrompida.")
            seen.add(cursor)

    def pinned(self):
        try:
            result = self.request("com.atproto.repo.getRecord", params={
                "repo": self.did, "collection": PROFILE, "rkey": "self"})
        except ApiError as error:
            if error.code == "RecordNotFound":
                return None
            raise
        value = result.get("value")
        if not isinstance(value, dict):
            raise CleanerError("Não foi possível verificar o post fixado.")
        pinned = value.get("pinnedPost")
        if pinned is None:
            return None
        if not isinstance(pinned, dict) or not isinstance(pinned.get("uri"), str):
            raise CleanerError("Referência de post fixado inválida.")
        return pinned["uri"]

    def head(self):
        result = self.request("com.atproto.sync.getLatestCommit", params={"did": self.did})
        if not isinstance(result.get("cid"), str) or not result["cid"]:
            raise CleanerError("Não foi possível verificar a versão da conta.")
        return result["cid"]

    def delete(self, record, collection, commit):
        rkey = record_key(record, self.did, collection)
        self.request("com.atproto.repo.deleteRecord", body={
            "repo": self.did, "collection": collection, "rkey": rkey,
            "swapRecord": record["cid"], "swapCommit": commit})
        self.sleep(0.5)


def record_key(record, did, collection):
    prefix = f"at://{did}/{collection}/"
    uri = record.get("uri", "")
    if not isinstance(uri, str) or not uri.startswith(prefix):
        raise CleanerError("Registro fora da conta ou coleção esperada.")
    key = uri[len(prefix):]
    if not re.fullmatch(r"[A-Za-z0-9._~:-]{1,512}", key) or key in (".", ".."):
        raise CleanerError("Chave de registro inválida.")
    if not isinstance(record.get("cid"), str) or not record["cid"]:
        raise CleanerError("Registro sem identificador de versão.")
    return key


def kind_if_eligible(record, collection, config, cutoff, pinned):
    if record["uri"] == pinned:
        return None
    value = record.get("value")
    if not isinstance(value, dict) or value.get("$type") != collection:
        return None
    try:
        created = datetime.fromisoformat(value["createdAt"].replace("Z", "+00:00"))
        if created.tzinfo is None or created >= cutoff:
            return None
    except (KeyError, TypeError, ValueError, AttributeError):
        return None
    if collection == REPOST:
        return "reposts" if config.reposts else None
    if "reply" in value:
        return "respostas" if config.replies else None
    return "posts" if config.posts else None


def clean(client, config, execute=False, now=None):
    now = now or datetime.now(timezone.utc)
    cutoff = now - timedelta(days=config.days)
    pinned = client.pinned()
    candidates = []
    seen = set()
    counts = Counter()
    collections = ([POST] if config.posts or config.replies else []) + ([REPOST] if config.reposts else [])
    # Ler todas as páginas antes de modificar o repositório evita deslocar a
    # paginação e impede exclusões quando uma página posterior falha.
    for collection in collections:
        for record in client.records(collection):
            record_key(record, client.did, collection)
            if record["uri"] in seen:
                continue
            seen.add(record["uri"])
            counts["analisados"] += 1
            kind = kind_if_eligible(record, collection, config, cutoff, pinned)
            if kind:
                counts[kind] += 1
                candidates.append((record, collection))
    counts["elegiveis"] = len(candidates)
    counts["nesta_execucao"] = min(len(candidates), config.max_deletions)
    for record, collection in candidates[:config.max_deletions]:
        if execute:
            commit = client.head()
            # Revalidar antes de cada exclusão, pois o fixado pode ter mudado.
            if record["uri"] == client.pinned():
                counts["fixados_preservados"] += 1
                continue
            # Se houver qualquer mudança após head(), a API recusa a exclusão.
            client.delete(record, collection, commit)
            counts["excluidos"] += 1
    return dict(counts)


def main():
    parser = argparse.ArgumentParser(description="Limpeza do Bluesky; simulação por padrão.")
    parser.add_argument("--execute", action="store_true", help="Excluir de fato (exige LIMPEZA_ATIVA=true).")
    args = parser.parse_args()
    try:
        config = Config.from_env(os.environ)
        if args.execute and not boolean(os.environ, "LIMPEZA_ATIVA", "false"):
            raise CleanerError("Exclusão desativada. Configure LIMPEZA_ATIVA=true após simular.")
        client = Client(os.environ.get("BLUESKY_SERVICE") or "https://bsky.social")
        client.login(os.environ.get("BLUESKY_HANDLE"), os.environ.get("BLUESKY_APP_PASSWORD"))
        result = clean(client, config, args.execute)
        mode = "EXCLUSÃO" if args.execute else "SIMULAÇÃO — nada foi excluído"
        summary = f"## {mode}\n\nRetenção: {config.days} dias.\n\n" + "\n".join(
            f"- {key}: {value}" for key, value in result.items()) + "\n"
        print(summary)
        if os.environ.get("GITHUB_STEP_SUMMARY"):
            with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf-8") as stream:
                stream.write(summary)
        return 0
    except CleanerError as error:
        print(f"Erro: {error}", file=sys.stderr)
        return 1
    except Exception:
        # Não publicar respostas, conteúdo de posts ou tokens em traceback.
        print("Erro inesperado; execução interrompida. Consulte o README.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
