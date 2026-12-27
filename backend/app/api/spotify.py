"""Rotas da integração Spotify (abas Configurações e Louvor do operador).

Client ID e tokens vivem só no banco local. A única rota que devolve um
token é ``GET /player-token``: o Web Playback SDK oficial exige o access
token no navegador do operador (``getOAuthToken``). Ele expira em ~1h, a
resposta vai com ``Cache-Control: no-store``, o refresh token nunca sai do
servidor local e nenhum token é registrado em log.
O retorno do login (callback) redireciona para o operador já na aba
Configurações, com o resultado na query string.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.schemas import LyricLineOut, LyricOut, SongOut
from app.core.config import get_settings
from app.db.models import Song, SpotifyConnection
from app.db.session import get_db
from app.integrations.spotify import client as spotify
from app.services import playlists as playlist_service

router = APIRouter(prefix="/api/spotify", tags=["spotify"])
Db = Annotated[Session, Depends(get_db)]

CLIENT_ID_PATTERN = re.compile(r"^[A-Za-z0-9]{16,64}$")


class SpotifyConfigIn(BaseModel):
    client_id: str


class PlayIn(BaseModel):
    uri: str = Field(min_length=1, max_length=300)
    device_id: str | None = None
    # Começar já neste ponto da faixa (dois cliques numa linha da letra).
    position_ms: int | None = Field(default=None, ge=0)


class PlayerCommandIn(BaseModel):
    device_id: str | None = None


class SeekIn(BaseModel):
    position_ms: int = Field(ge=0)
    device_id: str | None = None


class ImportTrackIn(BaseModel):
    id: str = ""
    uri: str = ""
    title: str = Field(min_length=1, max_length=300)
    artists: str = ""
    album: str = ""
    duration_seconds: float | None = Field(default=None, gt=0)
    duration_ms: int | None = Field(default=None, ge=0)


def get_connection(db: Session) -> SpotifyConnection:
    connection = db.get(SpotifyConnection, 1)
    if connection is None:
        connection = SpotifyConnection(id=1, client_id=get_settings().spotify_client_id)
        db.add(connection)
        db.commit()
        db.refresh(connection)
    return connection


def _aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def status_out(connection: SpotifyConnection) -> dict[str, Any]:
    """Estado da conexão sem nenhum token."""
    connected = bool(connection.access_token and connection.refresh_token)
    granted_scopes = connection.scope.split() if connection.scope else []
    expires_at = _aware(connection.expires_at)
    return {
        "connected": connected,
        # Player no navegador (CultoNaTela) só com o escopo streaming; conexão
        # antiga sem ele pede uma reconexão única na interface.
        "streaming_ready": connected and spotify.STREAMING_SCOPE in granted_scopes,
        "configured": bool(connection.client_id),
        "client_id": connection.client_id,
        "redirect_uri": get_settings().spotify_redirect_uri,
        "scopes": list(spotify.SPOTIFY_SCOPES),
        "granted_scopes": granted_scopes,
        "account": (
            {
                "id": connection.account_id,
                "display_name": connection.display_name,
                "product": connection.product,
            }
            if connected and (connection.account_id or connection.display_name)
            else None
        ),
        "expires_at": expires_at.isoformat() if connected and expires_at else None,
        "last_error": connection.last_error,
    }


def _save_tokens(connection: SpotifyConnection, payload: dict[str, Any]) -> None:
    connection.access_token = str(payload.get("access_token") or "")
    if payload.get("refresh_token"):
        connection.refresh_token = str(payload["refresh_token"])
    connection.token_type = str(payload.get("token_type") or "Bearer")
    if payload.get("scope"):
        connection.scope = str(payload["scope"])
    expires_in = int(payload.get("expires_in") or 3600)
    connection.expires_at = datetime.now(UTC) + timedelta(seconds=expires_in)
    connection.last_error = ""


def _clear_tokens(connection: SpotifyConnection) -> None:
    connection.access_token = ""
    connection.refresh_token = ""
    connection.scope = ""
    connection.expires_at = None
    connection.account_id = ""
    connection.display_name = ""
    connection.product = ""


@router.get("/status")
def spotify_status(db: Db) -> dict[str, Any]:
    return status_out(get_connection(db))


@router.put("/config")
def save_config(payload: SpotifyConfigIn, db: Db) -> dict[str, Any]:
    client_id = payload.client_id.strip()
    if not CLIENT_ID_PATTERN.match(client_id):
        raise HTTPException(
            status_code=400,
            detail=(
                "Client ID inválido: cole o Client ID do app criado em "
                "developer.spotify.com/dashboard (só letras e números)."
            ),
        )
    connection = get_connection(db)
    if connection.client_id and connection.client_id != client_id:
        # Outro app: os tokens antigos não valem para o novo Client ID.
        _clear_tokens(connection)
    connection.client_id = client_id
    connection.last_error = ""
    db.commit()
    return status_out(connection)


@router.post("/connect")
def connect(db: Db) -> dict[str, Any]:
    connection = get_connection(db)
    if not connection.client_id:
        raise HTTPException(
            status_code=400,
            detail="Salve o Client ID antes de conectar o Spotify.",
        )
    url = spotify.start_authorization(
        connection.client_id, get_settings().spotify_redirect_uri
    )
    return {"authorize_url": url}


@router.get("/callback")
async def callback(
    db: Db,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
) -> RedirectResponse:
    connection = get_connection(db)
    if error:
        message = (
            "O acesso foi negado na tela do Spotify. Tente de novo e aprove o acesso."
            if error == "access_denied"
            else "O Spotify recusou a autorização. Confira o app e tente de novo."
        )
        connection.last_error = message
        db.commit()
        return RedirectResponse(f"/?spotify=negado&motivo={quote(message)}", status_code=303)
    verifier = spotify.consume_pending(state)
    if not code or verifier is None:
        message = (
            "A tentativa de conexão expirou ou não confere (state inválido). "
            "Clique em Conectar Spotify para tentar de novo."
        )
        connection.last_error = message
        db.commit()
        return RedirectResponse(f"/?spotify=erro&motivo={quote(message)}", status_code=303)
    try:
        payload = await spotify.exchange_code(
            connection.client_id, code, verifier, get_settings().spotify_redirect_uri
        )
    except spotify.SpotifyError as exc:
        connection.last_error = exc.message
        db.commit()
        return RedirectResponse(
            f"/?spotify=erro&motivo={quote(exc.message)}", status_code=303
        )
    _save_tokens(connection, payload)
    try:
        account = await spotify.fetch_account(connection.access_token)
        connection.account_id = account["account_id"]
        connection.display_name = account["display_name"]
        connection.product = account["product"]
    except spotify.SpotifyError:
        pass  # conectado mesmo sem o nome da conta; a biblioteca confirma depois
    db.commit()
    return RedirectResponse("/?spotify=conectado", status_code=303)


@router.post("/disconnect")
def disconnect(db: Db) -> dict[str, Any]:
    connection = get_connection(db)
    _clear_tokens(connection)
    connection.last_error = ""
    db.commit()
    return status_out(connection)


async def _fresh_access_token(db: Session, connection: SpotifyConnection) -> str:
    if not connection.access_token or not connection.refresh_token:
        raise HTTPException(
            status_code=400,
            detail="Spotify não conectado. Salve o Client ID e clique em Conectar Spotify.",
        )
    expires_at = _aware(connection.expires_at)
    if expires_at and expires_at > datetime.now(UTC) + timedelta(seconds=60):
        return connection.access_token
    try:
        payload = await spotify.refresh_access_token(
            connection.client_id, connection.refresh_token
        )
    except spotify.SpotifyError as exc:
        connection.last_error = exc.message
        db.commit()
        raise HTTPException(status_code=401, detail=exc.message) from exc
    _save_tokens(connection, payload)
    db.commit()
    return connection.access_token


@router.get("/player-token")
async def player_token(db: Db) -> JSONResponse:
    """Access token para o Web Playback SDK no navegador do operador.

    O SDK oficial pede o token via ``getOAuthToken``; sem entregá-lo ao
    navegador não há player local. Só o access token (expira em ~1h, com
    refresh automático aqui no backend) — nunca o refresh token.
    """
    connection = get_connection(db)
    if not connection.access_token or not connection.refresh_token:
        raise HTTPException(
            status_code=400,
            detail=(
                "Spotify não conectado. Conecte na aba Configurações para "
                "ativar o player CultoNaTela neste navegador."
            ),
        )
    granted_scopes = connection.scope.split() if connection.scope else []
    if spotify.STREAMING_SCOPE not in granted_scopes:
        raise HTTPException(
            status_code=403,
            detail=(
                "Para tocar neste navegador, reconecte o Spotify uma vez "
                "para autorizar o player (permissão de streaming ainda não "
                "concedida nesta conexão)."
            ),
        )
    if connection.product and connection.product != "premium":
        raise HTTPException(
            status_code=403,
            detail=(
                "O player neste navegador exige conta Spotify Premium. "
                "Confira o plano da conta conectada ou toque em um "
                "dispositivo externo."
            ),
        )
    access_token = await _fresh_access_token(db, connection)
    expires_at = _aware(connection.expires_at)
    return JSONResponse(
        {
            "access_token": access_token,
            "expires_at": expires_at.isoformat() if expires_at else None,
        },
        headers={"Cache-Control": "no-store"},
    )


@router.post("/library")
async def library(db: Db) -> dict[str, Any]:
    """Testa a conexão e devolve o resumo real da biblioteca da conta."""
    connection = get_connection(db)
    access_token = await _fresh_access_token(db, connection)
    try:
        summary = await spotify.library_summary(access_token)
    except spotify.SpotifyError as exc:
        connection.last_error = exc.message
        db.commit()
        raise HTTPException(status_code=exc.status, detail=exc.message) from exc
    account = summary["account"]
    connection.account_id = account["account_id"]
    connection.display_name = account["display_name"]
    connection.product = account["product"]
    connection.last_error = ""
    db.commit()
    return {**summary, "status": status_out(connection)}


async def _run(db: Session, operation: Any) -> Any:
    """Executa uma chamada ao Spotify com token renovado e erro traduzido."""
    connection = get_connection(db)
    access_token = await _fresh_access_token(db, connection)
    try:
        result = await operation(access_token)
    except spotify.SpotifyError as exc:
        connection.last_error = exc.message
        db.commit()
        raise HTTPException(status_code=exc.status, detail=exc.message) from exc
    if connection.last_error:
        connection.last_error = ""
        db.commit()
    return result


@router.get("/search")
async def search(
    db: Db,
    q: str = Query(min_length=1, max_length=200),
    limit: int = Query(default=10, ge=1, le=10),
) -> dict[str, Any]:
    """Busca faixas no catálogo do Spotify (aba Louvor)."""
    return await _run(db, lambda token: spotify.search_tracks(token, q.strip(), limit))


@router.get("/playlists")
async def playlists(
    db: Db,
    limit: int = Query(default=50, ge=1, le=50),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    return await _run(db, lambda token: spotify.list_playlists(token, limit, offset))


@router.get("/playlists/{playlist_id}/items")
async def playlist_items(
    playlist_id: str,
    db: Db,
    limit: int = Query(default=50, ge=1, le=50),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    return await _run(
        db, lambda token: spotify.playlist_tracks(token, playlist_id, limit, offset)
    )


@router.get("/liked-tracks")
async def liked_tracks(
    db: Db,
    limit: int = Query(default=50, ge=1, le=50),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    return await _run(db, lambda token: spotify.liked_tracks(token, limit, offset))


@router.get("/devices")
async def devices(db: Db) -> dict[str, Any]:
    found = await _run(db, spotify.list_devices)
    return {"devices": found, "preferred_device_id": spotify.preferred_device_id(found)}


@router.get("/player")
async def player(db: Db) -> dict[str, Any]:
    """Estado atual + dispositivos, para a barra de transporte do Louvor."""
    state = await _run(db, spotify.player_state)
    try:
        found = await _run(db, spotify.list_devices)
    except HTTPException:
        found = []
    return {
        **state,
        "devices": found,
        "preferred_device_id": spotify.preferred_device_id(found),
    }


@router.post("/player/play")
async def player_play(payload: PlayIn, db: Db) -> dict[str, Any]:
    uri = payload.uri.strip()
    if not uri.startswith("spotify:track:"):
        raise HTTPException(status_code=400, detail="Faixa do Spotify inválida.")
    await _run(
        db,
        lambda token: spotify.play_track(
            token, uri, payload.device_id, payload.position_ms
        ),
    )
    return {"ok": True, "message": "Tocando no Spotify."}


@router.post("/player/resume")
async def player_resume(payload: PlayerCommandIn, db: Db) -> dict[str, Any]:
    await _run(db, lambda token: spotify.resume(token, payload.device_id))
    return {"ok": True, "message": "Reprodução retomada."}


@router.post("/player/pause")
async def player_pause(payload: PlayerCommandIn, db: Db) -> dict[str, Any]:
    await _run(db, lambda token: spotify.pause(token, payload.device_id))
    return {"ok": True, "message": "Reprodução pausada."}


@router.post("/player/next")
async def player_next(payload: PlayerCommandIn, db: Db) -> dict[str, Any]:
    await _run(db, lambda token: spotify.next_track(token, payload.device_id))
    return {"ok": True, "message": "Próxima faixa."}


@router.post("/player/previous")
async def player_previous(payload: PlayerCommandIn, db: Db) -> dict[str, Any]:
    await _run(db, lambda token: spotify.previous_track(token, payload.device_id))
    return {"ok": True, "message": "Faixa anterior."}


@router.post("/player/seek")
async def player_seek(payload: SeekIn, db: Db) -> dict[str, Any]:
    await _run(
        db, lambda token: spotify.seek(token, payload.position_ms, payload.device_id)
    )
    return {"ok": True, "message": "Posição ajustada."}


def _song_out(
    song: Song, already_in_playlist: bool = False, position: int | None = None
) -> SongOut:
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
        already_in_playlist=already_in_playlist,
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


@router.post("/import", response_model=SongOut)
def import_track(payload: ImportTrackIn, db: Db) -> SongOut:
    """Coloca a faixa do Spotify na playlist ativa ("Usar no louvor").

    Louvor novo entra no fim da sequência ativa; se já estiver nela, não
    duplica nem muda de posição (already_in_playlist=True e a posição atual
    vai na resposta). Guarda título/artista/álbum/duração e o id da faixa
    para tocar de novo e buscar a letra (LRCLIB/LRC) pelos fluxos
    existentes. A letra nunca vem da API do Spotify.
    """
    track_id = payload.id.strip()
    if not track_id and payload.uri.startswith("spotify:track:"):
        track_id = payload.uri.removeprefix("spotify:track:").strip()
    if not track_id:
        raise HTTPException(status_code=400, detail="Faixa do Spotify sem id.")
    duration = payload.duration_seconds
    if duration is None and payload.duration_ms:
        duration = payload.duration_ms / 1000
    song = db.scalar(
        select(Song).where(Song.source == "spotify", Song.external_id == track_id)
    )
    if song is None:
        current_max = db.scalar(select(func.max(Song.sort_order)))
        song = Song(
            source="spotify",
            external_id=track_id,
            sort_order=int(current_max or 0) + 1,
        )
        db.add(song)
    song.title = payload.title.strip()[:300]
    song.artist = payload.artists.strip()[:300]
    song.album = payload.album.strip()[:300]
    if duration:
        song.duration_seconds = duration
    # Entra no fim da playlist ATIVA; se já estiver nela, não duplica
    # nem muda de posição. Estar só na biblioteca/outra playlist conta
    # como entrada nova nesta.
    db.flush()
    already_in_playlist, position = playlist_service.add_song_to_active(db, song.id)
    db.commit()
    db.refresh(song)
    return _song_out(
        song, already_in_playlist=already_in_playlist, position=position
    )
