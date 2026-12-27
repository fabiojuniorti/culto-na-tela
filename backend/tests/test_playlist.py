"""Playlist da plataforma: ordem persistente, reordenação e status da letra."""

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.db.session import ensure_playlist_columns
from app.main import app


def _create(client: TestClient, title: str) -> dict:
    response = client.post(
        "/api/songs", json={"title": title, "artist": "Equipe", "duration_seconds": 180}
    )
    assert response.status_code == 201
    return response.json()


def test_playlist_order_reorder_remove_and_lyric_status() -> None:
    with TestClient(app) as client:
        first = _create(client, "Playlist Alfa")
        second = _create(client, "Playlist Beta")
        third = _create(client, "Playlist Gama")

        # Cadastro manual entra no fim da sequência, posições 1..N.
        listed = client.get("/api/songs").json()
        mine = [s for s in listed if s["id"] in {first["id"], second["id"], third["id"]}]
        assert [s["title"] for s in mine] == [
            "Playlist Alfa",
            "Playlist Beta",
            "Playlist Gama",
        ]
        # Biblioteca vem por criação; position é a posição na playlist ativa.
        positions = sorted(s["position"] for s in listed)
        assert positions == list(range(1, len(listed) + 1))
        assert third["position"] == listed[-1]["position"]

        # Status da letra: sem letra -> texto puro -> LRC sincronizado.
        assert mine[0]["lyrics"] == []
        plain = client.post(
            f"/api/songs/{first['id']}/lyrics",
            json={"plain_text": "Linha um\nLinha dois", "source": "manual"},
        ).json()
        assert plain["lyrics"][0]["synced"] is False
        assert len(plain["lyrics"][0]["lines"]) == 2
        synced = client.post(
            f"/api/songs/{second['id']}/lyrics",
            json={"raw_lrc": "[00:01.00]Linha um\n[00:05.00]Linha dois"},
        ).json()
        assert synced["lyrics"][0]["synced"] is True

        # Reordenar persiste e a listagem já vem na nova sequência.
        ids = [s["id"] for s in listed]
        ids.remove(third["id"])
        ids.insert(0, third["id"])
        reordered = client.post("/api/songs/reorder", json={"song_ids": ids})
        assert reordered.status_code == 200
        assert reordered.json()[0]["id"] == third["id"]
        assert reordered.json()[0]["position"] == 1
        active = [p for p in client.get("/api/playlists").json() if p["active"]][0]
        assert active["song_ids"][0] == third["id"]

        # Ordem inválida (faltando louvor / duplicado) é recusada sem efeito.
        assert (
            client.post("/api/songs/reorder", json={"song_ids": ids[:-1]}).status_code
            == 422
        )
        assert (
            client.post(
                "/api/songs/reorder", json={"song_ids": [*ids, ids[0]]}
            ).status_code
            == 422
        )
        active = [p for p in client.get("/api/playlists").json() if p["active"]][0]
        assert active["song_ids"][0] == third["id"]

        # Remover mantém a sequência 1..N sem buracos e a ordem dos demais.
        assert client.delete(f"/api/songs/{third['id']}").status_code == 204
        after = client.get("/api/songs").json()
        assert sorted(s["position"] for s in after) == list(
            range(1, len(after) + 1)
        )
        remaining = [s["title"] for s in after if s["title"].startswith("Playlist ")]
        assert remaining == ["Playlist Alfa", "Playlist Beta"]


def test_spotify_import_enters_at_end_and_does_not_duplicate() -> None:
    with TestClient(app) as client:
        _create(client, "Playlist Manual Antes")
        payload = {
            "id": "faixa-playlist-1",
            "uri": "spotify:track:faixa-playlist-1",
            "title": "Louvor Importado Playlist",
            "artists": "Ana",
            "album": "Álbum",
            "duration_ms": 200000,
        }
        created = client.post("/api/spotify/import", json=payload)
        assert created.status_code == 200
        song = created.json()
        assert song["already_in_playlist"] is False
        listed = client.get("/api/songs").json()
        assert listed[-1]["id"] == song["id"]  # entrou no fim
        assert song["position"] == len(listed)

        # Reordenar para o topo e importar de novo: não duplica nem sai do lugar.
        ids = [s["id"] for s in listed]
        ids.remove(song["id"])
        ids.insert(0, song["id"])
        assert client.post("/api/songs/reorder", json={"song_ids": ids}).status_code == 200
        again = client.post("/api/spotify/import", json=payload).json()
        assert again["id"] == song["id"]
        assert again["already_in_playlist"] is True
        assert again["position"] == 1
        active = [p for p in client.get("/api/playlists").json() if p["active"]][0]
        assert active["song_ids"][0] == song["id"]


def test_migration_adds_columns_and_backfills_order_and_synced(tmp_path) -> None:
    """Banco antigo (v0.6.1, sem sort_order/synced) migra sem perder dados."""
    engine = create_engine(f"sqlite:///{tmp_path / 'antigo.db'}")
    with engine.begin() as connection:
        connection.execute(
            text(
                "CREATE TABLE songs (id INTEGER PRIMARY KEY, title VARCHAR(300), "
                "artist VARCHAR(300), album VARCHAR(300), duration_seconds FLOAT, "
                "source VARCHAR(80), external_id VARCHAR(300), created_at DATETIME)"
            )
        )
        connection.execute(
            text(
                "CREATE TABLE lyrics (id INTEGER PRIMARY KEY, song_id INTEGER, "
                "source VARCHAR(80), language VARCHAR(20), plain_text TEXT, "
                "raw_lrc TEXT, confidence FLOAT, created_at DATETIME)"
            )
        )
        connection.execute(
            text(
                "CREATE TABLE lyric_lines (id INTEGER PRIMARY KEY, lyric_id INTEGER, "
                "position INTEGER, start_seconds FLOAT, text TEXT)"
            )
        )
        # Ordem de criação diferente da alfabética: a playlist inicial segue
        # a criação, como o operador cadastrou.
        connection.execute(
            text(
                "INSERT INTO songs VALUES "
                "(1, 'Zulu', 'A', '', 100, 'local', NULL, '2026-12-20 10:00:00'),"
                "(2, 'Alfa', 'B', '', 100, 'spotify', 'x1', '2026-12-21 10:00:00'),"
                "(3, 'Meio', 'C', '', 100, 'local', NULL, '2026-12-22 10:00:00')"
            )
        )
        connection.execute(
            text(
                "INSERT INTO lyrics VALUES "
                "(1, 1, 'lrclib', 'pt-BR', '', '[00:01.00]Oi', 96, '2026-12-20'),"
                "(2, 2, 'manual', 'pt-BR', 'Oi\\nTchau', '', NULL, '2026-12-21'),"
                "(3, 3, 'manual', 'pt-BR', '', '[00:02.00]Oi', NULL, '2026-12-22')"
            )
        )
        connection.execute(
            text(
                "INSERT INTO lyric_lines VALUES "
                "(1, 1, 0, 1.0, 'Oi'), (2, 1, 1, 5.0, 'Tchau'),"
                "(3, 2, 0, 0.0, 'Oi'), (4, 2, 1, 4.0, 'Tchau'),"
                "(5, 3, 0, 2.0, 'Oi'), (6, 3, 1, 7.5, 'Tchau')"
            )
        )

    ensure_playlist_columns(engine)
    ensure_playlist_columns(engine)  # idempotente

    with engine.connect() as connection:
        songs = connection.execute(
            text("SELECT title, sort_order FROM songs ORDER BY sort_order")
        ).all()
        assert songs == [("Zulu", 1), ("Alfa", 2), ("Meio", 3)]
        synced = dict(
            connection.execute(text("SELECT id, synced FROM lyrics")).all()
        )
        # LRCLIB = sincronizada; manual texto puro (0s/4s) = sem sincronia;
        # manual com tempos reais de LRC = sincronizada.
        assert synced == {1: 1, 2: 0, 3: 1}


def test_current_lyric_is_newest_synced_after_reapplying() -> None:
    """Reaplicar letra cria registro novo; a vigente é a sincronizada nova.

    Regressão v0.7.1: o karaokê do segundo louvor ficava preso porque a
    letra antiga (tempos errados) continuava sendo lyrics[0].
    """
    with TestClient(app) as client:
        song = _create(client, "Playlist Letra Reaplicada")
        old = client.post(
            f"/api/songs/{song['id']}/lyrics",
            json={"raw_lrc": "[01:40.00]Letra antiga um\n[01:44.00]Letra antiga dois"},
        ).json()
        assert old["lyrics"][0]["lines"][0]["text"] == "Letra antiga um"

        new = client.post(
            f"/api/songs/{song['id']}/lyrics",
            json={"raw_lrc": "[00:01.00]Letra nova um\n[00:05.00]Letra nova dois"},
        ).json()
        assert len(new["lyrics"]) == 2
        assert new["lyrics"][0]["synced"] is True
        assert new["lyrics"][0]["lines"][0]["text"] == "Letra nova um"
        assert new["lyrics"][0]["lines"][0]["start_seconds"] == 1.0

        listed = [
            s for s in client.get("/api/songs").json() if s["id"] == song["id"]
        ][0]
        assert listed["lyrics"][0]["lines"][0]["text"] == "Letra nova um"
