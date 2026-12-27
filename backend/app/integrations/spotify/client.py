"""Integração com a API do Spotify (Authorization Code com PKCE).

Escopo: biblioteca/playlists da conta e estado de reprodução, dentro dos
termos vigentes do Spotify. Fora de escopo, sempre: baixar, capturar, gravar
ou analisar áudio do Spotify e combinar conteúdo do Spotify com letras de
terceiros — a API não entrega letras; a projeção sincronizada usa letras que
a igreja tem direito de usar (biblioteca local/LRC). Veja
``docs/spotify-e-licencas.md``.

Sem client secret: o operador cadastra o Client ID do app dele na aba
Configurações e o fluxo usa PKCE. Tokens ficam só no servidor local, com
uma exceção exigida pelo SDK oficial de reprodução no navegador: o access
token (curta duração, ~1h) é entregue ao navegador do operador pelo
endpoint local ``/api/spotify/player-token`` para o ``getOAuthToken`` do
Web Playback SDK. O refresh token nunca sai do servidor local.
"""

from __future__ import annotations

import base64
import hashlib
import secrets
import time
from typing import Any
from urllib.parse import urlencode

import httpx

AUTHORIZE_URL = "https://accounts.spotify.com/authorize"
TOKEN_URL = "https://accounts.spotify.com/api/token"
API_BASE_URL = "https://api.spotify.com/v1"

# Escopos mínimos para biblioteca, playlists e reprodução. Os três últimos
# são os exigidos pelo Web Playback SDK (player no navegador, dispositivo
# "CultoNaTela"): streaming + leitura de e-mail/perfil da conta.
SPOTIFY_SCOPES = (
    "user-library-read",
    "playlist-read-private",
    "playlist-read-collaborative",
    "user-follow-read",
    "user-read-currently-playing",
    "user-read-playback-state",
    "user-modify-playback-state",
    "user-read-recently-played",
    "user-top-read",
    "streaming",
    "user-read-email",
    "user-read-private",
)

# Escopo que libera o player no navegador; conexões antigas (anteriores à
# v0.6.0) não o têm e precisam reconectar uma vez.
STREAMING_SCOPE = "streaming"

# Transporte injetável para testes (MockTransport); None = rede real.
TRANSPORT: httpx.AsyncBaseTransport | None = None

PENDING_TTL_SECONDS = 600
# state -> (code_verifier, expiração epoch). Só em memória: reiniciar o
# backend durante o login pede para clicar em Conectar de novo.
_pending: dict[str, tuple[str, float]] = {}


class SpotifyError(Exception):
    """Erro da integração já traduzido para o operador."""

    def __init__(self, message: str, status: int = 502) -> None:
        super().__init__(message)
        self.message = message
        self.status = status


def _client() -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=20, transport=TRANSPORT)


def _pkce_pair() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)[:128]
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return verifier, challenge


def start_authorization(client_id: str, redirect_uri: str) -> str:
    """Registra state/verifier com expiração e devolve a URL de autorização."""
    now = time.time()
    for state in [s for s, (_, exp) in _pending.items() if exp < now]:
        del _pending[state]
    verifier, challenge = _pkce_pair()
    state = secrets.token_urlsafe(32)
    _pending[state] = (verifier, now + PENDING_TTL_SECONDS)
    query = urlencode({
        "response_type": "code",
        "client_id": client_id,
        "scope": " ".join(SPOTIFY_SCOPES),
        "redirect_uri": redirect_uri,
        "state": state,
        "code_challenge_method": "S256",
        "code_challenge": challenge,
    })
    return f"{AUTHORIZE_URL}?{query}"


def consume_pending(state: str | None) -> str | None:
    """Valida o state (uso único) e devolve o code_verifier, se válido."""
    if not state:
        return None
    entry = _pending.pop(state, None)
    if entry is None:
        return None
    verifier, expires = entry
    if expires < time.time():
        return None
    return verifier


def _error_message(status: int, payload: dict[str, Any]) -> str:
    raw_error = payload.get("error")
    nested = raw_error if isinstance(raw_error, dict) else {}
    error = str(nested.get("reason") or raw_error or "")
    description = str(
        payload.get("error_description") or nested.get("message") or ""
    )
    lowered = f"{error} {description}".lower()
    if "no_active_device" in lowered or "no active device" in lowered:
        return (
            "Nenhum dispositivo do Spotify está ativo. Abra o Spotify no Mac "
            "ou no celular, toque qualquer música por 1 segundo e tente de novo."
        )
    if "premium" in lowered:
        return (
            "Comandos de player do Spotify exigem conta Premium. "
            "Confira o plano da conta conectada e tente de novo."
        )
    if status == 404 and any(
        marker in lowered for marker in ("track", "faixa", "not found", "unavailable")
    ):
        return "Esta faixa não está disponível para tocar agora no Spotify."
    if "redirect" in lowered:
        return (
            "A redirect URI cadastrada no app do Spotify não confere. "
            "Cadastre exatamente a URI mostrada na aba Configurações e tente de novo."
        )
    if error == "invalid_client" or (status in (400, 401) and "client" in lowered):
        return "Client ID inválido. Confira o Client ID do app no Spotify e salve de novo."
    if error == "invalid_grant":
        return (
            "A autorização expirou ou foi revogada. Clique em Conectar Spotify "
            "para autorizar de novo."
        )
    if error == "access_denied":
        return "O acesso foi negado na tela do Spotify. Tente de novo e aprove o acesso."
    if status == 401:
        return "A sessão do Spotify expirou. Clique em Conectar Spotify para reconectar."
    if status == 403:
        return (
            "O Spotify recusou a operação (403). Comandos de player exigem conta "
            "Premium e um dispositivo ativo: abra o Spotify no Mac ou no celular, "
            "toque qualquer música por 1 segundo e tente de novo."
        )
    if status == 404:
        return (
            "O Spotify não encontrou o item ou o dispositivo pedido. Abra o "
            "Spotify no Mac ou no celular, toque qualquer música por 1 segundo "
            "e tente de novo."
        )
    if status == 429:
        return "O Spotify limitou as consultas por alguns instantes. Aguarde e tente de novo."
    return "Não foi possível falar com o Spotify agora. Confira a internet e tente de novo."


async def _token_request(data: dict[str, str]) -> dict[str, Any]:
    try:
        async with _client() as client:
            response = await client.post(TOKEN_URL, data=data)
    except httpx.HTTPError as exc:
        raise SpotifyError(
            "Não foi possível falar com o Spotify agora. Confira a internet e tente de novo."
        ) from exc
    try:
        payload = response.json()
    except ValueError:
        payload = {}
    if response.status_code != 200 or not payload.get("access_token"):
        raise SpotifyError(_error_message(response.status_code, payload), status=400)
    return payload


async def exchange_code(
    client_id: str, code: str, verifier: str, redirect_uri: str
) -> dict[str, Any]:
    return await _token_request({
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": redirect_uri,
        "client_id": client_id,
        "code_verifier": verifier,
    })


async def refresh_access_token(client_id: str, refresh_token: str) -> dict[str, Any]:
    return await _token_request({
        "grant_type": "refresh_token",
        "refresh_token": refresh_token,
        "client_id": client_id,
    })


async def api_request(
    access_token: str,
    method: str,
    path: str,
    params: dict[str, Any] | None = None,
    json_body: dict[str, Any] | None = None,
) -> Any:
    try:
        async with _client() as client:
            response = await client.request(
                method,
                f"{API_BASE_URL}{path}",
                params=params,
                json=json_body,
                headers={"Authorization": f"Bearer {access_token}"},
            )
    except httpx.HTTPError as exc:
        raise SpotifyError(
            "Não foi possível falar com o Spotify agora. Confira a internet e tente de novo."
        ) from exc
    if response.status_code == 204:
        return None
    try:
        payload = response.json()
    except ValueError:
        payload = {}
    if not 200 <= response.status_code < 300:
        status = response.status_code
        raise SpotifyError(
            _error_message(status, payload if isinstance(payload, dict) else {}),
            status=status if status in (401, 403, 404, 429) else 502,
        )
    return payload


async def api_get(access_token: str, path: str, params: dict[str, Any] | None = None) -> Any:
    return await api_request(access_token, "GET", path, params=params)


def _image_url(images: Any) -> str:
    if not isinstance(images, list):
        return ""
    for image in images:
        if isinstance(image, dict) and image.get("url"):
            return str(image["url"])
    return ""


def track_out(item: Any) -> dict[str, Any] | None:
    """Normaliza uma faixa da API (busca, playlist ou curtidas)."""
    if not isinstance(item, dict):
        return None
    # Itens de playlist/curtidas embrulham a faixa em "track" ou "item".
    track = item.get("track") or item.get("item") or item
    if not isinstance(track, dict) or not track.get("id"):
        return None
    if track.get("type") not in (None, "track"):
        return None
    album = track.get("album") or {}
    duration_ms = int(track.get("duration_ms") or 0)
    return {
        "id": str(track["id"]),
        "uri": str(track.get("uri") or f"spotify:track:{track['id']}"),
        "title": str(track.get("name") or "Sem título"),
        "artists": ", ".join(
            str(artist.get("name") or "")
            for artist in track.get("artists") or []
            if isinstance(artist, dict) and artist.get("name")
        ),
        "album": str(album.get("name") or "") if isinstance(album, dict) else "",
        "duration_ms": duration_ms,
        "duration_seconds": round(duration_ms / 1000, 3) if duration_ms else None,
        "image_url": _image_url(album.get("images")) if isinstance(album, dict) else "",
        "is_playable": track.get("is_playable", True) is not False,
    }


def playlist_out(item: Any) -> dict[str, Any] | None:
    if not isinstance(item, dict) or not item.get("id"):
        return None
    # A API atual pode trazer o total em items.total; o formato antigo, em
    # tracks.total. Aceitar os dois (na conta real veio items e zerou a tela).
    total = 0
    for key in ("items", "tracks"):
        section = item.get(key)
        if isinstance(section, dict) and section.get("total") is not None:
            total = int(section["total"] or 0)
            break
    return {
        "id": str(item["id"]),
        "uri": str(item.get("uri") or f"spotify:playlist:{item['id']}"),
        "name": str(item.get("name") or "Sem nome"),
        "tracks": total,
        "public": bool(item.get("public")),
        "image_url": _image_url(item.get("images")),
    }


def _page(payload: Any, mapper: Any) -> dict[str, Any]:
    page = payload if isinstance(payload, dict) else {}
    items = [mapped for raw in page.get("items") or [] if (mapped := mapper(raw))]
    return {
        "items": items,
        "total": int(page.get("total") or len(items)),
        "limit": int(page.get("limit") or len(items)),
        "offset": int(page.get("offset") or 0),
        "has_next": bool(page.get("next")),
    }


async def search_tracks(access_token: str, query: str, limit: int = 10) -> dict[str, Any]:
    payload = await api_get(
        access_token,
        "/search",
        {"q": query, "type": "track", "limit": max(1, min(limit, 10))},
    )
    return _page((payload or {}).get("tracks"), track_out)


async def list_playlists(
    access_token: str, limit: int = 50, offset: int = 0
) -> dict[str, Any]:
    payload = await api_get(
        access_token, "/me/playlists", {"limit": limit, "offset": offset}
    )
    return _page(payload, playlist_out)


async def playlist_tracks(
    access_token: str, playlist_id: str, limit: int = 50, offset: int = 0
) -> dict[str, Any]:
    payload = await api_get(
        access_token,
        f"/playlists/{playlist_id}/items",
        {"limit": limit, "offset": offset},
    )
    return _page(payload, track_out)


async def liked_tracks(
    access_token: str, limit: int = 50, offset: int = 0
) -> dict[str, Any]:
    payload = await api_get(
        access_token, "/me/tracks", {"limit": limit, "offset": offset}
    )
    return _page(payload, track_out)


# Tipos de dispositivo Connect traduzidos para o operador. A API só lista
# dispositivos disponíveis/ativos recentemente: caixas de som (Alexa) ficam
# sempre online, mas o app no computador só aparece aberto e ativo.
DEVICE_TYPE_LABELS = {
    "Computer": "Computador",
    "Smartphone": "Celular",
    "Tablet": "Tablet",
    "Speaker": "Caixa de som",
    "TV": "TV",
    "AVR": "Receiver",
    "STB": "Aparelho de TV",
    "AudioDongle": "Adaptador de áudio",
    "GameConsole": "Console de videogame",
    "CastVideo": "Chromecast (vídeo)",
    "CastAudio": "Chromecast (áudio)",
    "Automobile": "Carro",
    "Unknown": "Dispositivo",
}

# Ordem de preferência no seletor: computador e celular primeiro (é onde o
# operador está), caixas de som e TVs depois.
_DEVICE_TYPE_RANK = {
    "Computer": 0,
    "Smartphone": 1,
    "Tablet": 2,
    "Speaker": 3,
    "TV": 4,
}


def device_out(item: Any) -> dict[str, Any] | None:
    if not isinstance(item, dict) or not item.get("id"):
        return None
    device_type = str(item.get("type") or "")
    return {
        "id": str(item["id"]),
        "name": str(item.get("name") or "Dispositivo"),
        "type": device_type,
        "type_label": DEVICE_TYPE_LABELS.get(device_type, device_type or "Dispositivo"),
        "is_computer_or_phone": device_type in {"Computer", "Smartphone"},
        "is_active": bool(item.get("is_active")),
        "is_restricted": bool(item.get("is_restricted")),
        "volume_percent": item.get("volume_percent"),
    }


def sort_devices(devices: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Computador/celular na frente; dentro do mesmo tipo, o ativo primeiro."""
    return sorted(
        devices,
        key=lambda device: (
            _DEVICE_TYPE_RANK.get(device["type"], 9),
            not device["is_active"],
        ),
    )


def preferred_device_id(devices: list[dict[str, Any]]) -> str | None:
    """Padrão do seletor: computador, senão o ativo, senão o primeiro.

    Evita cair numa caixa de som (sempre online) quando o computador do
    operador também está disponível. A escolha manual do operador, no
    frontend, sempre vence esta preferência.
    """
    if not devices:
        return None
    computers = [d for d in devices if d["type"] == "Computer"]
    if computers:
        active = next((d for d in computers if d["is_active"]), None)
        return (active or computers[0])["id"]
    active = next((d for d in devices if d["is_active"]), None)
    return (active or devices[0])["id"]


async def list_devices(access_token: str) -> list[dict[str, Any]]:
    payload = await api_get(access_token, "/me/player/devices") or {}
    return sort_devices([
        device
        for raw in payload.get("devices") or []
        if (device := device_out(raw))
    ])


def player_out(payload: Any) -> dict[str, Any]:
    if not isinstance(payload, dict) or not payload:
        return {
            "is_playing": False,
            "progress_ms": 0,
            "track": None,
            "device": None,
        }
    return {
        "is_playing": bool(payload.get("is_playing")),
        "progress_ms": int(payload.get("progress_ms") or 0),
        "track": track_out(payload.get("item")),
        "device": device_out(payload.get("device")),
    }


async def player_state(access_token: str) -> dict[str, Any]:
    return player_out(await api_get(access_token, "/me/player"))


def _device_params(device_id: str | None) -> dict[str, Any] | None:
    return {"device_id": device_id} if device_id else None


async def play_track(
    access_token: str,
    uri: str,
    device_id: str | None = None,
    position_ms: int | None = None,
) -> None:
    body: dict[str, Any] = {"uris": [uri]}
    if position_ms:
        body["position_ms"] = int(position_ms)
    await api_request(
        access_token,
        "PUT",
        "/me/player/play",
        params=_device_params(device_id),
        json_body=body,
    )


async def resume(access_token: str, device_id: str | None = None) -> None:
    await api_request(
        access_token, "PUT", "/me/player/play", params=_device_params(device_id)
    )


async def pause(access_token: str, device_id: str | None = None) -> None:
    await api_request(
        access_token, "PUT", "/me/player/pause", params=_device_params(device_id)
    )


async def next_track(access_token: str, device_id: str | None = None) -> None:
    await api_request(
        access_token, "POST", "/me/player/next", params=_device_params(device_id)
    )


async def previous_track(access_token: str, device_id: str | None = None) -> None:
    await api_request(
        access_token, "POST", "/me/player/previous", params=_device_params(device_id)
    )


async def seek(
    access_token: str, position_ms: int, device_id: str | None = None
) -> None:
    params: dict[str, Any] = {"position_ms": max(0, position_ms)}
    if device_id:
        params["device_id"] = device_id
    await api_request(access_token, "PUT", "/me/player/seek", params=params)


async def fetch_account(access_token: str) -> dict[str, str]:
    me = await api_get(access_token, "/me") or {}
    return {
        "account_id": str(me.get("id") or ""),
        "display_name": str(me.get("display_name") or me.get("id") or ""),
        "product": str(me.get("product") or ""),
    }


async def library_summary(access_token: str) -> dict[str, Any]:
    """Resumo real da conta: playlists, totais da biblioteca e reprodução."""
    account = await fetch_account(access_token)
    warnings: list[str] = []

    async def safe(path: str, params: dict[str, Any] | None = None) -> Any:
        try:
            return await api_get(access_token, path, params)
        except SpotifyError as error:
            warnings.append(error.message)
            return None

    playlists_page = await safe("/me/playlists", {"limit": 50}) or {}
    playlists = [
        playlist
        for item in playlists_page.get("items") or []
        if (playlist := playlist_out(item))
    ]
    liked = await safe("/me/tracks", {"limit": 1}) or {}
    albums = await safe("/me/albums", {"limit": 1}) or {}
    following = await safe("/me/following", {"type": "artist", "limit": 1}) or {}
    player = await safe("/me/player")

    now_playing = None
    if isinstance(player, dict) and player:
        item = player.get("item") or {}
        device = player.get("device") or {}
        now_playing = {
            "is_playing": bool(player.get("is_playing")),
            "track": str(item.get("name") or ""),
            "artists": ", ".join(
                str(artist.get("name") or "")
                for artist in item.get("artists") or []
                if isinstance(artist, dict)
            ),
            "device": str(device.get("name") or ""),
            "device_type": str(device.get("type") or ""),
        }

    return {
        "account": account,
        "playlists": playlists,
        "playlists_total": int(playlists_page.get("total") or len(playlists)),
        "liked_tracks_total": int(liked.get("total") or 0),
        "saved_albums_total": int(albums.get("total") or 0),
        "followed_artists_total": int((following.get("artists") or {}).get("total") or 0),
        "now_playing": now_playing,
        "warnings": warnings,
    }
