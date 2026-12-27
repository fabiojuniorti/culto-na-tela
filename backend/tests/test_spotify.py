"""Integração Spotify com respostas simuladas (nenhuma credencial real)."""

import json
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from fastapi.testclient import TestClient

from app.db.models import SpotifyConnection
from app.db.session import SessionLocal, init_db
from app.integrations.spotify import client as spotify
from app.main import app

CLIENT_ID = "a" * 32
ACCESS = "access-token-simulado"
REFRESH = "refresh-token-simulado"


def _handler(calls: list[httpx.Request]):
    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        url = str(request.url)
        if url.startswith(spotify.TOKEN_URL):
            body = parse_qs(request.content.decode())
            assert body["client_id"] == [CLIENT_ID]
            if body["grant_type"] == ["authorization_code"]:
                assert body["code"] == ["codigo-simulado"]
                assert body["code_verifier"][0]
                assert body["redirect_uri"] == [
                    "http://127.0.0.1:8080/api/spotify/callback"
                ]
            else:
                assert body["grant_type"] == ["refresh_token"]
                assert body["refresh_token"] == [REFRESH]
            return httpx.Response(200, json={
                "access_token": ACCESS,
                "refresh_token": REFRESH,
                "token_type": "Bearer",
                "scope": " ".join(spotify.SPOTIFY_SCOPES),
                "expires_in": 3600,
            })
        assert request.headers["Authorization"] == f"Bearer {ACCESS}"
        if url.endswith("/v1/me"):
            return httpx.Response(200, json={
                "id": "fabio.teste", "display_name": "Fabio Teste", "product": "premium",
            })
        if "/v1/search" in url:
            assert request.url.params["type"] == "track"
            assert int(request.url.params["limit"]) <= 10
            return httpx.Response(200, json={"tracks": {"total": 1, "items": [{
                "id": "faixa1", "uri": "spotify:track:faixa1", "type": "track",
                "name": "Oceanos", "duration_ms": 534000,
                "artists": [{"name": "Ana Nóbrega"}],
                "album": {"name": "Oceanos", "images": [{"url": "https://img/capa.jpg"}]},
            }]}})
        if "/v1/playlists/pl1/items" in url:
            return httpx.Response(200, json={"total": 1, "limit": 50, "offset": 0, "items": [{
                "item": {
                    "id": "faixa2", "uri": "spotify:track:faixa2", "type": "track",
                    "name": "Lugar Secreto", "duration_ms": 300000,
                    "artists": [{"name": "Gabriela Rocha"}],
                    "album": {"name": "Pra Onde Iremos?", "images": []},
                },
            }]})
        if "/v1/me/playlists" in url:
            return httpx.Response(200, json={"total": 2, "items": [
                # Formato atual da API: total em items.total.
                {"id": "pl1", "name": "Louvor domingo", "public": False,
                 "items": {"total": 18}},
                # Formato antigo: total em tracks.total.
                {"id": "pl2", "name": "Ensaio", "public": True,
                 "tracks": {"total": 7}},
            ]})
        if "/v1/me/tracks" in url:
            if int(request.url.params.get("limit", "1")) > 1:
                return httpx.Response(200, json={"total": 123, "items": [{
                    "track": {
                        "id": "faixa3", "uri": "spotify:track:faixa3", "type": "track",
                        "name": "Vem Espírito", "duration_ms": 240000,
                        "artists": [{"name": "Ministério"}],
                        "album": {"name": "Ao Vivo", "images": []},
                    },
                }]})
            return httpx.Response(200, json={"total": 123})
        if "/v1/me/albums" in url:
            return httpx.Response(200, json={"total": 9})
        if "/v1/me/following" in url:
            return httpx.Response(200, json={"artists": {"total": 14}})
        if url.endswith("/v1/me/player/devices"):
            return httpx.Response(200, json={"devices": [{
                "id": "dev1", "name": "Mac", "type": "Computer",
                "is_active": True, "is_restricted": False, "volume_percent": 70,
            }]})
        if "/v1/me/player/play" in url:
            if request.content:
                body = json.loads(request.content)
                assert body["uris"] == ["spotify:track:faixa1"]
            return httpx.Response(204)
        if "/v1/me/player/pause" in url or "/v1/me/player/next" in url \
                or "/v1/me/player/previous" in url or "/v1/me/player/seek" in url:
            return httpx.Response(204)
        if url.endswith("/v1/me/player"):
            return httpx.Response(200, json={
                "is_playing": True, "progress_ms": 42000,
                "item": {
                    "id": "faixa1", "uri": "spotify:track:faixa1", "type": "track",
                    "name": "Canção", "duration_ms": 240000,
                    "artists": [{"name": "Artista"}],
                    "album": {"name": "Álbum", "images": []},
                },
                "device": {"id": "dev1", "name": "Mac", "type": "Computer",
                           "is_active": True},
            })
        return httpx.Response(404, json={"error": {"status": 404}})

    return handler


@pytest.fixture()
def client(monkeypatch: pytest.MonkeyPatch):
    init_db()
    with SessionLocal() as db:
        db.query(SpotifyConnection).delete()
        db.commit()
    calls: list[httpx.Request] = []
    monkeypatch.setattr(spotify, "TRANSPORT", httpx.MockTransport(_handler(calls)))
    with TestClient(app) as test_client:
        test_client.calls = calls  # type: ignore[attr-defined]
        yield test_client
    spotify._pending.clear()


def _connect(client: TestClient) -> str:
    saved = client.put("/api/spotify/config", json={"client_id": CLIENT_ID})
    assert saved.status_code == 200
    started = client.post("/api/spotify/connect")
    assert started.status_code == 200
    return started.json()["authorize_url"]


def test_authorize_url_has_pkce_state_and_scopes(client: TestClient) -> None:
    url = _connect(client)
    parsed = urlparse(url)
    query = parse_qs(parsed.query)
    assert f"{parsed.scheme}://{parsed.netloc}{parsed.path}" == spotify.AUTHORIZE_URL
    assert query["response_type"] == ["code"]
    assert query["client_id"] == [CLIENT_ID]
    assert query["redirect_uri"] == ["http://127.0.0.1:8080/api/spotify/callback"]
    assert query["code_challenge_method"] == ["S256"]
    assert len(query["code_challenge"][0]) >= 43
    assert query["state"][0]
    assert query["scope"][0].split() == list(spotify.SPOTIFY_SCOPES)
    assert "client_secret" not in url


def test_callback_rejects_invalid_state(client: TestClient) -> None:
    _connect(client)
    response = client.get(
        "/api/spotify/callback",
        params={"code": "codigo-simulado", "state": "state-forjado"},
        follow_redirects=False,
    )
    assert response.status_code == 303
    assert "spotify=erro" in response.headers["location"]
    status = client.get("/api/spotify/status").json()
    assert status["connected"] is False
    assert "state inválido" in status["last_error"]


def test_callback_access_denied(client: TestClient) -> None:
    _connect(client)
    response = client.get(
        "/api/spotify/callback", params={"error": "access_denied"},
        follow_redirects=False,
    )
    assert response.status_code == 303
    assert "spotify=negado" in response.headers["location"]


def test_full_flow_status_library_refresh_and_disconnect(client: TestClient) -> None:
    url = _connect(client)
    state = parse_qs(urlparse(url).query)["state"][0]
    response = client.get(
        "/api/spotify/callback",
        params={"code": "codigo-simulado", "state": state},
        follow_redirects=False,
    )
    assert response.status_code == 303
    assert response.headers["location"] == "/?spotify=conectado"

    status = client.get("/api/spotify/status")
    body = status.json()
    assert body["connected"] is True
    assert body["account"] == {
        "id": "fabio.teste", "display_name": "Fabio Teste", "product": "premium",
    }
    assert body["granted_scopes"] == list(spotify.SPOTIFY_SCOPES)
    assert ACCESS not in status.text and REFRESH not in status.text
    # Nem pelas configurações gerais os tokens vazam.
    assert ACCESS not in client.get("/api/settings").text
    assert client.get("/api/settings/spotify_tokens").json()["value"] is None
    assert client.put("/api/settings/spotify_tokens", json={"value": {}}).status_code == 403

    library = client.post("/api/spotify/library")
    assert library.status_code == 200
    summary = library.json()
    assert summary["playlists_total"] == 2
    assert summary["playlists"][0]["name"] == "Louvor domingo"
    assert summary["playlists"][0]["tracks"] == 18  # items.total (formato atual)
    assert summary["playlists"][1]["tracks"] == 7  # tracks.total (formato antigo)
    assert summary["liked_tracks_total"] == 123
    assert summary["saved_albums_total"] == 9
    assert summary["followed_artists_total"] == 14
    assert summary["now_playing"]["device"] == "Mac"
    assert ACCESS not in library.text and REFRESH not in library.text

    # Token vencido: a próxima chamada renova sozinha (refresh).
    with SessionLocal() as db:
        connection = db.get(SpotifyConnection, 1)
        connection.expires_at = datetime.now(UTC) - timedelta(minutes=5)
        db.commit()
    assert client.post("/api/spotify/library").status_code == 200
    grants = [
        parse_qs(call.content.decode())["grant_type"][0]
        for call in client.calls  # type: ignore[attr-defined]
        if str(call.url).startswith(spotify.TOKEN_URL)
    ]
    assert grants == ["authorization_code", "refresh_token"]

    disconnected = client.post("/api/spotify/disconnect").json()
    assert disconnected["connected"] is False
    assert disconnected["account"] is None
    assert disconnected["client_id"] == CLIENT_ID  # mantém para reconectar
    assert client.post("/api/spotify/library").status_code == 400
    with SessionLocal() as db:
        connection = db.get(SpotifyConnection, 1)
        assert connection.access_token == "" and connection.refresh_token == ""


def test_config_validation_and_connect_without_client_id(client: TestClient) -> None:
    assert client.post("/api/spotify/connect").status_code == 400
    invalid = client.put("/api/spotify/config", json={"client_id": "curto!"})
    assert invalid.status_code == 400
    assert "Client ID inválido" in invalid.json()["detail"]
    status = client.get("/api/spotify/status").json()
    assert status["connected"] is False
    assert status["redirect_uri"] == "http://127.0.0.1:8080/api/spotify/callback"
    json.dumps(status)  # serializável, sem tokens


def _connected(client: TestClient) -> None:
    url = _connect(client)
    state = parse_qs(urlparse(url).query)["state"][0]
    response = client.get(
        "/api/spotify/callback",
        params={"code": "codigo-simulado", "state": state},
        follow_redirects=False,
    )
    assert response.status_code == 303


def test_search_playlists_liked_and_player(client: TestClient) -> None:
    _connected(client)

    found = client.get("/api/spotify/search", params={"q": "oceanos"})
    assert found.status_code == 200
    track = found.json()["items"][0]
    assert track["title"] == "Oceanos"
    assert track["artists"] == "Ana Nóbrega"
    assert track["duration_seconds"] == 534
    assert track["image_url"] == "https://img/capa.jpg"
    assert ACCESS not in found.text

    playlists = client.get("/api/spotify/playlists").json()
    assert [p["tracks"] for p in playlists["items"]] == [18, 7]

    items = client.get("/api/spotify/playlists/pl1/items").json()
    assert items["items"][0]["title"] == "Lugar Secreto"

    liked = client.get("/api/spotify/liked-tracks").json()
    assert liked["total"] == 123
    assert liked["items"][0]["title"] == "Vem Espírito"

    player = client.get("/api/spotify/player").json()
    assert player["is_playing"] is True
    assert player["progress_ms"] == 42000
    assert player["track"]["title"] == "Canção"
    assert player["devices"][0]["name"] == "Mac"

    assert client.post(
        "/api/spotify/player/play",
        json={"uri": "spotify:track:faixa1", "device_id": "dev1"},
    ).status_code == 200
    assert client.post("/api/spotify/player/pause", json={}).status_code == 200
    assert client.post("/api/spotify/player/resume", json={}).status_code == 200
    assert client.post("/api/spotify/player/next", json={}).status_code == 200
    assert client.post("/api/spotify/player/previous", json={}).status_code == 200
    assert client.post(
        "/api/spotify/player/seek", json={"position_ms": 60000}
    ).status_code == 200
    methods = [
        (call.method, str(call.url).split("?")[0])
        for call in client.calls  # type: ignore[attr-defined]
        if "/me/player/" in str(call.url)
    ]
    assert ("PUT", "https://api.spotify.com/v1/me/player/play") in methods
    assert ("PUT", "https://api.spotify.com/v1/me/player/pause") in methods
    assert ("POST", "https://api.spotify.com/v1/me/player/next") in methods


def test_play_without_active_device_has_actionable_error(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _connected(client)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, json={"error": {
            "status": 404, "message": "Player command failed: No active device found",
            "reason": "NO_ACTIVE_DEVICE",
        }})

    monkeypatch.setattr(spotify, "TRANSPORT", httpx.MockTransport(handler))
    response = client.post(
        "/api/spotify/player/play", json={"uri": "spotify:track:faixa1"}
    )
    assert response.status_code == 404
    assert "toque qualquer música por 1 segundo" in response.json()["detail"]


def test_import_track_creates_and_updates_local_song(client: TestClient) -> None:
    payload = {
        "id": "faixa1", "uri": "spotify:track:faixa1", "title": "Oceanos",
        "artists": "Ana Nóbrega", "album": "Oceanos", "duration_ms": 534000,
    }
    created = client.post("/api/spotify/import", json=payload)
    assert created.status_code == 200
    song = created.json()
    assert song["source"] == "spotify"
    assert song["external_id"] == "faixa1"
    assert song["duration_seconds"] == 534

    again = client.post(
        "/api/spotify/import", json={**payload, "title": "Oceanos (ao vivo)"}
    ).json()
    assert again["id"] == song["id"]  # atualiza, não duplica
    assert again["title"] == "Oceanos (ao vivo)"
    songs = [
        s for s in client.get("/api/songs").json() if s["external_id"] == "faixa1"
    ]
    assert len(songs) == 1


def _devices_handler(devices: list[dict]):
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.endswith("/v1/me/player/devices"):
            return httpx.Response(200, json={"devices": devices})
        if url.endswith("/v1/me/player"):
            return httpx.Response(200, json={})
        return httpx.Response(404, json={"error": {"status": 404}})

    return handler


def test_devices_only_speakers_have_no_computer_or_phone(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Caso do Fabio: só Alexas online; o Mac não está na lista."""
    _connected(client)
    monkeypatch.setattr(spotify, "TRANSPORT", httpx.MockTransport(_devices_handler([
        {"id": "echo-sala", "name": "Echo da sala", "type": "Speaker",
         "is_active": True, "is_restricted": False, "volume_percent": 40},
        {"id": "echo-quarto", "name": "Echo do quarto", "type": "Speaker",
         "is_active": False, "is_restricted": False, "volume_percent": 30},
    ])))

    body = client.get("/api/spotify/devices").json()
    assert [d["type_label"] for d in body["devices"]] == [
        "Caixa de som", "Caixa de som",
    ]
    assert not any(d["is_computer_or_phone"] for d in body["devices"])
    # Sem computador, o padrão é o dispositivo ativo (a Alexa da sala).
    assert body["preferred_device_id"] == "echo-sala"

    player = client.get("/api/spotify/player").json()
    assert player["preferred_device_id"] == "echo-sala"
    assert len(player["devices"]) == 2


def test_devices_prefer_computer_over_speaker(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Com o Mac na lista, ele vem primeiro e é o padrão, mesmo com a
    Alexa ativa e listada antes pela API."""
    _connected(client)
    monkeypatch.setattr(spotify, "TRANSPORT", httpx.MockTransport(_devices_handler([
        {"id": "echo-sala", "name": "Echo da sala", "type": "Speaker",
         "is_active": True, "is_restricted": False, "volume_percent": 40},
        {"id": "mac", "name": "MacBook do Fabio", "type": "Computer",
         "is_active": False, "is_restricted": False, "volume_percent": 70},
        {"id": "iphone", "name": "iPhone", "type": "Smartphone",
         "is_active": False, "is_restricted": False, "volume_percent": 50},
        {"id": "tv", "name": "TV da sala", "type": "TV",
         "is_active": False, "is_restricted": False, "volume_percent": 20},
    ])))

    body = client.get("/api/spotify/devices").json()
    assert [d["id"] for d in body["devices"]] == [
        "mac", "iphone", "echo-sala", "tv",
    ]
    assert [d["type_label"] for d in body["devices"]] == [
        "Computador", "Celular", "Caixa de som", "TV",
    ]
    assert [d["is_computer_or_phone"] for d in body["devices"]] == [
        True, True, False, False,
    ]
    assert body["preferred_device_id"] == "mac"


def test_preferred_device_id_edge_cases() -> None:
    assert spotify.preferred_device_id([]) is None
    # Computador ativo vence computador parado.
    devices = spotify.sort_devices([
        spotify.device_out({"id": "pc1", "name": "PC", "type": "Computer"}),
        spotify.device_out({
            "id": "pc2", "name": "Mac", "type": "Computer", "is_active": True,
        }),
    ])
    assert spotify.preferred_device_id(devices) == "pc2"
    # Tipo desconhecido mantém o nome original como rótulo.
    odd = spotify.device_out({"id": "x", "name": "Gadget", "type": "Relogio"})
    assert odd["type_label"] == "Relogio"
    assert odd["is_computer_or_phone"] is False


def test_player_token_requires_connection_and_streaming_scope(
    client: TestClient,
) -> None:
    # Sem conexão: erro acionável, nenhum token.
    response = client.get("/api/spotify/player-token")
    assert response.status_code == 400
    assert "não conectado" in response.json()["detail"]
    assert ACCESS not in response.text

    # Conexão antiga (anterior à v0.6.0), sem o escopo streaming:
    # status sinaliza e o endpoint pede a reconexão única.
    _connected(client)
    with SessionLocal() as db:
        connection = db.get(SpotifyConnection, 1)
        connection.scope = "user-library-read user-read-playback-state"
        db.commit()
    status = client.get("/api/spotify/status").json()
    assert status["connected"] is True
    assert status["streaming_ready"] is False
    response = client.get("/api/spotify/player-token")
    assert response.status_code == 403
    assert "reconecte o Spotify uma vez" in response.json()["detail"]
    assert ACCESS not in response.text and REFRESH not in response.text


def test_player_token_returns_access_token_no_store_and_refreshes(
    client: TestClient,
) -> None:
    _connected(client)
    status = client.get("/api/spotify/status").json()
    assert status["streaming_ready"] is True
    assert "streaming" in status["granted_scopes"]
    assert "user-read-email" in status["granted_scopes"]
    assert "user-read-private" in status["granted_scopes"]

    response = client.get("/api/spotify/player-token")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    body = response.json()
    assert body["access_token"] == ACCESS
    assert body["expires_at"]
    # Refresh token nunca vai ao navegador.
    assert REFRESH not in response.text

    # Token vencido: o endpoint renova sozinho antes de entregar.
    with SessionLocal() as db:
        connection = db.get(SpotifyConnection, 1)
        connection.expires_at = datetime.now(UTC) - timedelta(minutes=5)
        db.commit()
    response = client.get("/api/spotify/player-token")
    assert response.status_code == 200
    assert response.json()["access_token"] == ACCESS
    grants = [
        parse_qs(call.content.decode())["grant_type"][0]
        for call in client.calls  # type: ignore[attr-defined]
        if str(call.url).startswith(spotify.TOKEN_URL)
    ]
    assert grants == ["authorization_code", "refresh_token"]


def test_player_token_requires_premium_when_plan_is_known(
    client: TestClient,
) -> None:
    _connected(client)
    with SessionLocal() as db:
        connection = db.get(SpotifyConnection, 1)
        connection.product = "free"
        db.commit()
    response = client.get("/api/spotify/player-token")
    assert response.status_code == 403
    assert "Premium" in response.json()["detail"]
    assert ACCESS not in response.text
