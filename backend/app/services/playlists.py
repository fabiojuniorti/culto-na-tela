"""Playlists salvas de louvores (v0.10.0).

Biblioteca e playlist são coisas separadas: ``songs`` guarda cada louvor
uma vez (com a letra), e cada playlist é só uma sequência ordenada de
referências. A playlist ativa — a que Anterior/Próxima, a reprodução
sequencial e "Usar no louvor" seguem — persiste em ``settings``.
"""

import json

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.db.models import Lyric, Playlist, PlaylistItem, Setting, Song

ACTIVE_PLAYLIST_KEY = "active_playlist_id"
DEFAULT_PLAYLIST_NAME = "Playlist atual"


def ensure_default_playlist(db: Session) -> Playlist:
    """Garante ao menos uma playlist e uma ativa válida. Idempotente.

    Banco antigo (sequência única em ``songs.sort_order``): cria a única
    "Playlist atual" com os louvores na mesma ordem. Nenhuma pré-lista
    temática é criada — os nomes são escolha do operador.
    """
    playlists = list(db.scalars(select(Playlist).order_by(Playlist.id)).all())
    if not playlists:
        playlist = Playlist(name=DEFAULT_PLAYLIST_NAME)
        db.add(playlist)
        db.flush()
        songs = db.scalars(
            select(Song).order_by(Song.sort_order, Song.created_at, Song.id)
        ).all()
        for position, song in enumerate(songs, start=1):
            db.add(
                PlaylistItem(playlist_id=playlist.id, song_id=song.id, position=position)
            )
        playlists = [playlist]
    setting = db.get(Setting, ACTIVE_PLAYLIST_KEY)
    active_id = None
    if setting is not None:
        try:
            active_id = int(json.loads(setting.value_json))
        except (TypeError, ValueError, json.JSONDecodeError):
            active_id = None
    active = next((item for item in playlists if item.id == active_id), playlists[0])
    if setting is None:
        db.add(Setting(key=ACTIVE_PLAYLIST_KEY, value_json=json.dumps(active.id)))
    elif active_id != active.id:
        setting.value_json = json.dumps(active.id)
    db.commit()
    return active


def active_playlist(db: Session) -> Playlist:
    return ensure_default_playlist(db)


def set_active_playlist(db: Session, playlist_id: int) -> Playlist:
    playlist = db.get(Playlist, playlist_id)
    if playlist is None:
        raise ValueError("Playlist não encontrada.")
    setting = db.get(Setting, ACTIVE_PLAYLIST_KEY)
    if setting is None:
        db.add(Setting(key=ACTIVE_PLAYLIST_KEY, value_json=json.dumps(playlist.id)))
    else:
        setting.value_json = json.dumps(playlist.id)
    db.commit()
    return playlist


def playlist_items(db: Session, playlist_id: int) -> list[PlaylistItem]:
    return list(
        db.scalars(
            select(PlaylistItem)
            .where(PlaylistItem.playlist_id == playlist_id)
            .order_by(PlaylistItem.position, PlaylistItem.id)
        ).all()
    )


def normalize_positions(db: Session, playlist_id: int) -> list[PlaylistItem]:
    items = playlist_items(db, playlist_id)
    for position, item in enumerate(items, start=1):
        item.position = position
    return items


def playlist_songs(db: Session, playlist_id: int) -> list[Song]:
    items = playlist_items(db, playlist_id)
    if not items:
        return []
    songs = {
        song.id: song
        for song in db.scalars(
            select(Song)
            .where(Song.id.in_([item.song_id for item in items]))
            .options(
                selectinload(Song.lyrics).selectinload(Lyric.lines),
                selectinload(Song.lyrics).selectinload(Lyric.sync_profiles),
            )
        ).all()
    }
    return [songs[item.song_id] for item in items if item.song_id in songs]


def add_song_to_playlist(
    db: Session, playlist_id: int, song_id: int
) -> tuple[bool, int]:
    """Adiciona no fim sem duplicar. Retorna (já_estava, posição)."""
    existing = db.scalar(
        select(PlaylistItem).where(
            PlaylistItem.playlist_id == playlist_id,
            PlaylistItem.song_id == song_id,
        )
    )
    if existing is not None:
        return True, existing.position
    current_max = db.scalar(
        select(func.max(PlaylistItem.position)).where(
            PlaylistItem.playlist_id == playlist_id
        )
    )
    position = int(current_max or 0) + 1
    db.add(PlaylistItem(playlist_id=playlist_id, song_id=song_id, position=position))
    return False, position


def add_song_to_active(db: Session, song_id: int) -> tuple[bool, int]:
    return add_song_to_playlist(db, active_playlist(db).id, song_id)
