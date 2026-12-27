"""Download da Bíblia: fonte USFX, erro tratado e vínculo do louvor."""

import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

from fastapi.testclient import TestClient

from app.api import routes
from app.main import app


def _no_proxy(monkeypatch) -> None:
    # Ambiente de teste pode ter proxy/no_proxy que o httpx não parseia.
    for name in ("NO_PROXY", "no_proxy"):
        monkeypatch.setenv(name, "127.0.0.1,localhost")


def _usfx_payload() -> bytes:
    parts = ['<?xml version="1.0" encoding="utf-8"?><usfx>']
    # Preenchimento: Gênesis com capítulos/versículos suficientes (>1000).
    parts.append('<book id="GEN">')
    for chapter in range(1, 51):
        parts.append(f'<c id="{chapter}" /><p style="p">')
        for verse in range(1, 31):
            parts.append(
                f'<v id="{verse}" bcv="GEN.{chapter}.{verse}" />'
                f"Texto de Gênesis {chapter}:{verse}.<ve />"
            )
        parts.append("</p>")
    parts.append("</book>")
    parts.append(
        '<book id="PSA"><c id="23" /><p style="p">'
        '<v id="1" bcv="PSA.23.1" />O SENHOR é meu pastor, nada me faltará.<ve />'
        "</p></book>"
        '<book id="JHN"><c id="3" /><p style="p">'
        '<v id="16" bcv="JHN.3.16" />Porque Deus amou ao mundo de tal maneira.<ve />'
        "</p></book></usfx>"
    )
    return "".join(parts).encode("utf-8")


def _serve(payload: bytes) -> tuple[HTTPServer, str]:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802 - nome da stdlib
            self.send_response(200)
            self.send_header("Content-Type", "application/xml")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *args: object) -> None:
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_port}/por-blivre.usfx.xml"


def _catalog(url: str) -> list[dict]:
    return [
        {
            "code": "BLIVRE",
            "name": "Bíblia Livre",
            "language": "pt-BR",
            "license_name": "CC BY 3.0 BR",
            "attribution": "Bíblia Livre — crédito de teste.",
            "source_url": url,
            "source_format": "usfx",
            "downloadable": True,
        }
    ]


def test_download_bible_usfx_and_reference(monkeypatch) -> None:
    _no_proxy(monkeypatch)
    server, url = _serve(_usfx_payload())
    monkeypatch.setattr(routes, "free_bible_catalog", lambda: _catalog(url))
    try:
        with TestClient(app) as client:
            result = client.post("/api/bible/BLIVRE/download")
            assert result.status_code == 200, result.text
            assert result.json()["verse_count"] >= 1000
            passage = client.get("/api/bible/BLIVRE/reference", params={"q": "Jo 3:16"})
            assert passage.status_code == 200
            assert "Porque Deus amou" in passage.json()["text"]
            salmo = client.get("/api/bible/BLIVRE/reference", params={"q": "Salmos 23:1"})
            assert "meu pastor" in salmo.json()["text"]
    finally:
        server.shutdown()


def test_download_bible_source_down_is_actionable_not_500(monkeypatch) -> None:
    _no_proxy(monkeypatch)
    monkeypatch.setattr(
        routes, "free_bible_catalog", lambda: _catalog("http://127.0.0.1:9/fora.xml")
    )
    with TestClient(app) as client:
        result = client.post("/api/bible/BLIVRE/download")
        assert result.status_code == 502
        detail = result.json()["detail"]
        assert "Baixar de novo" in detail
        assert "500" not in detail


def test_download_bible_broken_file_is_actionable(monkeypatch) -> None:
    _no_proxy(monkeypatch)
    server, url = _serve(b"<usfx><book")
    monkeypatch.setattr(routes, "free_bible_catalog", lambda: _catalog(url))
    try:
        with TestClient(app) as client:
            result = client.post("/api/bible/BLIVRE/download")
            assert result.status_code == 502
            assert "formato inesperado" in result.json()["detail"]
    finally:
        server.shutdown()


def test_update_song_external_id_relinks_track() -> None:
    with TestClient(app) as client:
        created = client.post(
            "/api/songs",
            json={
                "title": "Lugar Secreto",
                "artist": "Gabriela Rocha",
                "duration_seconds": 422.3,
                "source": "spotify",
                "external_id": "versao-album",
            },
        )
        assert created.status_code == 201
        song_id = created.json()["id"]
        updated = client.patch(
            f"/api/songs/{song_id}", json={"external_id": "versao-single"}
        )
        assert updated.status_code == 200
        assert updated.json()["external_id"] == "versao-single"
