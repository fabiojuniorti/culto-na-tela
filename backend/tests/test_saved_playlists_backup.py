"""Playlists salvas (v0.10.0) e backup/restauração da data/."""

import io
import zipfile

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from app.core.config import get_settings
from app.db.models import Base
from app.db.session import ensure_playlist_columns
from app.main import app
from app.services.playlists import ensure_default_playlist


def _song(client: TestClient, title: str) -> dict:
    response = client.post(
        "/api/songs", json={"title": title, "artist": "Equipe", "duration_seconds": 180}
    )
    assert response.status_code == 201
    return response.json()


def _active(client: TestClient) -> dict:
    return [p for p in client.get("/api/playlists").json() if p["active"]][0]


def test_saved_playlists_crud_same_song_and_active_persists() -> None:
    with TestClient(app) as client:
        first = _song(client, "Salvas Alfa")
        second = _song(client, "Salvas Beta")
        original_active = _active(client)

        created = client.post("/api/playlists", json={"name": "Lista de Teste A"})
        assert created.status_code == 201
        playlist_a = created.json()
        assert playlist_a["song_ids"] == []
        assert playlist_a["active"] is False  # criar não troca a ativa sozinho

        # Mesmo louvor em duas playlists, sem duplicar na mesma.
        for _ in range(2):
            added = client.post(
                f"/api/playlists/{playlist_a['id']}/songs",
                json={"song_id": first["id"]},
            ).json()
        assert added["song_ids"] == [first["id"]]
        assert first["id"] in _active(client)["song_ids"]

        # Renomear, duplicar (com a sequência) e ativar persistem.
        renamed = client.patch(
            f"/api/playlists/{playlist_a['id']}", json={"name": "Lista Renomeada"}
        ).json()
        assert renamed["name"] == "Lista Renomeada"
        copy = client.post(
            f"/api/playlists/{playlist_a['id']}/duplicate", json={}
        ).json()
        assert copy["name"] == "Cópia de Lista Renomeada"
        assert copy["song_ids"] == [first["id"]]
        client.post(
            f"/api/playlists/{copy['id']}/songs", json={"song_id": second["id"]}
        )
        reordered = client.post(
            f"/api/playlists/{copy['id']}/reorder",
            json={"song_ids": [second["id"], first["id"]]},
        ).json()
        assert reordered["song_ids"] == [second["id"], first["id"]]

        activated = client.post(f"/api/playlists/{copy['id']}/activate").json()
        assert activated["active"] is True
        assert _active(client)["id"] == copy["id"]

        # Remover da playlist ativa não apaga da biblioteca nem da outra.
        removed = client.delete(
            f"/api/playlists/{copy['id']}/songs/{first['id']}"
        ).json()
        assert removed["song_ids"] == [second["id"]]
        library_ids = {s["id"] for s in client.get("/api/songs").json()}
        assert first["id"] in library_ids
        other = [
            p for p in client.get("/api/playlists").json() if p["id"] == playlist_a["id"]
        ][0]
        assert other["song_ids"] == [first["id"]]

        # Excluir a ativa troca para outra; louvores continuam na biblioteca.
        assert client.delete(f"/api/playlists/{copy['id']}").status_code == 204
        assert _active(client)["id"] != copy["id"]
        assert first["id"] in {s["id"] for s in client.get("/api/songs").json()}

        # Volta para a ativa original para não bagunçar os demais testes.
        client.post(f"/api/playlists/{original_active['id']}/activate")
        client.delete(f"/api/playlists/{playlist_a['id']}")


def test_migration_v091_sequence_becomes_playlist_atual(tmp_path) -> None:
    """Banco v0.9.1 (sequência única) migra idempotente, sem pré-listas."""
    engine = create_engine(f"sqlite:///{tmp_path / 'v091.db'}")
    with engine.begin() as connection:
        connection.execute(
            text(
                "CREATE TABLE songs (id INTEGER PRIMARY KEY, title VARCHAR(300), "
                "artist VARCHAR(300), album VARCHAR(300), duration_seconds FLOAT, "
                "source VARCHAR(80), external_id VARCHAR(300), "
                "sort_order INTEGER NOT NULL DEFAULT 0, created_at DATETIME)"
            )
        )
        connection.execute(
            text(
                "CREATE TABLE settings (key VARCHAR(160) PRIMARY KEY, "
                "value_json TEXT, updated_at DATETIME)"
            )
        )
        connection.execute(
            text(
                "INSERT INTO songs VALUES "
                "(1, 'Segundo', 'A', '', 100, 'local', NULL, 2, '2026-12-20'),"
                "(2, 'Primeiro', 'B', '', 100, 'spotify', 'x1', 1, '2026-12-21')"
            )
        )
        connection.execute(
            text(
                "INSERT INTO settings VALUES "
                "('app_settings', '{\"lyricLeadSeconds\": 0.5}', '2026-12-20')"
            )
        )
    Base.metadata.create_all(bind=engine)
    ensure_playlist_columns(engine)
    session_factory = sessionmaker(bind=engine)
    with session_factory() as db:
        active = ensure_default_playlist(db)
        again = ensure_default_playlist(db)  # idempotente
        assert active.id == again.id
        assert active.name == "Playlist atual"
    with engine.connect() as connection:
        playlists = connection.execute(
            text("SELECT name FROM playlists ORDER BY id")
        ).all()
        assert playlists == [("Playlist atual",)]  # nenhuma pré-lista temática
        items = connection.execute(
            text(
                "SELECT s.title, i.position FROM playlist_items i "
                "JOIN songs s ON s.id = i.song_id ORDER BY i.position"
            )
        ).all()
        assert items == [("Primeiro", 1), ("Segundo", 2)]
        saved = connection.execute(
            text("SELECT value_json FROM settings WHERE key = 'app_settings'")
        ).scalar()
        assert "lyricLeadSeconds" in saved


def test_backup_round_trip_and_invalid_zip() -> None:
    with TestClient(app) as client:
        marker = _song(client, "Backup Marcador")
        media = get_settings().media_path
        media.mkdir(parents=True, exist_ok=True)
        (media / "backup-teste.txt").write_text("fundo de teste", encoding="utf-8")

        download = client.get("/api/backup/download")
        assert download.status_code == 200
        assert "attachment" in download.headers["content-disposition"]
        content = download.content
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            names = archive.namelist()
        assert "manifest.json" in names
        assert "plataforma.db" in names
        assert "media/backup-teste.txt" in names

        inspected = client.post(
            "/api/backup/inspect",
            files={"file": ("backup.zip", content, "application/zip")},
        )
        assert inspected.status_code == 200
        manifest = inspected.json()["manifest"]
        assert manifest["app_version"] == "0.11.1"
        assert "Spotify" in manifest["warning"]

        # Muda o estado depois do backup e restaura: volta ao marcador.
        extra = _song(client, "Backup Extra Depois")
        (media / "backup-teste.txt").unlink()
        restored = client.post(
            "/api/backup/restore",
            files={"file": ("backup.zip", content, "application/zip")},
        )
        assert restored.status_code == 200
        assert restored.json()["pre_restore_backup"].startswith("backups/")
        titles = {s["title"] for s in client.get("/api/songs").json()}
        assert marker["title"] in titles
        assert extra["title"] not in titles
        assert (media / "backup-teste.txt").exists()
        backups = list((get_settings().data_path / "backups").glob("pre-*.zip"))
        assert backups  # estado anterior guardado automaticamente

        # ZIP inválido e com path traversal: recusado sem tocar nos dados.
        for bad in (b"nao e zip", _traversal_zip()):
            response = client.post(
                "/api/backup/restore",
                files={"file": ("ruim.zip", bad, "application/zip")},
            )
            assert response.status_code == 422
        titles = {s["title"] for s in client.get("/api/songs").json()}
        assert marker["title"] in titles


def _traversal_zip() -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("manifest.json", "{}")
        archive.writestr("plataforma.db", b"x")
        archive.writestr("../fora.txt", "não")
    return buffer.getvalue()
