"""Demonstração offline: usa o motor real, mas nenhuma conta ou conexão."""

from datetime import datetime, timedelta, timezone
import json
from unittest.mock import Mock

from cleaner import Client, Config, POST, clean


def demonstration():
    now = datetime.now(timezone.utc)
    did = "did:plc:demonstracao"
    def post(key, days):
        return {"uri": f"at://{did}/{POST}/{key}", "cid": "cid-ficticio",
                "value": {"$type": POST, "createdAt": (now - timedelta(days=days)).isoformat()}}
    old, pinned, recent = post("antigo", 60), post("fixado", 60), post("recente", 1)
    client = Client()
    client.did = did
    # Simula getRecord e duas páginas de listRecords; não utiliza a rede.
    client.request = Mock(side_effect=[
        {"value": {"pinnedPost": {"uri": pinned["uri"], "cid": pinned["cid"]}}},
        {"records": [recent, pinned], "cursor": "pagina-2"},
        {"records": [old]},
    ])
    result = clean(client, Config(), now=now)
    if result["analisados"] != 3 or result["elegiveis"] != 1 or result.get("excluidos", 0):
        raise RuntimeError("Demonstração produziu resultado inesperado.")
    print("DEMONSTRAÇÃO: dados fictícios, nenhuma conexão ou exclusão.")
    print("3 posts analisados; 1 antigo elegível; fixado e recente preservados.")
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    demonstration()
