from collections.abc import Generator
from pathlib import Path

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.db.models import Base

settings = get_settings()
connect_args = {"check_same_thread": False} if settings.database_url.startswith("sqlite") else {}
engine = create_engine(settings.database_url, connect_args=connect_args, future=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)


def ensure_playlist_columns(bind: Engine) -> None:
    """Migração leve e segura para bancos criados antes da v0.7.0.

    A biblioteca de louvores virou a playlist da plataforma: ``songs`` ganha
    ``sort_order`` (ordem da sequência) e ``lyrics`` ganha ``synced``
    (letra com tempos reais × texto puro). Bancos existentes em ``data/``
    são preservados: a coluna nova entra sem apagar nada, a ordem inicial
    segue a criação dos louvores e o status de sincronia é deduzido do que
    já estava gravado. Idempotente — roda a cada subida sem efeito colateral
    depois da primeira vez.
    """
    inspector = inspect(bind)
    tables = set(inspector.get_table_names())
    with bind.begin() as connection:
        if "songs" in tables:
            columns = {column["name"] for column in inspector.get_columns("songs")}
            if "sort_order" not in columns:
                connection.execute(
                    text(
                        "ALTER TABLE songs ADD COLUMN sort_order "
                        "INTEGER NOT NULL DEFAULT 0"
                    )
                )
            # Normaliza a sequência para 1..N sem buracos, preservando a
            # ordem já salva; quem ainda não tem ordem (0) entra pela
            # criação, no fim.
            rows = connection.execute(
                text(
                    "SELECT id, sort_order FROM songs "
                    "ORDER BY CASE WHEN sort_order > 0 THEN 0 ELSE 1 END, "
                    "sort_order, created_at, id"
                )
            ).all()
            for position, (song_id, current) in enumerate(rows, start=1):
                if current != position:
                    connection.execute(
                        text("UPDATE songs SET sort_order = :pos WHERE id = :id"),
                        {"pos": position, "id": song_id},
                    )
        if "lyrics" in tables:
            columns = {column["name"] for column in inspector.get_columns("lyrics")}
            if "synced" not in columns:
                connection.execute(
                    text(
                        "ALTER TABLE lyrics ADD COLUMN synced "
                        "BOOLEAN NOT NULL DEFAULT 0"
                    )
                )
                # Backfill: letra de fonte externa ou com confiança veio de
                # LRC; letra manual só é sincronizada se os tempos não forem
                # a estimativa de texto puro (0s, 4s, 8s, …).
                lyrics = connection.execute(
                    text("SELECT id, source, confidence FROM lyrics")
                ).all()
                for lyric_id, source, confidence in lyrics:
                    times = [
                        row[0]
                        for row in connection.execute(
                            text(
                                "SELECT start_seconds FROM lyric_lines "
                                "WHERE lyric_id = :id ORDER BY position"
                            ),
                            {"id": lyric_id},
                        ).all()
                    ]
                    estimated = bool(times) and all(
                        abs(value - index * 4.0) < 0.001
                        for index, value in enumerate(times)
                    )
                    synced = bool(times) and (
                        confidence is not None or source != "manual" or not estimated
                    )
                    if synced:
                        connection.execute(
                            text("UPDATE lyrics SET synced = 1 WHERE id = :id"),
                            {"id": lyric_id},
                        )


def ensure_bible_columns(bind: Engine) -> None:
    """Migração leve da v0.9.0: bible_versions ganha kind/completeness.

    Bancos existentes (ex.: Bíblia Livre já baixada) são preservados: as
    colunas entram com padrão free/completa e nada é apagado. As tabelas
    da API.Bible nascem pelo create_all. Idempotente.
    """
    inspector = inspect(bind)
    if "bible_versions" not in set(inspector.get_table_names()):
        return
    columns = {column["name"] for column in inspector.get_columns("bible_versions")}
    with bind.begin() as connection:
        if "kind" not in columns:
            connection.execute(
                text(
                    "ALTER TABLE bible_versions ADD COLUMN kind "
                    "VARCHAR(20) NOT NULL DEFAULT 'free'"
                )
            )
        if "abbreviation" not in columns:
            connection.execute(
                text(
                    "ALTER TABLE bible_versions ADD COLUMN abbreviation "
                    "VARCHAR(40) NOT NULL DEFAULT ''"
                )
            )
        if "completeness" not in columns:
            connection.execute(
                text(
                    "ALTER TABLE bible_versions ADD COLUMN completeness "
                    "VARCHAR(40) NOT NULL DEFAULT 'completa'"
                )
            )


def init_db() -> None:
    if settings.database_url.startswith("sqlite:///"):
        raw_path = settings.database_url.removeprefix("sqlite:///")
        if raw_path and raw_path != ":memory:":
            Path(raw_path).expanduser().parent.mkdir(parents=True, exist_ok=True)
    Base.metadata.create_all(bind=engine)
    ensure_playlist_columns(engine)
    ensure_bible_columns(engine)
    # v0.10.0: sequência única antiga vira a "Playlist atual" (mesma
    # ordem); nenhuma pré-lista temática é criada. Idempotente.
    from app.services.playlists import ensure_default_playlist

    with SessionLocal() as db:
        ensure_default_playlist(db)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
