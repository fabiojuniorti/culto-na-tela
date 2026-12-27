"""Migração v0.5.0: sai a canção de demonstração, fica tudo o resto."""

from sqlalchemy import select

from app.db.models import Lyric, LyricLine, QueueItem, Song, SpotifyConnection
from app.db.seed import remove_demo_song
from app.db.session import SessionLocal, init_db


def test_remove_demo_preserva_louvor_real_fila_e_spotify() -> None:
    init_db()
    with SessionLocal() as db:
        demo = Song(
            title="Canção de Demonstração", artist="Equipe da plataforma",
            album="Demonstração local", duration_seconds=24,
            source="demo", external_id="demo-local",
        )
        real = Song(
            title="Oceanos (Teste Migração)", artist="Ana Nóbrega",
            duration_seconds=495, source="spotify", external_id="track-migracao",
        )
        # Mesmo título da demonstração, mas louvor real: não pode sair.
        homonima = Song(
            title="Canção de Demonstração", artist="Coral da Igreja",
            source="local", external_id=None,
        )
        db.add_all([demo, real, homonima])
        db.flush()
        lyric = Lyric(song_id=demo.id, source="demo", confidence=100)
        db.add(lyric)
        db.flush()
        db.add(LyricLine(lyric_id=lyric.id, position=0, start_seconds=0, text="Linha demo"))
        db.add_all([
            QueueItem(position=901, kind="song", title=demo.title, song_id=demo.id),
            QueueItem(position=902, kind="song", title=real.title, song_id=real.id),
            QueueItem(position=903, kind="slide", title="Avisos Migração",
                      payload_json='{"slide": {"title": "Avisos Migração"}}'),
        ])
        connection = db.get(SpotifyConnection, 1) or SpotifyConnection(id=1)
        connection.client_id = "client-id-migracao"
        connection.refresh_token = "refresh-migracao"
        db.add(connection)
        db.commit()
        demo_id, real_id, homonima_id = demo.id, real.id, homonima.id

    with SessionLocal() as db:
        assert remove_demo_song(db) == 1
        # Idempotente: rodar de novo não remove mais nada.
        assert remove_demo_song(db) == 0
        assert db.get(Song, demo_id) is None
        assert db.get(Song, real_id) is not None
        assert db.get(Song, homonima_id) is not None
        queue = list(db.scalars(select(QueueItem).where(QueueItem.position >= 901)))
        assert sorted(item.position for item in queue) == [902, 903]
        assert db.scalar(select(Lyric.id).where(Lyric.song_id == demo_id)) is None
        connection = db.get(SpotifyConnection, 1)
        assert connection is not None
        assert connection.client_id == "client-id-migracao"
        assert connection.refresh_token == "refresh-migracao"
        # Limpa os dados deste teste para não vazar para os demais.
        for item in queue:
            db.delete(item)
        for song_id in (real_id, homonima_id):
            song = db.get(Song, song_id)
            if song is not None:
                db.delete(song)
        db.commit()
