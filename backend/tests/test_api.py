from fastapi.testclient import TestClient

from app.main import app


def test_health_songs_lyrics_queue_and_projection() -> None:
    with TestClient(app) as client:
        health = client.get("/api/health")
        assert health.status_code == 200
        assert health.json()["status"] == "ok"

        songs = client.get("/api/songs")
        assert songs.status_code == 200
        # Sem canção de demonstração: instalação nova nasce com a biblioteca
        # só com louvores reais (a migração remove a antiga demonstração).
        assert all(song["title"] != "Canção de Demonstração" for song in songs.json())

        created = client.post(
            "/api/songs",
            json={"title": "Nova Canção", "artist": "Equipe", "duration_seconds": 180},
        )
        assert created.status_code == 201
        song_id = created.json()["id"]

        with_lyric = client.post(
            f"/api/songs/{song_id}/lyrics",
            json={"raw_lrc": "[00:01.00]Linha um\n[00:05.00]Linha dois", "confidence": 96},
        )
        assert with_lyric.status_code == 201
        assert with_lyric.json()["lyrics"][0]["lines"][1]["text"] == "Linha dois"

        queue = client.post(
            "/api/queue", json={"kind": "song", "title": "Nova Canção", "song_id": song_id}
        )
        assert queue.status_code == 201

        projection = client.post(
            "/api/projection/state",
            json={
                "mode": "lyrics", "current_line": "Linha um",
                "next_line": "Linha dois", "background": "gloria",
                "bg_speed": 0.8, "bg_intensity": 1.1,
            },
        )
        assert projection.status_code == 200
        assert projection.json()["current_line"] == "Linha um"
        assert projection.json()["background"] == "gloria"
        assert projection.json()["bg_speed"] == 0.8
        assert projection.json()["bg_intensity"] == 1.1

        with client.websocket_connect("/api/ws/projection") as websocket:
            message = websocket.receive_json()
            assert message["type"] == "projection.state"
            assert message["state"]["current_line"] == "Linha um"


def test_queue_slide_edit_move_duplicate_and_projection_persistence() -> None:
    with TestClient(app) as client:
        slide = client.post(
            "/api/queue",
            json={
                "kind": "slide",
                "title": "Avisos",
                "payload": {"slide": {"title": "Avisos", "body": "Ensaio às 18h"}},
            },
        )
        assert slide.status_code == 201
        slide_id = slide.json()["id"]

        updated = client.patch(
            f"/api/queue/{slide_id}",
            json={
                "title": "Avisos da semana",
                "payload": {"slide": {"title": "Avisos da semana", "body": "Ensaio às 19h"}},
            },
        )
        assert updated.status_code == 200
        assert updated.json()["payload"]["slide"]["body"] == "Ensaio às 19h"

        duplicate = client.post(f"/api/queue/{slide_id}/duplicate")
        assert duplicate.status_code == 201
        moved = client.post(f"/api/queue/{duplicate.json()['id']}/move", json={"direction": "up"})
        assert moved.status_code == 200
        assert duplicate.json()["id"] in [item["id"] for item in moved.json()[:2]]

        state = client.post(
            "/api/projection/state",
            json={"mode": "slide", "title": "Avisos da semana", "body": "Ensaio às 19h"},
        )
        assert state.status_code == 200
        assert client.get("/api/projection/state").json()["body"] == "Ensaio às 19h"
        saved = client.get("/api/settings/projection_state")
        assert saved.json()["value"]["title"] == "Avisos da semana"


def test_media_upload_validation_and_bible_reference_search() -> None:
    from app.db.models import BibleVerse, BibleVersion
    from app.db.session import SessionLocal

    png = b"\x89PNG\r\n\x1a\n" + b"0" * 32
    with TestClient(app) as client:
        uploaded = client.post(
            "/api/media/upload",
            files={"file": ("fundo.png", png, "image/png")},
            data={"kind": "background"},
        )
        assert uploaded.status_code == 201
        assert client.get(uploaded.json()["url"]).status_code == 200
        rejected = client.post(
            "/api/media/upload",
            files={"file": ("x.txt", b"texto", "text/plain")},
            data={"kind": "background"},
        )
        assert rejected.status_code == 422

        with SessionLocal() as db:
            version = BibleVersion(
                code="BLIVRE",
                name="Bíblia Livre",
                license_name="CC BY 3.0 BR",
                attribution="Bíblia Livre (CC BY 3.0 BR)",
                downloaded=True,
            )
            db.add(version)
            db.flush()
            db.add_all(
                [
                    BibleVerse(
                        version_id=version.id, book="João", chapter=3, verse=16,
                        text="Porque Deus amou o mundo",
                    ),
                    BibleVerse(
                        version_id=version.id, book="João", chapter=3, verse=17,
                        text="Porque Deus enviou o seu Filho",
                    ),
                    BibleVerse(
                        version_id=version.id, book="Salmos", chapter=23, verse=1,
                        text="O Senhor é o meu pastor",
                    ),
                ]
            )
            db.commit()

        passage = client.get("/api/bible/BLIVRE/reference", params={"q": "Jo 3:16-17"})
        assert passage.status_code == 200
        assert len(passage.json()["verses"]) == 2
        salmo = client.get("/api/bible/BLIVRE/reference", params={"q": "Salmos 23:1"})
        assert salmo.status_code == 200
        search = client.get("/api/bible/BLIVRE/search", params={"q": "pastor"})
        assert search.json()[0]["reference"] == "Salmos 23:1"


def test_lyric_exposes_saved_sync_profile_for_follow_along() -> None:
    with TestClient(app) as client:
        created = client.post(
            "/api/songs",
            json={"title": "Louvor Sincronizado", "artist": "Equipe"},
        )
        song_id = created.json()["id"]
        with_lyric = client.post(
            f"/api/songs/{song_id}/lyrics",
            json={"raw_lrc": "[00:10.00]Primeira\n[00:20.00]Segunda"},
        )
        lyric = with_lyric.json()["lyrics"][0]
        # Sem perfil salvo, escala/offset neutros.
        assert lyric["sync_scale"] == 1.0
        assert lyric["sync_offset_seconds"] == 0.0

        updated = client.put(
            f"/api/songs/{song_id}/lyrics/{lyric['id']}",
            json={"scale": 1.02, "offset_seconds": -1.5, "reviewed": True},
        )
        assert updated.status_code == 200
        saved = updated.json()["lyrics"][0]
        assert saved["sync_scale"] == 1.02
        assert saved["sync_offset_seconds"] == -1.5

        listed = client.get("/api/songs").json()
        song = next(item for item in listed if item["id"] == song_id)
        assert song["lyrics"][0]["sync_offset_seconds"] == -1.5
