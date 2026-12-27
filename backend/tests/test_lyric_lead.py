"""Adiantamento global da letra: padrão 0,5s, persistência e faixa."""

from fastapi.testclient import TestClient

from app.main import app


def _lead(client: TestClient) -> float:
    return client.get("/api/settings").json()["app_settings"]["lyricLeadSeconds"]


def test_lyric_lead_default_persistence_and_clamp() -> None:
    with TestClient(app) as client:
        # Banco existente sem a chave (ou instalação nova): padrão 0,5s,
        # preservando as demais configurações já salvas.
        client.put(
            "/api/settings/app_settings",
            json={"value": {"churchName": "Igreja Teste"}},
        )
        settings = client.get("/api/settings").json()["app_settings"]
        assert settings["lyricLeadSeconds"] == 0.5
        assert settings["churchName"] == "Igreja Teste"

        # Valor salvo persiste (inclusive o 0: não volta ao padrão).
        client.put(
            "/api/settings/app_settings",
            json={"value": {"lyricLeadSeconds": 0}},
        )
        assert _lead(client) == 0
        assert (
            client.get("/api/settings/app_settings").json()["value"][
                "lyricLeadSeconds"
            ]
            == 0
        )

        client.put(
            "/api/settings/app_settings",
            json={"value": {"lyricLeadSeconds": 1.2}},
        )
        assert _lead(client) == 1.2

        # Faixa -2,0..+2,0 em passos de 0,1; inválido volta ao padrão.
        client.put(
            "/api/settings/app_settings",
            json={"value": {"lyricLeadSeconds": 5}},
        )
        assert _lead(client) == 2.0
        client.put(
            "/api/settings/app_settings",
            json={"value": {"lyricLeadSeconds": -5}},
        )
        assert _lead(client) == -2.0
        client.put(
            "/api/settings/app_settings",
            json={"value": {"lyricLeadSeconds": 0.46}},
        )
        assert _lead(client) == 0.5
        client.put(
            "/api/settings/app_settings",
            json={"value": {"lyricLeadSeconds": "meio"}},
        )
        assert _lead(client) == 0.5
