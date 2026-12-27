import json
import logging
import re
import secrets
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Annotated, Any

import httpx
from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    UploadFile,
    WebSocket,
    WebSocketDisconnect,
)
from fastapi.responses import FileResponse, Response
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session, selectinload

from app.api.schemas import (
    ApplyCandidateRequest,
    LyricCreate,
    LyricLineOut,
    LyricOut,
    LyricUpdate,
    MatchRequest,
    PlaylistCreate,
    PlaylistDuplicateRequest,
    PlaylistOut,
    PlaylistReorderRequest,
    PlaylistSongAdd,
    PlaylistUpdate,
    ProjectionStateIn,
    QueueItemCreate,
    QueueItemOut,
    QueueItemUpdate,
    QueueMoveRequest,
    SettingIn,
    SongCreate,
    SongOut,
    SongUpdate,
    SyncFitRequest,
)
from app.api.spotify import get_connection, status_out
from app.core.config import get_settings
from app.db.models import (
    ApiBibleCache,
    ApiBibleConnection,
    ApiBibleVersion,
    BibleVerse,
    BibleVersion,
    Lyric,
    LyricLine,
    MediaAsset,
    Playlist,
    PlaylistItem,
    QueueItem,
    Setting,
    Song,
    SyncProfile,
)
from app.db.session import SessionLocal, get_db
from app.integrations.bible.apibible import (
    CONTENT_PARAMS,
    ApiBibleError,
    api_bible_get,
    parse_chapter_id,
    parse_content_verses,
    parse_verse_id,
)
from app.integrations.bible.books import (
    BOOK_CODES,
    BOOK_ORDER,
    BOOKS,
    NEW_TESTAMENT_START,
    canonical_book,
    format_reference,
    parse_reference,
)
from app.integrations.bible.catalog import free_bible_catalog
from app.integrations.bible.parser import parse_bible_json, parse_bible_usfx
from app.integrations.lrclib.client import search_synced_lyrics
from app.services import backup as backup_service
from app.services import playlists as playlist_service
from app.services import updater as updater_service
from app.services.lyrics.lrc import ParsedLine, parse_lrc, to_lrc
from app.services.lyrics.matching import LyricCandidate, SongIdentity, rank_candidates
from app.services.lyrics.sync import Anchor, fit_correction
from app.services.projection.state import hub

router = APIRouter(prefix="/api")
logger = logging.getLogger(__name__)
Db = Annotated[Session, Depends(get_db)]

PROJECTION_SETTING_KEY = "projection_state"
IMAGE_SIGNATURES = [
    (b"\x89PNG\r\n\x1a\n", "image/png", ".png"),
    (b"\xff\xd8\xff", "image/jpeg", ".jpg"),
    (b"GIF87a", "image/gif", ".gif"),
    (b"GIF89a", "image/gif", ".gif"),
]


def _detect_image(content: bytes) -> tuple[str, str] | None:
    for signature, content_type, extension in IMAGE_SIGNATURES:
        if content.startswith(signature):
            return content_type, extension
    if len(content) >= 12 and content[:4] == b"RIFF" and content[8:12] == b"WEBP":
        return "image/webp", ".webp"
    return None


def song_out(song: Song, position: int | None = None) -> SongOut:
    return SongOut(
        id=song.id,
        title=song.title,
        artist=song.artist,
        album=song.album,
        duration_seconds=song.duration_seconds,
        source=song.source,
        external_id=song.external_id,
        sort_order=song.sort_order,
        position=position if position is not None else song.sort_order,
        lyrics=[
            LyricOut(
                id=lyric.id,
                source=lyric.source,
                language=lyric.language,
                confidence=lyric.confidence,
                plain_text=lyric.plain_text,
                raw_lrc=lyric.raw_lrc,
                synced=lyric.synced,
                sync_scale=(
                    lyric.sync_profiles[0].scale if lyric.sync_profiles else 1.0
                ),
                sync_offset_seconds=(
                    lyric.sync_profiles[0].offset_seconds
                    if lyric.sync_profiles else 0.0
                ),
                lines=[
                    LyricLineOut(
                        position=line.position,
                        start_seconds=line.start_seconds,
                        text=line.text,
                    )
                    for line in lyric.lines
                ],
            )
            # Letra vigente primeiro: sincronizada com linhas mais
            # recente (reaplicar candidata cria registro novo sem
            # apagar o anterior; lyrics[0] antigo prendia o karaokê).
            for lyric in sorted(
                song.lyrics,
                key=lambda item: (bool(item.synced and item.lines), item.id),
                reverse=True,
            )
        ],
    )


def load_song(db: Session, song_id: int) -> Song:
    song = db.scalars(
        select(Song)
        .where(Song.id == song_id)
        .options(
            selectinload(Song.lyrics).selectinload(Lyric.lines),
            selectinload(Song.lyrics).selectinload(Lyric.sync_profiles),
        )
    ).first()
    if song is None:
        raise HTTPException(status_code=404, detail="Música não encontrada")
    return song


def replace_lyric_lines(db: Session, lyric: Lyric, lines: list[dict[str, Any]]) -> None:
    db.execute(delete(LyricLine).where(LyricLine.lyric_id == lyric.id))
    ordered = sorted(lines, key=lambda item: float(item["start_seconds"]))
    for position, line in enumerate(ordered):
        db.add(
            LyricLine(
                lyric_id=lyric.id,
                position=position,
                start_seconds=max(0.0, float(line["start_seconds"])),
                text=str(line.get("text", "")),
            )
        )
    lyric.raw_lrc = to_lrc(
        [
            ParsedLine(start_seconds=float(line["start_seconds"]), text=str(line.get("text", "")))
            for line in ordered
        ]
    )
    lyric.plain_text = "\n".join(str(line.get("text", "")) for line in ordered)


def queue_out(item: QueueItem) -> QueueItemOut:
    try:
        payload = json.loads(item.payload_json or "{}")
    except json.JSONDecodeError:
        payload = {}
    return QueueItemOut(
        id=item.id,
        position=item.position,
        kind=item.kind,
        title=item.title,
        song_id=item.song_id,
        payload=payload if isinstance(payload, dict) else {},
    )


def normalize_queue_positions(db: Session) -> list[QueueItem]:
    items = db.scalars(select(QueueItem).order_by(QueueItem.position, QueueItem.id)).all()
    for index, item in enumerate(items, start=1):
        item.position = index
    return list(items)


def persist_projection(db: Session, state: dict[str, Any]) -> None:
    setting = db.get(Setting, PROJECTION_SETTING_KEY)
    encoded = json.dumps(state, ensure_ascii=False)
    if setting is None:
        db.add(Setting(key=PROJECTION_SETTING_KEY, value_json=encoded))
    else:
        setting.value_json = encoded
    db.commit()


@router.get("/health")
def health() -> dict[str, Any]:
    settings = get_settings()
    return {
        "status": "ok",
        "app": settings.app_name,
        "environment": settings.environment,
        "version": settings.app_version,
    }


# ---------------------------------------------------------------- músicas
# Biblioteca × playlists salvas (v0.10.0): cada louvor existe uma vez na
# biblioteca (com a letra); cada playlist é uma sequência nomeada de
# referências. Anterior/Próxima e a reprodução sequencial seguem a
# playlist ATIVA. Louvor novo (Spotify ou manual) entra no fim da ativa.
def library_songs(db: Session) -> list[Song]:
    return list(
        db.scalars(
            select(Song)
            .options(
                selectinload(Song.lyrics).selectinload(Lyric.lines),
                selectinload(Song.lyrics).selectinload(Lyric.sync_profiles),
            )
            .order_by(Song.created_at, Song.id)
        ).all()
    )


def playlist_songs(db: Session) -> list[Song]:
    """Louvores da playlist ativa, na sequência dela."""
    active = playlist_service.active_playlist(db)
    return playlist_service.playlist_songs(db, active.id)


def _playlist_out(db: Session, playlist: Playlist, active_id: int) -> PlaylistOut:
    items = playlist_service.playlist_items(db, playlist.id)
    return PlaylistOut(
        id=playlist.id,
        name=playlist.name,
        song_count=len(items),
        song_ids=[item.song_id for item in items],
        active=playlist.id == active_id,
    )


def _load_playlist(db: Session, playlist_id: int) -> Playlist:
    playlist = db.get(Playlist, playlist_id)
    if playlist is None:
        raise HTTPException(status_code=404, detail="Playlist não encontrada.")
    return playlist


def _clean_playlist_name(name: str) -> str:
    cleaned = " ".join(name.split()).strip()
    if not cleaned:
        raise HTTPException(status_code=422, detail="Dê um nome para a playlist.")
    return cleaned[:160]


@router.get("/playlists", response_model=list[PlaylistOut])
def list_playlists(db: Db) -> list[PlaylistOut]:
    active = playlist_service.active_playlist(db)
    playlists = db.scalars(select(Playlist).order_by(Playlist.id)).all()
    return [_playlist_out(db, item, active.id) for item in playlists]


@router.post("/playlists", response_model=PlaylistOut, status_code=201)
def create_playlist(payload: PlaylistCreate, db: Db) -> PlaylistOut:
    playlist = Playlist(name=_clean_playlist_name(payload.name))
    db.add(playlist)
    db.commit()
    active = playlist_service.active_playlist(db)
    return _playlist_out(db, playlist, active.id)


@router.patch("/playlists/{playlist_id}", response_model=PlaylistOut)
def rename_playlist(playlist_id: int, payload: PlaylistUpdate, db: Db) -> PlaylistOut:
    playlist = _load_playlist(db, playlist_id)
    playlist.name = _clean_playlist_name(payload.name)
    db.commit()
    active = playlist_service.active_playlist(db)
    return _playlist_out(db, playlist, active.id)


@router.post(
    "/playlists/{playlist_id}/duplicate", response_model=PlaylistOut, status_code=201
)
def duplicate_playlist(
    playlist_id: int, payload: PlaylistDuplicateRequest, db: Db
) -> PlaylistOut:
    source = _load_playlist(db, playlist_id)
    name = (
        _clean_playlist_name(payload.name)
        if payload.name
        else f"Cópia de {source.name}"[:160]
    )
    copy = Playlist(name=name)
    db.add(copy)
    db.flush()
    for item in playlist_service.playlist_items(db, source.id):
        db.add(
            PlaylistItem(
                playlist_id=copy.id, song_id=item.song_id, position=item.position
            )
        )
    db.commit()
    active = playlist_service.active_playlist(db)
    return _playlist_out(db, copy, active.id)


@router.delete("/playlists/{playlist_id}", status_code=204)
def delete_playlist(playlist_id: int, db: Db) -> None:
    playlist = _load_playlist(db, playlist_id)
    playlists = list(db.scalars(select(Playlist).order_by(Playlist.id)).all())
    if len(playlists) <= 1:
        raise HTTPException(
            status_code=422,
            detail="Não dá para excluir a única playlist. Crie outra antes.",
        )
    active = playlist_service.active_playlist(db)
    db.delete(playlist)  # itens somem; louvores da biblioteca ficam
    db.commit()
    if active.id == playlist_id:
        remaining = db.scalars(select(Playlist).order_by(Playlist.id)).first()
        if remaining is not None:
            playlist_service.set_active_playlist(db, remaining.id)


@router.post("/playlists/{playlist_id}/activate", response_model=PlaylistOut)
def activate_playlist(playlist_id: int, db: Db) -> PlaylistOut:
    _load_playlist(db, playlist_id)
    playlist = playlist_service.set_active_playlist(db, playlist_id)
    return _playlist_out(db, playlist, playlist.id)


@router.post("/playlists/{playlist_id}/songs", response_model=PlaylistOut)
def add_song_to_playlist(
    playlist_id: int, payload: PlaylistSongAdd, db: Db
) -> PlaylistOut:
    playlist = _load_playlist(db, playlist_id)
    load_song(db, payload.song_id)
    playlist_service.add_song_to_playlist(db, playlist.id, payload.song_id)
    db.commit()
    active = playlist_service.active_playlist(db)
    return _playlist_out(db, playlist, active.id)


@router.delete("/playlists/{playlist_id}/songs/{song_id}", response_model=PlaylistOut)
def remove_song_from_playlist(playlist_id: int, song_id: int, db: Db) -> PlaylistOut:
    playlist = _load_playlist(db, playlist_id)
    item = db.scalar(
        select(PlaylistItem).where(
            PlaylistItem.playlist_id == playlist.id,
            PlaylistItem.song_id == song_id,
        )
    )
    if item is not None:
        db.delete(item)
        db.flush()
        playlist_service.normalize_positions(db, playlist.id)
        db.commit()
    active = playlist_service.active_playlist(db)
    return _playlist_out(db, playlist, active.id)


@router.post("/playlists/{playlist_id}/reorder", response_model=PlaylistOut)
def reorder_saved_playlist(
    playlist_id: int, payload: PlaylistReorderRequest, db: Db
) -> PlaylistOut:
    playlist = _load_playlist(db, playlist_id)
    items = playlist_service.playlist_items(db, playlist.id)
    by_song = {item.song_id: item for item in items}
    if len(set(payload.song_ids)) != len(payload.song_ids) or set(
        payload.song_ids
    ) != set(by_song):
        raise HTTPException(
            status_code=422,
            detail="A nova ordem precisa listar cada louvor da playlist uma única vez.",
        )
    for position, song_id in enumerate(payload.song_ids, start=1):
        by_song[song_id].position = position
    db.commit()
    active = playlist_service.active_playlist(db)
    return _playlist_out(db, playlist, active.id)


@router.get("/songs", response_model=list[SongOut])
def list_songs(db: Db) -> list[SongOut]:
    """Biblioteca completa; position = posição na playlist ativa (0 fora)."""
    active = playlist_service.active_playlist(db)
    positions = {
        item.song_id: item.position
        for item in playlist_service.playlist_items(db, active.id)
    }
    return [
        song_out(song, positions.get(song.id, 0)) for song in library_songs(db)
    ]


@router.post("/songs", response_model=SongOut, status_code=201)
def create_song(payload: SongCreate, db: Db) -> SongOut:
    current_max = db.scalar(select(func.max(Song.sort_order)))
    song = Song(**payload.model_dump(), sort_order=int(current_max or 0) + 1)
    db.add(song)
    db.flush()
    _already, position = playlist_service.add_song_to_active(db, song.id)
    db.commit()
    return song_out(load_song(db, song.id), position)


@router.post("/songs/reorder", response_model=list[SongOut])
def reorder_playlist(payload: PlaylistReorderRequest, db: Db) -> list[SongOut]:
    """Compatibilidade: reordena a playlist ativa."""
    active = playlist_service.active_playlist(db)
    reorder_saved_playlist(active.id, payload, db)
    return [
        song_out(song, position)
        for position, song in enumerate(playlist_songs(db), start=1)
    ]


@router.patch("/songs/{song_id}", response_model=SongOut)
def update_song(song_id: int, payload: SongUpdate, db: Db) -> SongOut:
    song = load_song(db, song_id)
    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(song, key, value)
    db.commit()
    return song_out(load_song(db, song_id))


@router.delete("/songs/{song_id}", status_code=204)
def delete_song(song_id: int, db: Db) -> None:
    song = load_song(db, song_id)
    for item in db.scalars(select(QueueItem).where(QueueItem.song_id == song_id)).all():
        item.song_id = None
    db.delete(song)
    db.flush()
    # Cada playlist continua 1..N sem buracos depois da remoção.
    for playlist in db.scalars(select(Playlist)).all():
        playlist_service.normalize_positions(db, playlist.id)
    db.commit()


@router.post("/songs/{song_id}/lyrics", response_model=SongOut, status_code=201)
def add_lyric(song_id: int, payload: LyricCreate, db: Db) -> SongOut:
    song = load_song(db, song_id)
    lyric = Lyric(
        song_id=song.id,
        source=payload.source,
        language=payload.language,
        plain_text=payload.plain_text,
        raw_lrc=payload.raw_lrc,
        confidence=payload.confidence,
    )
    db.add(lyric)
    db.flush()
    if payload.lines is not None:
        lyric.synced = True  # tempos explícitos (LRC/ajuste do operador)
        replace_lyric_lines(db, lyric, [line.model_dump() for line in payload.lines])
    elif payload.raw_lrc.strip():
        lyric.synced = True
        replace_lyric_lines(
            db,
            lyric,
            [
                {"start_seconds": line.start_seconds, "text": line.text}
                for line in parse_lrc(payload.raw_lrc)
            ],
        )
    elif payload.plain_text.strip():
        lyric.synced = False  # texto puro: tempos apenas estimados
        replace_lyric_lines(
            db,
            lyric,
            [
                {"start_seconds": index * 4.0, "text": text}
                for index, text in enumerate(payload.plain_text.splitlines())
                if text.strip()
            ],
        )
    db.commit()
    return song_out(load_song(db, song_id))


@router.put("/songs/{song_id}/lyrics/{lyric_id}", response_model=SongOut)
def update_lyric(song_id: int, lyric_id: int, payload: LyricUpdate, db: Db) -> SongOut:
    load_song(db, song_id)
    lyric = db.get(Lyric, lyric_id)
    if lyric is None or lyric.song_id != song_id:
        raise HTTPException(status_code=404, detail="Letra não encontrada")
    if payload.source is not None:
        lyric.source = payload.source
    if payload.confidence is not None:
        lyric.confidence = payload.confidence
    if payload.lines is not None:
        lyric.synced = True  # ajuste de sincronia salvo pelo operador
        replace_lyric_lines(db, lyric, [line.model_dump() for line in payload.lines])
    elif payload.raw_lrc is not None:
        lyric.synced = True
        replace_lyric_lines(
            db,
            lyric,
            [
                {"start_seconds": line.start_seconds, "text": line.text}
                for line in parse_lrc(payload.raw_lrc)
            ],
        )
    elif payload.plain_text is not None:
        lyric.plain_text = payload.plain_text
        lyric.synced = False
    if payload.scale is not None or payload.offset_seconds is not None or payload.anchors:
        profile = db.scalars(
            select(SyncProfile).where(SyncProfile.lyric_id == lyric.id).order_by(SyncProfile.id)
        ).first()
        if profile is None:
            profile = SyncProfile(lyric_id=lyric.id)
            db.add(profile)
        if payload.scale is not None:
            profile.scale = payload.scale
        if payload.offset_seconds is not None:
            profile.offset_seconds = payload.offset_seconds
        if payload.anchors is not None:
            profile.anchors_json = json.dumps(payload.anchors)
        if payload.reviewed is not None:
            profile.reviewed = payload.reviewed
    db.commit()
    return song_out(load_song(db, song_id))


def _identity(payload: MatchRequest) -> SongIdentity:
    return SongIdentity(
        title=payload.title,
        artist=payload.artist,
        album=payload.album,
        duration_seconds=payload.duration_seconds,
    )


@router.post("/lyrics/match")
def match_lyrics(payload: MatchRequest) -> list[dict[str, Any]]:
    candidates = [
        LyricCandidate(
            title=item.title,
            artist=item.artist,
            album=item.album,
            duration_seconds=item.duration_seconds,
            synced=item.synced,
            source=item.source,
            external_id=item.external_id,
        )
        for item in payload.candidates
    ]
    raw = {item.external_id: item for item in payload.candidates}
    results = []
    for scored in rank_candidates(_identity(payload), candidates):
        source = raw.get(scored.candidate.external_id)
        results.append(
            {
                "title": scored.candidate.title,
                "artist": scored.candidate.artist,
                "album": scored.candidate.album,
                "duration_seconds": scored.candidate.duration_seconds,
                "synced": scored.candidate.synced,
                "source": scored.candidate.source,
                "external_id": scored.candidate.external_id,
                "synced_lyrics": source.synced_lyrics if source else "",
                "plain_lyrics": source.plain_lyrics if source else "",
                "confidence": scored.confidence,
                "reasons": list(scored.reasons),
                "auto_apply": scored.confidence >= 85 and scored.candidate.synced,
            }
        )
    return results


@router.post("/lyrics/search-online")
async def search_online(payload: MatchRequest) -> list[dict[str, Any]]:
    try:
        return await search_synced_lyrics(_identity(payload))
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=502, detail="Não foi possível consultar a LRCLIB agora."
        ) from exc


def apply_candidate(db: Session, song: Song, candidate: Any) -> SongOut:
    lyric = Lyric(
        song_id=song.id,
        source=candidate.source or "lrclib",
        plain_text=candidate.plain_lyrics,
        raw_lrc=candidate.synced_lyrics,
        confidence=candidate.confidence,
    )
    db.add(lyric)
    db.flush()
    if candidate.synced_lyrics.strip():
        lyric.synced = True
        replace_lyric_lines(
            db,
            lyric,
            [
                {"start_seconds": line.start_seconds, "text": line.text}
                for line in parse_lrc(candidate.synced_lyrics)
            ],
        )
    elif candidate.plain_lyrics.strip():
        lyric.synced = False
        replace_lyric_lines(
            db,
            lyric,
            [
                {"start_seconds": index * 4.0, "text": text}
                for index, text in enumerate(candidate.plain_lyrics.splitlines())
                if text.strip()
            ],
        )
    if candidate.duration_seconds and not song.duration_seconds:
        song.duration_seconds = candidate.duration_seconds
    if candidate.album and not song.album:
        song.album = candidate.album
    db.commit()
    return song_out(load_song(db, song.id))


@router.post("/songs/{song_id}/lyrics/apply-candidate", response_model=SongOut)
def apply_candidate_route(song_id: int, payload: ApplyCandidateRequest, db: Db) -> SongOut:
    return apply_candidate(db, load_song(db, song_id), payload.candidate)


@router.post("/songs/{song_id}/lyrics/auto-match")
async def auto_match(song_id: int, payload: MatchRequest, db: Db) -> dict[str, Any]:
    song = load_song(db, song_id)
    try:
        candidates = await search_synced_lyrics(_identity(payload))
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=502, detail="Não foi possível consultar a LRCLIB agora."
        ) from exc
    best = candidates[0] if candidates else None
    applied = False
    updated = None
    if best and best.get("confidence", 0) >= 85 and best.get("synced"):
        from app.api.schemas import CandidateIn

        updated = apply_candidate(db, song, CandidateIn(**best)).model_dump()
        applied = True
    return {"applied": applied, "candidates": candidates, "song": updated}


@router.post("/sync/fit")
def fit_sync(payload: SyncFitRequest) -> dict[str, Any]:
    correction = fit_correction(
        [
            Anchor(source_seconds=anchor.source_seconds, target_seconds=anchor.target_seconds)
            for anchor in payload.anchors
        ]
    )
    return {
        "scale": correction.scale,
        "offset_seconds": correction.offset_seconds,
        "corrected_times": correction.apply_many(payload.times),
    }


# ---------------------------------------------------------------- fila
@router.get("/queue", response_model=list[QueueItemOut])
def list_queue(db: Db) -> list[QueueItemOut]:
    return [queue_out(item) for item in normalize_queue_positions(db)]


@router.post("/queue", response_model=QueueItemOut, status_code=201)
def add_queue_item(payload: QueueItemCreate, db: Db) -> QueueItemOut:
    if payload.kind not in {"song", "bible", "slide"}:
        raise HTTPException(status_code=422, detail="Tipo de item inválido")
    next_position = (db.scalar(select(func.max(QueueItem.position))) or 0) + 1
    item = QueueItem(
        position=next_position,
        kind=payload.kind,
        title=payload.title,
        song_id=payload.song_id,
        payload_json=json.dumps(payload.payload, ensure_ascii=False),
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    return queue_out(item)


@router.patch("/queue/{item_id}", response_model=QueueItemOut)
def update_queue_item(item_id: int, payload: QueueItemUpdate, db: Db) -> QueueItemOut:
    item = db.get(QueueItem, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Item da fila não encontrado")
    if payload.title is not None:
        item.title = payload.title
    if "song_id" in payload.model_fields_set:
        item.song_id = payload.song_id
    if payload.payload is not None:
        item.payload_json = json.dumps(payload.payload, ensure_ascii=False)
    db.commit()
    db.refresh(item)
    return queue_out(item)


@router.post("/queue/{item_id}/move", response_model=list[QueueItemOut])
def move_queue_item(item_id: int, payload: QueueMoveRequest, db: Db) -> list[QueueItemOut]:
    items = normalize_queue_positions(db)
    index = next((i for i, item in enumerate(items) if item.id == item_id), None)
    if index is None:
        raise HTTPException(status_code=404, detail="Item da fila não encontrado")
    target = index - 1 if payload.direction == "up" else index + 1
    if 0 <= target < len(items):
        items[index], items[target] = items[target], items[index]
        for position, item in enumerate(items, start=1):
            item.position = position
    db.commit()
    return [queue_out(item) for item in items]


@router.post("/queue/{item_id}/duplicate", response_model=QueueItemOut, status_code=201)
def duplicate_queue_item(item_id: int, db: Db) -> QueueItemOut:
    items = normalize_queue_positions(db)
    index = next((i for i, item in enumerate(items) if item.id == item_id), None)
    if index is None:
        raise HTTPException(status_code=404, detail="Item da fila não encontrado")
    source = items[index]
    copy = QueueItem(
        position=source.position + 1,
        kind=source.kind,
        title=f"{source.title} (cópia)"[:300],
        song_id=source.song_id,
        payload_json=source.payload_json,
    )
    for item in items[index + 1 :]:
        item.position += 1
    db.add(copy)
    db.commit()
    db.refresh(copy)
    return queue_out(copy)


@router.delete("/queue/{item_id}", status_code=204)
def delete_queue_item(item_id: int, db: Db) -> None:
    item = db.get(QueueItem, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Item da fila não encontrado")
    db.delete(item)
    db.flush()
    normalize_queue_positions(db)
    db.commit()


# ---------------------------------------------------------------- configurações
# Adiantamento global da letra (segundos): positivo = linha antes da voz.
# Padrão 0,5 inclusive em banco existente sem a chave; faixa -2,0..+2,0
# em passos de 0,1. Um 0 salvo pelo operador é respeitado.
LYRIC_LEAD_DEFAULT = 0.5


def normalize_lyric_lead(value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return LYRIC_LEAD_DEFAULT
    return round(min(2.0, max(-2.0, float(value))) * 10) / 10


def normalize_app_settings(value: Any) -> Any:
    if not isinstance(value, dict):
        return value
    normalized = dict(value)
    normalized["lyricLeadSeconds"] = normalize_lyric_lead(
        normalized.get("lyricLeadSeconds")
    )
    return normalized


@router.get("/settings")
def get_all_settings(db: Db) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for setting in db.scalars(select(Setting)).all():
        # Tokens/credenciais nunca saem por aqui (Spotify tem tabela própria).
        if setting.key == PROJECTION_SETTING_KEY or setting.key.startswith(("spotify", "apibible")):
            continue
        try:
            result[setting.key] = json.loads(setting.value_json)
        except json.JSONDecodeError:
            result[setting.key] = None
    # Instalação/banco existente sem a chave nasce com o padrão 0,5s.
    result["app_settings"] = normalize_app_settings(
        result.get("app_settings") or {}
    )
    return result


@router.get("/settings/{key}")
def get_setting(key: str, db: Db) -> dict[str, Any]:
    if key.startswith(("spotify", "apibible")):
        return {"key": key, "value": None}
    setting = db.get(Setting, key)
    value = json.loads(setting.value_json) if setting else None
    if key == "app_settings":
        value = normalize_app_settings(value or {})
    return {"key": key, "value": value}


@router.put("/settings/{key}")
def put_setting(key: str, payload: SettingIn, db: Db) -> dict[str, Any]:
    if key.startswith(("spotify", "apibible")):
        raise HTTPException(
            status_code=403,
            detail="Use a aba Configurações para a integração com o Spotify.",
        )
    value = (
        normalize_app_settings(payload.value)
        if key == "app_settings"
        else payload.value
    )
    setting = db.get(Setting, key)
    encoded = json.dumps(value, ensure_ascii=False)
    if setting is None:
        db.add(Setting(key=key, value_json=encoded))
    else:
        setting.value_json = encoded
    db.commit()
    return {"key": key, "value": value}


# ---------------------------------------------------------------- mídia enviada
@router.get("/media")
def list_media(db: Db) -> list[dict[str, Any]]:
    return [
        {
            "id": asset.id,
            "kind": asset.kind,
            "name": asset.name,
            "url": f"/api/media/{asset.id}",
            "content_type": asset.content_type,
            "size_bytes": asset.size_bytes,
        }
        for asset in db.scalars(select(MediaAsset).order_by(MediaAsset.id.desc())).all()
    ]


@router.post("/media/upload", status_code=201)
async def upload_media(
    db: Db,
    file: Annotated[UploadFile, File()],
    kind: Annotated[str, Form()] = "background",
) -> dict[str, Any]:
    settings = get_settings()
    content = await file.read(settings.max_upload_bytes + 1)
    if len(content) > settings.max_upload_bytes:
        raise HTTPException(status_code=413, detail="Imagem maior que 10 MB")
    detected = _detect_image(content)
    if detected is None:
        raise HTTPException(status_code=422, detail="Envie uma imagem PNG, JPEG, WebP ou GIF")
    content_type, extension = detected
    settings.media_path.mkdir(parents=True, exist_ok=True)
    filename = f"{secrets.token_hex(16)}{extension}"
    path = settings.media_path / filename
    path.write_bytes(content)
    asset = MediaAsset(
        kind=kind if kind in {"background", "logo"} else "background",
        name=Path(file.filename or "imagem").name[:300],
        filename=filename,
        content_type=content_type,
        size_bytes=len(content),
    )
    db.add(asset)
    db.commit()
    db.refresh(asset)
    return {"id": asset.id, "kind": asset.kind, "name": asset.name, "url": f"/api/media/{asset.id}"}


@router.get("/media/{asset_id}")
def get_media(asset_id: int, db: Db) -> FileResponse:
    asset = db.get(MediaAsset, asset_id)
    if asset is None:
        raise HTTPException(status_code=404, detail="Imagem não encontrada")
    path = get_settings().media_path / Path(asset.filename).name
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Arquivo da imagem não encontrado")
    return FileResponse(path, media_type=asset.content_type)


@router.delete("/media/{asset_id}", status_code=204)
def delete_media(asset_id: int, db: Db) -> None:
    asset = db.get(MediaAsset, asset_id)
    if asset is None:
        raise HTTPException(status_code=404, detail="Imagem não encontrada")
    path = get_settings().media_path / Path(asset.filename).name
    db.delete(asset)
    db.commit()
    path.unlink(missing_ok=True)


# ---------------------------------------------------------------- Bíblia
def _verse_count(db: Session, version: BibleVersion) -> int:
    return db.scalar(
        select(func.count(BibleVerse.id)).where(BibleVerse.version_id == version.id)
    ) or 0


def bible_catalog_out(db: Session) -> list[dict[str, Any]]:
    """Versões livres do catálogo + importadas pela igreja (data/)."""
    result = []
    for entry in free_bible_catalog():
        version = db.scalar(select(BibleVersion).where(BibleVersion.code == entry["code"]))
        count = _verse_count(db, version) if version else 0
        result.append(
            {
                **entry,
                "downloaded": bool(version and version.downloaded and count),
                "verse_count": count,
            }
        )
    imported = db.scalars(
        select(BibleVersion).where(BibleVersion.kind == "imported").order_by(BibleVersion.name)
    ).all()
    for version in imported:
        count = _verse_count(db, version)
        result.append(
            {
                "code": version.code,
                "name": version.name,
                "abbreviation": version.abbreviation or version.code,
                "language": version.language,
                "license_name": version.license_name,
                "attribution": version.attribution,
                "source_url": "",
                "source_format": "usfx",
                "downloadable": False,
                "kind": "imported",
                "draft": False,
                "completeness": version.completeness,
                "size_label": "",
                "downloaded": bool(version.downloaded and count),
                "verse_count": count,
            }
        )
    return result


@router.get("/bible/catalog")
def bible_catalog(db: Db) -> list[dict[str, Any]]:
    return bible_catalog_out(db)


@router.post("/bible/{code}/download")
async def download_bible(code: str, db: Db) -> dict[str, Any]:
    entry = next((item for item in free_bible_catalog() if item["code"] == code), None)
    if entry is None or not entry["downloadable"] or not entry["source_url"]:
        raise HTTPException(status_code=404, detail="Versão sem fonte livre configurada")
    # Download, parse e gravação todos tratados: qualquer falha vira
    # mensagem acionável em português na tela — nunca um 500 cru.
    try:
        async with httpx.AsyncClient(timeout=60, follow_redirects=True) as client:
            async with client.stream("GET", entry["source_url"]) as response:
                response.raise_for_status()
                chunks: list[bytes] = []
                total = 0
                async for chunk in response.aiter_bytes():
                    total += len(chunk)
                    if total > 40 * 1024 * 1024:
                        raise HTTPException(
                            status_code=502,
                            detail="O arquivo da versão bíblica é grande demais. "
                            "Tente de novo; se repetir, avise o suporte da plataforma.",
                        )
                    chunks.append(chunk)
        raw = b"".join(chunks)
    except HTTPException:
        raise
    except (httpx.HTTPError, httpx.InvalidURL) as exc:
        logger.warning("Download da Bíblia %s falhou: %s", code, exc)
        raise HTTPException(
            status_code=502,
            detail="Não foi possível baixar a Bíblia agora (a fonte não respondeu). "
            "Confira a internet do computador e clique em Baixar de novo.",
        ) from exc
    try:
        looks_xml = raw.lstrip(b"\xef\xbb\xbf \t\r\n").startswith(b"<")
        if entry.get("source_format") == "usfx" or looks_xml:
            verses = parse_bible_usfx(raw)
        else:
            verses = parse_bible_json(json.loads(raw.decode("utf-8-sig")))
    except (ValueError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        logger.warning("Parse da Bíblia %s falhou: %s", code, exc)
        raise HTTPException(
            status_code=502,
            detail="O arquivo baixado da Bíblia veio em formato inesperado. "
            "Clique em Baixar de novo; se repetir, a fonte pode ter mudado.",
        ) from exc
    if len(verses) < 1000:
        raise HTTPException(
            status_code=502,
            detail="A fonte baixada não trouxe versículos válidos. "
            "Clique em Baixar de novo em alguns minutos.",
        )
    try:
        version = db.scalar(select(BibleVersion).where(BibleVersion.code == code))
        if version is None:
            # Campos obrigatórios antes do flush: criar só com o código
            # estourava NOT NULL em bible_versions.name (o 500 original).
            version = BibleVersion(code=code, name=entry["name"])
            db.add(version)
            db.flush()
        version.name = entry["name"]
        version.language = entry["language"]
        version.license_name = entry["license_name"]
        version.attribution = entry["attribution"]
        version.source_url = entry["source_url"]
        version.kind = "free"
        version.abbreviation = entry.get("abbreviation", "")
        version.completeness = entry.get("completeness", "completa")
        version.downloaded = True
        db.execute(delete(BibleVerse).where(BibleVerse.version_id == version.id))
        db.bulk_insert_mappings(
            BibleVerse,
            [
                {
                    "version_id": version.id,
                    "book": verse["book"],
                    "chapter": verse["chapter"],
                    "verse": verse["verse"],
                    "text": verse["text"],
                }
                for verse in verses
            ],
        )
        db.commit()
    except HTTPException:
        db.rollback()
        raise
    except Exception as exc:  # banco local: desfaz tudo e avisa em português
        db.rollback()
        logger.exception("Gravação da Bíblia %s falhou", code)
        raise HTTPException(
            status_code=502,
            detail="A Bíblia baixou, mas não foi possível salvar no banco local. "
            "Confira o espaço em disco da pasta data/ e clique em Baixar de novo.",
        ) from exc
    return {"code": code, "name": entry["name"], "verse_count": len(verses)}


@router.delete("/bible/{code}", status_code=204)
def remove_bible(code: str, db: Db) -> None:
    version = db.scalar(select(BibleVersion).where(BibleVersion.code == code))
    if version is None:
        raise HTTPException(status_code=404, detail="Versão não baixada")
    db.execute(delete(BibleVerse).where(BibleVerse.version_id == version.id))
    if version.kind == "imported":
        # Arquivo da igreja: remover apaga a versão importada por completo.
        db.delete(version)
    else:
        version.downloaded = False
    db.commit()


def downloaded_version(db: Session, code: str) -> BibleVersion:
    version = db.scalar(select(BibleVersion).where(BibleVersion.code == code))
    if version is None or not version.downloaded:
        raise HTTPException(status_code=404, detail="Baixe esta versão da Bíblia primeiro")
    return version


def verse_out(verse: BibleVerse, version: BibleVersion) -> dict[str, Any]:
    return {
        "book": verse.book,
        "chapter": verse.chapter,
        "verse": verse.verse,
        "text": verse.text,
        "reference": format_reference(verse.book, verse.chapter, verse.verse, verse.verse),
        "version_code": version.code,
        "version_name": version.name,
        "attribution": version.attribution,
    }


def ordered_bible_verses(db: Session, version: BibleVersion) -> list[BibleVerse]:
    """Todos os versículos da versão na sequência bíblica (livro, capítulo,
    versículo). É a base da navegação anterior/próximo do controle."""
    verses = db.scalars(
        select(BibleVerse).where(BibleVerse.version_id == version.id)
    ).all()
    verses.sort(
        key=lambda item: (BOOK_ORDER.get(item.book, 999), item.chapter, item.verse)
    )
    return verses


def passage_reference(verses: list[BibleVerse], mode: str) -> str:
    first, last = verses[0], verses[-1]
    if mode == "chapter":
        return f"{first.book} {first.chapter}"
    if len(verses) == 1:
        return format_reference(first.book, first.chapter, first.verse, first.verse)
    if first.book == last.book and first.chapter == last.chapter:
        return format_reference(first.book, first.chapter, first.verse, last.verse)
    if first.book == last.book:
        return f"{first.book} {first.chapter}:{first.verse}–{last.chapter}:{last.verse}"
    return (
        f"{first.book} {first.chapter}:{first.verse} – "
        f"{last.book} {last.chapter}:{last.verse}"
    )


def passage_out(
    version: BibleVersion,
    verses: list[BibleVerse],
    mode: str,
    has_previous: bool,
    has_next: bool,
) -> dict[str, Any]:
    first = verses[0]
    return {
        "reference": passage_reference(verses, mode),
        "version_code": version.code,
        "version_name": version.name,
        "attribution": version.attribution,
        "verses": [verse_out(verse, version) for verse in verses],
        "text": " ".join(f"{verse.verse} {verse.text}" for verse in verses),
        # Posição para o controle anterior/próximo da aba Bíblia.
        "book": first.book,
        "chapter": first.chapter,
        "verse_start": None if mode == "chapter" else first.verse,
        "verse_count": len(verses),
        "mode": mode,
        "has_previous": has_previous,
        "has_next": has_next,
    }


def passage_with_navigation(
    db: Session, version: BibleVersion, verses: list[BibleVerse], mode: str
) -> dict[str, Any]:
    ordered = ordered_bible_verses(db, version)
    index = {verse.id: position for position, verse in enumerate(ordered)}
    start = index[verses[0].id]
    if mode == "chapter":
        chapters = list(dict.fromkeys((v.book, v.chapter) for v in ordered))
        chapter_index = chapters.index((verses[0].book, verses[0].chapter))
        return passage_out(
            version, verses, mode,
            has_previous=chapter_index > 0,
            has_next=chapter_index < len(chapters) - 1,
        )
    return passage_out(
        version, verses, mode,
        has_previous=start > 0,
        has_next=start + len(verses) < len(ordered),
    )


@router.get("/bible/{code}/reference")
async def bible_reference(code: str, q: str, db: Db) -> dict[str, Any]:
    if code.startswith(API_CODE_PREFIX):
        return await apibible_reference(db, code, q)
    version = downloaded_version(db, code)
    parsed = parse_reference(q)
    if parsed is None:
        raise HTTPException(
            status_code=422, detail="Referência não reconhecida. Ex.: Jo 3:16 ou Salmos 23:1"
        )
    query = select(BibleVerse).where(
        BibleVerse.version_id == version.id,
        BibleVerse.book == parsed["book"],
        BibleVerse.chapter == parsed["chapter"],
    )
    if parsed["verse_start"] is not None:
        query = query.where(
            BibleVerse.verse >= parsed["verse_start"],
            BibleVerse.verse <= parsed["verse_end"],
        )
    verses = db.scalars(query.order_by(BibleVerse.verse)).all()
    if not verses:
        if (
            version.completeness == "novo-testamento"
            and BOOK_ORDER.get(parsed["book"], 999) < NEW_TESTAMENT_START
        ):
            raise HTTPException(
                status_code=404,
                detail=(
                    f"{version.name} traz só o Novo Testamento; "
                    f"{parsed['book']} fica no Antigo Testamento. "
                    "Escolha uma versão completa para esta leitura."
                ),
            )
        raise HTTPException(status_code=404, detail="Referência não encontrada nesta versão")
    mode = "chapter" if parsed["verse_start"] is None else "verse"
    return passage_with_navigation(db, version, list(verses), mode)


@router.get("/bible/{code}/navigate")
async def bible_navigate(
    code: str,
    book: str,
    chapter: int,
    direction: str,
    db: Db,
    verse_start: int | None = None,
    verse_count: int = 1,
    mode: str = "verse",
) -> dict[str, Any]:
    """Versículo anterior/próximo na sequência bíblica da versão baixada.

    - versículo único: anda um versículo, atravessando capítulo e livro;
    - faixa (verse_count > 1): desloca a faixa um versículo mantendo o
      tamanho (Jo 3:16-17 → 3:17-18);
    - capítulo inteiro (mode=chapter): anda capítulo a capítulo.
    """
    if code.startswith(API_CODE_PREFIX):
        return await apibible_navigate(
            db, code, book, chapter, direction, verse_start, verse_count, mode
        )
    version = downloaded_version(db, code)
    if direction not in {"previous", "next"}:
        raise HTTPException(status_code=422, detail="Direção inválida: use previous ou next")
    if mode not in {"verse", "chapter"}:
        raise HTTPException(status_code=422, detail="Modo inválido: use verse ou chapter")
    canonical = canonical_book(book)
    if canonical is None:
        raise HTTPException(status_code=422, detail="Livro não reconhecido")
    ordered = ordered_bible_verses(db, version)
    step = 1 if direction == "next" else -1

    if mode == "chapter":
        chapters = list(dict.fromkeys((v.book, v.chapter) for v in ordered))
        if (canonical, chapter) not in chapters:
            raise HTTPException(status_code=404, detail="Capítulo não encontrado nesta versão")
        target = chapters.index((canonical, chapter)) + step
        if target < 0:
            raise HTTPException(status_code=404, detail="Você já está no primeiro capítulo")
        if target >= len(chapters):
            raise HTTPException(status_code=404, detail="Você já está no último capítulo")
        target_book, target_chapter = chapters[target]
        verses = [
            verse for verse in ordered
            if verse.book == target_book and verse.chapter == target_chapter
        ]
        return passage_out(
            version, verses, "chapter",
            has_previous=target > 0, has_next=target < len(chapters) - 1,
        )

    if verse_start is None or verse_start < 1 or verse_count < 1:
        raise HTTPException(status_code=422, detail="Informe o versículo inicial da passagem")
    index = next(
        (
            position for position, verse in enumerate(ordered)
            if verse.book == canonical
            and verse.chapter == chapter
            and verse.verse == verse_start
        ),
        None,
    )
    if index is None:
        raise HTTPException(status_code=404, detail="Versículo não encontrado nesta versão")
    target = index + step
    if target < 0:
        raise HTTPException(status_code=404, detail="Você já está no primeiro versículo")
    if target + verse_count > len(ordered):
        raise HTTPException(status_code=404, detail="Você já está no último versículo")
    verses = ordered[target:target + verse_count]
    return passage_out(
        version, verses, "verse",
        has_previous=target > 0,
        has_next=target + verse_count < len(ordered),
    )


@router.get("/bible/{code}/search")
async def bible_search(
    code: str, q: str, db: Db, limit: int = 30
) -> list[dict[str, Any]]:
    if code.startswith(API_CODE_PREFIX):
        return await apibible_search(db, code, q, limit)
    version = downloaded_version(db, code)
    term = q.strip()
    if len(term) < 3:
        raise HTTPException(status_code=422, detail="Digite pelo menos 3 letras para buscar")
    verses = db.scalars(
        select(BibleVerse)
        .where(BibleVerse.version_id == version.id, BibleVerse.text.ilike(f"%{term}%"))
        .limit(max(1, min(limit, 100)))
    ).all()
    verses.sort(key=lambda item: (BOOK_ORDER.get(item.book, 999), item.chapter, item.verse))
    return [verse_out(verse, version) for verse in verses]


@router.get("/bible/books")
def bible_books() -> list[dict[str, Any]]:
    return [
        {"order": index + 1, "name": name, "abbreviations": list(abbrs)}
        for index, (name, abbrs, _) in enumerate(BOOKS)
    ]


# ------------------------------------------------- Bíblia: API.Bible
# Versões licenciadas (ARA, NAA, NVT, NTLH, ARC, PtNVI...) com a chave da
# própria igreja. O código da versão no seletor é "API:<bible_id>"; busca,
# controle anterior/próximo e projeção reusam o mesmo formato das livres.
API_CODE_PREFIX = "API:"
APIBIBLE_CACHE_DAYS = 30


def get_apibible_connection(db: Session) -> ApiBibleConnection:
    connection = db.get(ApiBibleConnection, 1)
    if connection is None:
        connection = ApiBibleConnection(id=1)
        db.add(connection)
        db.commit()
        db.refresh(connection)
    return connection


def apibible_version_out(version: ApiBibleVersion) -> dict[str, Any]:
    return {
        "code": f"{API_CODE_PREFIX}{version.bible_id}",
        "bible_id": version.bible_id,
        "name": version.name,
        "abbreviation": version.abbreviation,
        "language": version.language,
        "copyright": version.copyright,
        "info": version.info,
        "kind": "apibible",
    }


def apibible_status_out(db: Session) -> dict[str, Any]:
    connection = get_apibible_connection(db)
    versions = db.scalars(
        select(ApiBibleVersion).order_by(ApiBibleVersion.abbreviation, ApiBibleVersion.name)
    ).all()
    cache_entries = db.scalar(select(func.count(ApiBibleCache.id))) or 0
    return {
        # A chave nunca volta ao frontend: só o fato de estar salva.
        "configured": bool(connection.api_key),
        "key_masked": "••••••••" if connection.api_key else "",
        "last_error": connection.last_error,
        "last_tested_at": (
            connection.last_tested_at.isoformat() if connection.last_tested_at else None
        ),
        "versions": [apibible_version_out(version) for version in versions],
        "cache_entries": cache_entries,
        "cache_days": APIBIBLE_CACHE_DAYS,
    }


@router.get("/bible/apibible/status")
def apibible_status(db: Db) -> dict[str, Any]:
    return apibible_status_out(db)


@router.put("/bible/apibible/key")
def apibible_save_key(payload: dict[str, Any], db: Db) -> dict[str, Any]:
    api_key = str(payload.get("api_key") or "").strip()
    if len(api_key) < 8:
        raise HTTPException(
            status_code=422,
            detail="Cole a chave completa gerada em api.bible e tente de novo.",
        )
    connection = get_apibible_connection(db)
    connection.api_key = api_key
    connection.last_error = ""
    db.commit()
    return apibible_status_out(db)


@router.delete("/bible/apibible/key")
def apibible_remove_key(db: Db) -> dict[str, Any]:
    connection = get_apibible_connection(db)
    connection.api_key = ""
    connection.last_error = ""
    connection.last_tested_at = None
    # Sem chave/licença, texto licenciado não fica guardado na plataforma.
    db.execute(delete(ApiBibleCache))
    db.execute(delete(ApiBibleVersion))
    db.commit()
    return apibible_status_out(db)


@router.post("/bible/apibible/test")
async def apibible_test(db: Db) -> dict[str, Any]:
    connection = get_apibible_connection(db)
    if not connection.api_key:
        raise HTTPException(
            status_code=422,
            detail="Salve a chave da API.Bible da igreja antes de testar a conexão.",
        )
    try:
        payload = await api_bible_get(
            connection.api_key,
            "/bibles",
            {"language": "por", "include-full-details": "true"},
        )
    except ApiBibleError as exc:
        connection.last_error = exc.message
        db.commit()
        raise HTTPException(status_code=exc.status, detail=exc.message) from exc
    bibles = payload.get("data") or []
    db.execute(delete(ApiBibleVersion))
    for item in bibles:
        if not isinstance(item, dict) or not item.get("id"):
            continue
        language = item.get("language") or {}
        db.add(
            ApiBibleVersion(
                bible_id=str(item["id"]),
                name=str(item.get("name") or item.get("abbreviation") or item["id"]),
                abbreviation=str(item.get("abbreviation") or ""),
                language=str(language.get("id") or "por") if isinstance(language, dict) else "por",
                copyright=str(item.get("copyright") or ""),
                info=str(item.get("info") or ""),
            )
        )
    connection.last_error = ""
    connection.last_tested_at = datetime.now(UTC)
    db.commit()
    return apibible_status_out(db)


def _apibible_version(db: Session, code: str) -> tuple[ApiBibleConnection, ApiBibleVersion]:
    connection = get_apibible_connection(db)
    if not connection.api_key:
        raise HTTPException(
            status_code=422,
            detail=(
                "Cadastre a chave da API.Bible da igreja na seção "
                "“Versões licenciadas — API.Bible” abaixo das buscas."
            ),
        )
    bible_id = code.removeprefix(API_CODE_PREFIX)
    version = db.scalar(
        select(ApiBibleVersion).where(ApiBibleVersion.bible_id == bible_id)
    )
    if version is None:
        raise HTTPException(
            status_code=404,
            detail=(
                "Esta versão da API.Bible ainda não foi carregada. Clique em "
                "“Testar conexão” na seção da API.Bible para atualizar a lista."
            ),
        )
    return connection, version


async def _apibible_cached_get(
    db: Session,
    connection: ApiBibleConnection,
    version: ApiBibleVersion,
    path: str,
    params: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], bool]:
    """GET com cache local de 30 dias; devolve (payload, cache_vencido).

    Cache vencido é revalidado na API. Sem internet, o texto vencido é
    servido com aviso (cache_vencido=True) para o operador decidir; erro
    de chave/licença nunca serve texto vencido.
    """
    cache_key = path
    if params:
        cache_key += "?" + "&".join(
            f"{key}={params[key]}" for key in sorted(params)
        )
    row = db.scalar(
        select(ApiBibleCache).where(
            ApiBibleCache.bible_id == version.bible_id,
            ApiBibleCache.cache_key == cache_key,
        )
    )
    now = datetime.now(UTC)
    if row is not None:
        expires = row.expires_at
        if expires.tzinfo is None:
            expires = expires.replace(tzinfo=UTC)
        if expires > now:
            return json.loads(row.payload_json), False
    try:
        payload = await api_bible_get(connection.api_key, path, params)
    except ApiBibleError as exc:
        if row is not None and exc.offline:
            return json.loads(row.payload_json), True
        raise HTTPException(status_code=exc.status, detail=exc.message) from exc
    if row is None:
        row = ApiBibleCache(bible_id=version.bible_id, cache_key=cache_key)
        db.add(row)
    row.payload_json = json.dumps(payload)
    row.fetched_at = now
    row.expires_at = now + timedelta(days=APIBIBLE_CACHE_DAYS)
    db.commit()
    return payload, False


def _apibible_passage_out(
    version: ApiBibleVersion,
    verses: list[dict[str, Any]],
    mode: str,
    *,
    has_previous: bool,
    has_next: bool,
    attribution: str,
    fums_token: str | None,
    cache_expired: bool,
) -> dict[str, Any]:
    first = verses[0]
    reference = passage_reference(
        [
            BibleVerse(
                book=verse["book"], chapter=verse["chapter"],
                verse=verse["verse"], text=verse["text"],
            )
            for verse in verses
        ],
        mode,
    )
    return {
        "reference": reference,
        "version_code": f"{API_CODE_PREFIX}{version.bible_id}",
        "version_name": version.abbreviation or version.name,
        "version_full_name": version.name,
        "attribution": attribution or version.copyright,
        "verses": verses,
        "text": " ".join(f"{verse['verse']} {verse['text']}" for verse in verses),
        "book": first["book"],
        "chapter": first["chapter"],
        "verse_start": None if mode == "chapter" else first["verse"],
        "verse_count": len(verses),
        "mode": mode,
        "has_previous": has_previous,
        "has_next": has_next,
        "source": "apibible",
        "fums_token": fums_token,
        "cache_expired": cache_expired,
        "cache_warning": (
            "Texto da API.Bible em cache vencido (mais de 30 dias) e sem "
            "internet para revalidar. Confira a conexão ou use uma versão "
            "livre baixada."
            if cache_expired else ""
        ),
    }


def _apibible_verses_from_content(
    version: ApiBibleVersion,
    book: str,
    chapter: int,
    content: Any,
    attribution: str,
    *,
    fallback_verse: int | None = None,
) -> list[dict[str, Any]]:
    parsed = parse_content_verses(content)
    verses = []
    for number, text in parsed:
        verse_number = number if number > 0 else (fallback_verse or 1)
        verses.append(
            {
                "book": book,
                "chapter": chapter,
                "verse": verse_number,
                "text": text,
                "reference": format_reference(book, chapter, verse_number, verse_number),
                "version_code": f"{API_CODE_PREFIX}{version.bible_id}",
                "version_name": version.abbreviation or version.name,
                "attribution": attribution or version.copyright,
            }
        )
    return verses


async def _apibible_fetch_verse(
    db: Session, connection: ApiBibleConnection, version: ApiBibleVersion, verse_id: str
) -> tuple[dict[str, Any], str | None, bool]:
    payload, expired = await _apibible_cached_get(
        db, connection, version,
        f"/bibles/{version.bible_id}/verses/{verse_id}", dict(CONTENT_PARAMS),
    )
    meta = payload.get("meta") or {}
    return payload.get("data") or {}, meta.get("fumsToken"), expired


async def _apibible_passage_by_ids(
    db: Session,
    connection: ApiBibleConnection,
    version: ApiBibleVersion,
    start_id: str,
    end_id: str,
    mode: str = "verse",
) -> dict[str, Any]:
    """Passagem da API.Bible a partir de ids de versículo (JHN.3.16)."""
    start = parse_verse_id(start_id)
    if start is None:
        raise HTTPException(status_code=404, detail="Versículo não encontrado nesta versão")
    book, chapter, verse_start = start
    if start_id == end_id:
        data, fums_token, expired = await _apibible_fetch_verse(
            db, connection, version, start_id
        )
        attribution = str(data.get("copyright") or version.copyright)
        verses = _apibible_verses_from_content(
            version, book, chapter, data.get("content"), attribution,
            fallback_verse=verse_start,
        )
        previous = parse_verse_id((data.get("previous") or {}).get("id"))
        following = parse_verse_id((data.get("next") or {}).get("id"))
        return _apibible_passage_out(
            version, verses, mode,
            has_previous=previous is not None, has_next=following is not None,
            attribution=attribution, fums_token=fums_token, cache_expired=expired,
        )
    payload, expired = await _apibible_cached_get(
        db, connection, version,
        f"/bibles/{version.bible_id}/passages/{start_id}-{end_id}",
        dict(CONTENT_PARAMS),
    )
    data = payload.get("data") or {}
    meta = payload.get("meta") or {}
    attribution = str(data.get("copyright") or version.copyright)
    # A faixa pode atravessar capítulo: os números vêm dos marcadores e o
    # capítulo avança quando o número volta a 1.
    verses: list[dict[str, Any]] = []
    current_book, current_chapter, last_number = book, chapter, 0
    for number, text in parse_content_verses(data.get("content")):
        if number > 0 and number <= last_number:
            current_chapter += 1
        last_number = number
        verse_number = number if number > 0 else verse_start
        verses.append(
            {
                "book": current_book,
                "chapter": current_chapter,
                "verse": verse_number,
                "text": text,
                "reference": format_reference(
                    current_book, current_chapter, verse_number, verse_number
                ),
                "version_code": f"{API_CODE_PREFIX}{version.bible_id}",
                "version_name": version.abbreviation or version.name,
                "attribution": attribution,
            }
        )
    if not verses:
        raise HTTPException(status_code=404, detail="Referência não encontrada nesta versão")
    # Ponteiros anterior/próximo vêm do versículo inicial/final (cacheados).
    first_data, _, _ = await _apibible_fetch_verse(db, connection, version, start_id)
    last_data, _, _ = await _apibible_fetch_verse(db, connection, version, end_id)
    previous = parse_verse_id((first_data.get("previous") or {}).get("id"))
    following = parse_verse_id((last_data.get("next") or {}).get("id"))
    return _apibible_passage_out(
        version, verses, mode,
        has_previous=previous is not None, has_next=following is not None,
        attribution=attribution, fums_token=meta.get("fumsToken"),
        cache_expired=expired,
    )


async def _apibible_chapter(
    db: Session,
    connection: ApiBibleConnection,
    version: ApiBibleVersion,
    book: str,
    chapter: int,
) -> dict[str, Any]:
    chapter_id = f"{BOOK_CODES[book]}.{chapter}"
    payload, expired = await _apibible_cached_get(
        db, connection, version,
        f"/bibles/{version.bible_id}/chapters/{chapter_id}", dict(CONTENT_PARAMS),
    )
    data = payload.get("data") or {}
    meta = payload.get("meta") or {}
    attribution = str(data.get("copyright") or version.copyright)
    verses = _apibible_verses_from_content(
        version, book, chapter, data.get("content"), attribution
    )
    if not verses:
        raise HTTPException(status_code=404, detail="Capítulo não encontrado nesta versão")
    previous = parse_chapter_id((data.get("previous") or {}).get("id"))
    following = parse_chapter_id((data.get("next") or {}).get("id"))
    return _apibible_passage_out(
        version, verses, "chapter",
        has_previous=previous is not None, has_next=following is not None,
        attribution=attribution, fums_token=meta.get("fumsToken"),
        cache_expired=expired,
    )


async def apibible_reference(db: Session, code: str, q: str) -> dict[str, Any]:
    connection, version = _apibible_version(db, code)
    parsed = parse_reference(q)
    if parsed is None:
        raise HTTPException(
            status_code=422, detail="Referência não reconhecida. Ex.: Jo 3:16 ou Salmos 23:1"
        )
    book_code = BOOK_CODES[parsed["book"]]
    if parsed["verse_start"] is None:
        return await _apibible_chapter(
            db, connection, version, parsed["book"], parsed["chapter"]
        )
    start_id = f"{book_code}.{parsed['chapter']}.{parsed['verse_start']}"
    end_id = f"{book_code}.{parsed['chapter']}.{parsed['verse_end']}"
    return await _apibible_passage_by_ids(db, connection, version, start_id, end_id)


async def apibible_navigate(
    db: Session,
    code: str,
    book: str,
    chapter: int,
    direction: str,
    verse_start: int | None,
    verse_count: int,
    mode: str,
) -> dict[str, Any]:
    connection, version = _apibible_version(db, code)
    if direction not in {"previous", "next"}:
        raise HTTPException(status_code=422, detail="Direção inválida: use previous ou next")
    if mode not in {"verse", "chapter"}:
        raise HTTPException(status_code=422, detail="Modo inválido: use verse ou chapter")
    canonical = canonical_book(book)
    if canonical is None:
        raise HTTPException(status_code=422, detail="Livro não reconhecido")
    if mode == "chapter":
        current = await _apibible_chapter(db, connection, version, canonical, chapter)
        # Rebusca os ponteiros do capítulo atual (cache) para o alvo.
        chapter_id = f"{BOOK_CODES[canonical]}.{chapter}"
        payload, _ = await _apibible_cached_get(
            db, connection, version,
            f"/bibles/{version.bible_id}/chapters/{chapter_id}", dict(CONTENT_PARAMS),
        )
        data = payload.get("data") or {}
        target = parse_chapter_id((data.get(direction) or {}).get("id"))
        if target is None:
            raise HTTPException(
                status_code=404,
                detail=(
                    "Você já está no primeiro capítulo"
                    if direction == "previous" else "Você já está no último capítulo"
                ),
            )
        _ = current
        return await _apibible_chapter(db, connection, version, target[0], target[1])
    if verse_start is None or verse_start < 1 or verse_count < 1:
        raise HTTPException(status_code=422, detail="Informe o versículo inicial da passagem")
    current_id = f"{BOOK_CODES[canonical]}.{chapter}.{verse_start}"
    data, _, _ = await _apibible_fetch_verse(db, connection, version, current_id)
    target_id = (data.get(direction) or {}).get("id")
    if parse_verse_id(target_id) is None:
        raise HTTPException(
            status_code=404,
            detail=(
                "Você já está no primeiro versículo"
                if direction == "previous" else "Você já está no último versículo"
            ),
        )
    # Faixa: desloca mantendo o tamanho, seguindo os ponteiros next.
    end_id = target_id
    for _ in range(verse_count - 1):
        step_data, _, _ = await _apibible_fetch_verse(db, connection, version, end_id)
        next_id = (step_data.get("next") or {}).get("id")
        if parse_verse_id(next_id) is None:
            raise HTTPException(
                status_code=404, detail="Você já está no último versículo"
            )
        end_id = next_id
    return await _apibible_passage_by_ids(db, connection, version, target_id, end_id)


async def apibible_search(
    db: Session, code: str, q: str, limit: int = 30
) -> list[dict[str, Any]]:
    connection, version = _apibible_version(db, code)
    term = q.strip()
    if len(term) < 3:
        raise HTTPException(status_code=422, detail="Digite pelo menos 3 letras para buscar")
    payload, expired = await _apibible_cached_get(
        db, connection, version,
        f"/bibles/{version.bible_id}/search",
        {"query": term, "limit": str(max(1, min(limit, 100))), "sort": "canonical"},
    )
    data = payload.get("data") or {}
    meta = payload.get("meta") or {}
    raw_verses = data.get("verses") if isinstance(data, dict) else []
    results: list[dict[str, Any]] = []
    for item in raw_verses or []:
        if not isinstance(item, dict):
            continue
        position = parse_verse_id(item.get("id") or item.get("orgId"))
        text = re.sub(r"\s+", " ", str(item.get("text") or "")).strip()
        if position is None or not text:
            continue
        book, chapter, verse = position
        results.append(
            {
                "book": book,
                "chapter": chapter,
                "verse": verse,
                "text": text,
                "reference": format_reference(book, chapter, verse, verse),
                "version_code": f"{API_CODE_PREFIX}{version.bible_id}",
                "version_name": version.abbreviation or version.name,
                "attribution": version.copyright,
                "fums_token": meta.get("fumsToken"),
                "cache_expired": expired,
            }
        )
    return results


# ------------------------------------------------- Bíblia: importação
@router.post("/bible/import")
async def import_bible(
    db: Db,
    file: UploadFile = File(...),
    name: str = Form(...),
    abbreviation: str = Form(...),
    license_name: str = Form(""),
    attribution: str = Form(""),
    confirm_rights: bool = Form(False),
) -> dict[str, Any]:
    """Importa USFX/JSON que a igreja possua legalmente (só em data/)."""
    if not confirm_rights:
        raise HTTPException(
            status_code=422,
            detail=(
                "Confirme que a igreja tem direito de usar este arquivo "
                "antes de importar."
            ),
        )
    clean_name = name.strip()
    sigla = re.sub(r"[^A-Za-z0-9]", "", abbreviation.strip().upper())[:12]
    if not clean_name or not sigla:
        raise HTTPException(
            status_code=422, detail="Informe nome e sigla da versão importada."
        )
    raw = await file.read()
    if len(raw) > 40 * 1024 * 1024:
        raise HTTPException(status_code=422, detail="Arquivo grande demais (máx. 40 MB).")
    try:
        looks_xml = raw.lstrip(b"\xef\xbb\xbf \t\r\n").startswith(b"<")
        verses = (
            parse_bible_usfx(raw)
            if looks_xml
            else parse_bible_json(json.loads(raw.decode("utf-8-sig")))
        )
    except (ValueError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise HTTPException(
            status_code=422,
            detail="Arquivo não reconhecido. Envie a Bíblia em USFX (XML) ou JSON aberto.",
        ) from exc
    if len(verses) < 100:
        raise HTTPException(
            status_code=422,
            detail="O arquivo trouxe poucos versículos válidos. Confira o formato USFX.",
        )
    books_present = {verse["book"] for verse in verses}
    has_old = any(
        BOOK_ORDER.get(book, 999) < NEW_TESTAMENT_START for book in books_present
    )
    has_extra = any(BOOK_ORDER.get(book, 0) >= 66 for book in books_present)
    completeness = (
        "completa+adicionais" if has_extra
        else "completa" if has_old
        else "novo-testamento"
    )
    code = f"IMP-{sigla}"
    try:
        version = db.scalar(select(BibleVersion).where(BibleVersion.code == code))
        if version is None:
            version = BibleVersion(code=code, name=clean_name)
            db.add(version)
            db.flush()
        version.name = clean_name
        version.abbreviation = sigla
        version.kind = "imported"
        version.completeness = completeness
        version.license_name = license_name.strip() or "Licença declarada pela igreja"
        version.attribution = (
            attribution.strip()
            or f"{clean_name} — arquivo importado pela igreja, uso local."
        )
        version.source_url = ""
        version.downloaded = True
        db.execute(delete(BibleVerse).where(BibleVerse.version_id == version.id))
        db.bulk_insert_mappings(
            BibleVerse,
            [
                {
                    "version_id": version.id,
                    "book": verse["book"],
                    "chapter": verse["chapter"],
                    "verse": verse["verse"],
                    "text": verse["text"],
                }
                for verse in verses
            ],
        )
        db.commit()
    except HTTPException:
        db.rollback()
        raise
    except Exception as exc:
        db.rollback()
        logger.exception("Importação da Bíblia %s falhou", code)
        raise HTTPException(
            status_code=502,
            detail="Não foi possível salvar a versão importada no banco local.",
        ) from exc
    return {"code": code, "name": clean_name, "verse_count": len(verses)}


# ---------------------------------------------------------------- projeção
# ---------------------------------------------------------------- backup
@router.get("/backup/download")
def download_backup() -> Response:
    try:
        content, _manifest = backup_service.create_backup_bytes()
    except backup_service.BackupError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    filename = backup_service.backup_filename()
    return Response(
        content=content,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


async def _read_backup_upload(file: UploadFile) -> bytes:
    content = await file.read()
    if len(content) > backup_service.MAX_UNCOMPRESSED_BYTES:
        raise HTTPException(status_code=422, detail="Arquivo de backup grande demais.")
    if not content:
        raise HTTPException(status_code=422, detail="Arquivo de backup vazio.")
    return content


@router.post("/backup/inspect")
async def inspect_backup(file: UploadFile = File(...)) -> dict[str, Any]:
    content = await _read_backup_upload(file)
    try:
        manifest = backup_service.inspect_backup(content)
    except backup_service.BackupError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"ok": True, "manifest": manifest}


@router.post("/backup/restore")
async def restore_backup(file: UploadFile = File(...), db: Db = None) -> dict[str, Any]:  # type: ignore[assignment]
    content = await _read_backup_upload(file)
    if db is not None:
        db.close()  # libera o banco antes da troca de arquivo
    try:
        return backup_service.restore_backup(content)
    except backup_service.BackupError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/projection/state")
def get_projection_state() -> dict[str, Any]:
    return hub.state


@router.post("/projection/state")
async def update_projection_state(payload: ProjectionStateIn, db: Db) -> dict[str, Any]:
    state = await hub.update(payload.model_dump(exclude_none=True))
    persist_projection(db, state)
    return state


@router.get("/integrations/status")
def integrations_status(db: Db) -> dict[str, Any]:
    return {
        "spotify": status_out(get_connection(db)),
        "lrclib": {"configured": True, "base_url": get_settings().lrclib_base_url},
        "bible_catalog": bible_catalog_out(db),
        "apibible": apibible_status_out(db),
    }


@router.websocket("/ws/projection")
async def projection_websocket(websocket: WebSocket) -> None:
    await hub.connect(websocket)
    try:
        while True:
            message = await websocket.receive_json()
            if isinstance(message, dict) and isinstance(message.get("state"), dict):
                allowed = ProjectionStateIn(**message["state"]).model_dump(exclude_none=True)
                state = await hub.update(allowed)
                with SessionLocal() as db:
                    persist_projection(db, state)
    except WebSocketDisconnect:
        hub.disconnect(websocket)


# ---------------------------------------------------------------- atualização
@router.get("/update/status")
def update_status() -> dict[str, Any]:
    return updater_service.update_status()


@router.post("/update/check")
def update_check() -> dict[str, Any]:
    return updater_service.check_for_update()


@router.post("/update/apply")
def update_apply() -> dict[str, Any]:
    import os
    import threading

    try:
        result = updater_service.apply_update()
    except updater_service.UpdateError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    # Reinicia o backend para subir com o overlay novo (o Compose tem
    # restart: unless-stopped). Se a versão nova não subir saudável, o
    # entrypoint restaura a anterior sozinho.
    threading.Timer(1.0, lambda: os._exit(0)).start()
    return result
