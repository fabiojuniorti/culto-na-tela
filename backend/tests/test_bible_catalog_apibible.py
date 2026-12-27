"""v0.9.0: catálogo livre ampliado, API.Bible com chave da igreja e importação.

A API.Bible é mockada com um servidor HTTP local fiel à documentação
(cabeçalho api-key, /bibles, /verses, /passages, /chapters, /search,
meta.fumsToken, copyright). Sem chave real disponível neste ambiente.
"""

import json
import re
import threading
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

from fastapi.testclient import TestClient

from app.db.models import ApiBibleCache
from app.db.session import SessionLocal
from app.integrations.bible import apibible as apibible_module
from app.main import app

TEST_KEY = "chave-teste-da-igreja-123"
BIBLE_ID = "ara-teste-01"
COPYRIGHT = "Almeida Revista e Atualizada © Sociedade Bíblica do Brasil. Uso com permissão."

VERSES = {
    "PSA.23.1": ("O SENHOR é o meu pastor; nada me faltará.", None, "PSA.23.2"),
    "PSA.23.2": ("Ele me faz repousar em pastos verdejantes.", "PSA.23.1", None),
    "JHN.3.15": ("Para que todo o que nele crê tenha a vida eterna.", None, "JHN.3.16"),
    "JHN.3.16": (
        "Porque Deus amou ao mundo de tal maneira que deu o seu Filho unigênito.",
        "JHN.3.15", "JHN.3.17",
    ),
    "JHN.3.17": (
        "Porque Deus enviou o seu Filho ao mundo não para condenar o mundo.",
        "JHN.3.16", "JHN.3.18",
    ),
    "JHN.3.18": ("Quem nele crê não é condenado.", "JHN.3.17", "JHN.4.1"),
    "JHN.4.1": ("Quando Jesus soube que os fariseus tinham ouvido.", "JHN.3.18", None),
    "JHN.10.11": ("Eu sou o bom pastor. O bom pastor dá a vida pelas ovelhas.", None, None),
}


def _content(verse_ids: list[str]) -> str:
    parts = []
    for verse_id in verse_ids:
        book, chapter, verse = verse_id.split(".")
        text = VERSES[verse_id][0]
        parts.append(
            f'<p class="p"><span data-number="{verse}" '
            f'data-sid="{book} {chapter}:{verse}" class="v">{verse}</span>{text}</p>'
        )
    return "".join(parts)


class _MockApiBible(BaseHTTPRequestHandler):
    hits: dict[str, int] = {}

    def _send(self, status: int, payload: dict) -> None:
        raw = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self) -> None:  # noqa: N802 - nome da stdlib
        parsed = urlparse(self.path)
        path = parsed.path
        type(self).hits[path] = type(self).hits.get(path, 0) + 1
        key = self.headers.get("api-key", "")
        if key == "chave-limite-429":
            return self._send(429, {"error": "Too Many Requests"})
        if key != TEST_KEY:
            return self._send(401, {"error": "Unauthorized"})
        meta = {"fumsToken": "token-fums-teste"}
        if path == "/v1/bibles":
            assert parse_qs(parsed.query).get("language") == ["por"]
            return self._send(200, {"data": [{
                "id": BIBLE_ID, "name": "Almeida Revista e Atualizada",
                "abbreviation": "ARA", "language": {"id": "por", "name": "Portuguese"},
                "copyright": COPYRIGHT, "info": "Versão de teste.",
            }], "meta": meta})
        match = re.match(rf"^/v1/bibles/{BIBLE_ID}/verses/([A-Z0-9.]+)$", path)
        if match and match.group(1) in VERSES:
            verse_id = match.group(1)
            book, chapter, verse = verse_id.split(".")
            _, previous, following = VERSES[verse_id]
            return self._send(200, {"data": {
                "id": verse_id, "bookId": book, "chapterId": f"{book}.{chapter}",
                "reference": f"{book} {chapter}:{verse}",
                "content": _content([verse_id]), "verseCount": 1,
                "copyright": COPYRIGHT,
                "previous": {"id": previous} if previous else {"id": f"{book}.intro.0"},
                "next": {"id": following} if following else None,
            }, "meta": meta})
        match = re.match(rf"^/v1/bibles/{BIBLE_ID}/passages/([A-Z0-9.]+)-([A-Z0-9.]+)$", path)
        if match:
            ids = [match.group(1), match.group(2)]
            return self._send(200, {"data": {
                "id": f"{ids[0]}-{ids[1]}", "content": _content(ids),
                "verseCount": 2, "copyright": COPYRIGHT,
            }, "meta": meta})
        match = re.match(rf"^/v1/bibles/{BIBLE_ID}/chapters/([A-Z0-9.]+)$", path)
        if match and match.group(1) in ("JHN.3", "PSA.23"):
            chapter_id = match.group(1)
            ids = [vid for vid in VERSES if vid.rsplit(".", 1)[0] == chapter_id]
            ids.sort(key=lambda vid: int(vid.rsplit(".", 1)[1]))
            following = {"JHN.3": "JHN.4", "PSA.23": "PSA.24"}[chapter_id]
            return self._send(200, {"data": {
                "id": chapter_id, "content": _content(ids),
                "verseCount": len(ids), "copyright": COPYRIGHT,
                "previous": None, "next": {"id": following},
            }, "meta": meta})
        if path == f"/v1/bibles/{BIBLE_ID}/search":
            return self._send(200, {"data": {
                "query": "pastor", "total": 2,
                "verses": [
                    {"id": "PSA.23.1", "text": VERSES["PSA.23.1"][0]},
                    {"id": "JHN.10.11", "text": VERSES["JHN.10.11"][0]},
                ],
                "passages": [],
            }, "meta": meta})
        return self._send(404, {"error": "Not Found"})

    def log_message(self, *args: object) -> None:
        pass


def _serve_mock(monkeypatch) -> HTTPServer:
    for name in ("NO_PROXY", "no_proxy"):
        monkeypatch.setenv(name, "127.0.0.1,localhost")
    _MockApiBible.hits = {}
    server = HTTPServer(("127.0.0.1", 0), _MockApiBible)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}/v1"
    monkeypatch.setattr(
        apibible_module, "get_settings",
        lambda: SimpleNamespace(apibible_base_url=base),
    )
    return server


def _connect(client: TestClient) -> str:
    client.delete("/api/bible/apibible/key")
    saved = client.put("/api/bible/apibible/key", json={"api_key": TEST_KEY})
    assert saved.status_code == 200, saved.text
    assert TEST_KEY not in saved.text  # a chave nunca volta ao frontend
    assert saved.json()["configured"] is True
    tested = client.post("/api/bible/apibible/test")
    assert tested.status_code == 200, tested.text
    versions = tested.json()["versions"]
    assert [v["abbreviation"] for v in versions] == ["ARA"]
    assert versions[0]["copyright"] == COPYRIGHT
    return versions[0]["code"]


def test_free_catalog_has_seven_versions_with_licenses() -> None:
    with TestClient(app) as client:
        catalog = client.get("/api/bible/catalog").json()
    free = {entry["code"]: entry for entry in catalog if entry["kind"] == "free"}
    assert set(free) == {"BLIVRE", "ALM1911", "ONBV", "BDL", "BPM", "BLT", "TFTP"}
    assert free["ALM1911"]["downloadable"] is True
    assert "arc1911" in free["ALM1911"]["source_url"]
    assert free["ONBV"]["license_name"].endswith("(CC BY-SA 4.0)")
    assert free["BPM"]["draft"] is True
    assert free["BPM"]["completeness"] == "completa+adicionais"
    assert free["BLT"]["completeness"] == "novo-testamento"
    assert free["TFTP"]["completeness"] == "novo-testamento"
    for entry in free.values():
        assert entry["attribution"] and entry["license_name"]


def test_apibible_key_test_reference_search_navigate_and_cache(monkeypatch) -> None:
    server = _serve_mock(monkeypatch)
    try:
        with TestClient(app) as client:
            code = _connect(client)
            assert code == f"API:{BIBLE_ID}"

            passage = client.get(f"/api/bible/{code}/reference", params={"q": "Jo 3:16"})
            assert passage.status_code == 200, passage.text
            body = passage.json()
            assert body["reference"] == "João 3:16"
            assert body["version_name"] == "ARA"
            assert "Porque Deus amou" in body["text"]
            assert body["attribution"] == COPYRIGHT
            assert body["fums_token"] == "token-fums-teste"
            assert body["has_previous"] is True and body["has_next"] is True

            # Cache: segunda leitura não chama a API de novo.
            hits_before = dict(_MockApiBible.hits)
            again = client.get(f"/api/bible/{code}/reference", params={"q": "Jo 3:16"})
            assert again.status_code == 200
            assert _MockApiBible.hits == hits_before

            following = client.get(
                f"/api/bible/{code}/navigate",
                params={"book": "João", "chapter": 3, "verse_start": 16,
                        "verse_count": 1, "direction": "next"},
            )
            assert following.json()["reference"] == "João 3:17"

            faixa = client.get(f"/api/bible/{code}/reference", params={"q": "Jo 3:16-17"})
            assert faixa.json()["reference"] == "João 3:16-17"
            assert faixa.json()["verse_count"] == 2

            capitulo = client.get(f"/api/bible/{code}/reference", params={"q": "Salmos 23"})
            assert capitulo.json()["mode"] == "chapter"
            assert capitulo.json()["reference"] == "Salmos 23"

            results = client.get(f"/api/bible/{code}/search", params={"q": "pastor"})
            assert results.status_code == 200
            refs = [item["reference"] for item in results.json()]
            assert refs == ["Salmos 23:1", "João 10:11"]
            assert results.json()[0]["fums_token"] == "token-fums-teste"
    finally:
        server.shutdown()


def test_apibible_errors_in_portuguese(monkeypatch) -> None:
    server = _serve_mock(monkeypatch)
    try:
        with TestClient(app) as client:
            client.delete("/api/bible/apibible/key")
            client.put("/api/bible/apibible/key", json={"api_key": "chave-errada-000"})
            invalid = client.post("/api/bible/apibible/test")
            assert invalid.status_code == 502
            assert "recusou a chave" in invalid.json()["detail"]

            client.put("/api/bible/apibible/key", json={"api_key": "chave-limite-429"})
            limited = client.post("/api/bible/apibible/test")
            assert limited.status_code == 502
            assert "Limite de chamadas" in limited.json()["detail"]

            client.delete("/api/bible/apibible/key")
            status = client.get("/api/bible/apibible/status").json()
            assert status["configured"] is False
            assert status["versions"] == [] and status["cache_entries"] == 0
    finally:
        server.shutdown()


def test_apibible_expired_cache_warns_when_offline(monkeypatch) -> None:
    server = _serve_mock(monkeypatch)
    with TestClient(app) as client:
        code = _connect(client)
        first = client.get(f"/api/bible/{code}/reference", params={"q": "Jo 3:16"})
        assert first.json()["cache_expired"] is False
        # Vence o cache e derruba a API: serve com aviso, sem travar.
        with SessionLocal() as db:
            for row in db.query(ApiBibleCache).all():
                row.expires_at = datetime.now(UTC) - timedelta(days=1)
            db.commit()
        server.shutdown()
        offline = client.get(f"/api/bible/{code}/reference", params={"q": "Jo 3:16"})
        assert offline.status_code == 200, offline.text
        assert offline.json()["cache_expired"] is True
        assert "cache vencido" in offline.json()["cache_warning"]


def _usfx(books: dict[str, dict[int, list[str]]]) -> bytes:
    parts = ['<?xml version="1.0" encoding="utf-8"?><usfx>']
    for book_id, chapters in books.items():
        parts.append(f'<book id="{book_id}">')
        for chapter, texts in chapters.items():
            parts.append(f'<c id="{chapter}" /><p style="p">')
            for verse, text in enumerate(texts, start=1):
                parts.append(f'<v id="{verse}" />{text}<ve />')
            parts.append("</p>")
        parts.append("</book>")
    parts.append("</usfx>")
    return "".join(parts).encode()


def test_import_usfx_and_new_testament_only_message() -> None:
    filler = [f"Versículo de enchimento {index}." for index in range(1, 121)]
    payload = _usfx({
        "JHN": {3: filler[:20] + ["Porque Deus amou ao mundo."]},
        "TOB": {1: filler},
    })
    with TestClient(app) as client:
        refused = client.post(
            "/api/bible/import",
            files={"file": ("versao.usfx.xml", payload, "application/xml")},
            data={"name": "Versão da Igreja", "abbreviation": "VDI",
                  "confirm_rights": "false"},
        )
        assert refused.status_code == 422
        assert "direito de usar" in refused.json()["detail"]

        imported = client.post(
            "/api/bible/import",
            files={"file": ("versao.usfx.xml", payload, "application/xml")},
            data={"name": "Versão da Igreja", "abbreviation": "VDI",
                  "license_name": "Licença da igreja",
                  "attribution": "Versão da Igreja — uso local.",
                  "confirm_rights": "true"},
        )
        assert imported.status_code == 200, imported.text
        assert imported.json()["code"] == "IMP-VDI"

        # Livro adicional importado é buscável e navegável.
        tobias = client.get("/api/bible/IMP-VDI/reference", params={"q": "Tobias 1:1"})
        assert tobias.status_code == 200, tobias.text
        assert tobias.json()["reference"] == "Tobias 1:1"

        catalog = client.get("/api/bible/catalog").json()
        entry = next(item for item in catalog if item["code"] == "IMP-VDI")
        assert entry["kind"] == "imported"
        assert entry["completeness"] == "completa+adicionais"

        removed = client.delete("/api/bible/IMP-VDI")
        assert removed.status_code == 204
        catalog = client.get("/api/bible/catalog").json()
        assert all(item["code"] != "IMP-VDI" for item in catalog)


def test_new_testament_only_version_explains_old_testament() -> None:
    payload = _usfx({"JHN": {3: [f"Texto {i}." for i in range(1, 130)]}})
    with TestClient(app) as client:
        imported = client.post(
            "/api/bible/import",
            files={"file": ("nt.usfx.xml", payload, "application/xml")},
            data={"name": "Só NT", "abbreviation": "SNT", "confirm_rights": "true"},
        )
        assert imported.status_code == 200, imported.text
        salmo = client.get("/api/bible/IMP-SNT/reference", params={"q": "Salmos 23:1"})
        assert salmo.status_code == 404
        assert "só o Novo Testamento" in salmo.json()["detail"]
        client.delete("/api/bible/IMP-SNT")
