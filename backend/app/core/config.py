from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Configuração por variáveis de ambiente com prefixo PMI_."""

    model_config = SettingsConfigDict(env_prefix="PMI_", env_file=".env", extra="ignore")

    app_name: str = "Plataforma Multimídia para Igreja"
    app_version: str = "0.11.0"
    environment: str = "development"
    database_url: str = "sqlite:///./data/plataforma.db"
    data_dir: str = "./data"
    cors_origins: str = (
        "http://localhost:8080,http://127.0.0.1:8080,"
        "http://localhost:5173,http://127.0.0.1:5173"
    )
    max_upload_bytes: int = 10 * 1024 * 1024

    # Spotify (aba Configurações): Authorization Code com PKCE, sem client
    # secret. O Client ID é cadastrado pelo operador na interface e guardado
    # no banco local; esta variável é só um valor inicial opcional.
    # O Spotify não aceita "localhost" como redirect: só IP loopback
    # explícito com porta, exatamente como abaixo.
    spotify_client_id: str = ""
    spotify_redirect_uri: str = "http://127.0.0.1:8080/api/spotify/callback"

    lrclib_base_url: str = "https://lrclib.net/api"
    # Bíblia Livre em USFX (CC BY 3.0 BR). A fonte JSON anterior
    # (scrollmapper/PorBLivre.json) passou a falhar/timeout no download.
    bible_livre_url: str = (
        "https://raw.githubusercontent.com/seven1m/open-bibles/"
        "master/por-blivre.usfx.xml"
    )
    # Base das demais versões livres em USFX (mesmo repositório).
    open_bibles_base_url: str = (
        "https://raw.githubusercontent.com/seven1m/open-bibles/master"
    )
    # API.Bible (versões licenciadas com a chave da própria igreja).
    # Nenhuma chave é embutida: o operador cadastra a dele na aba Bíblia
    # e ela fica só no banco local em data/.
    apibible_base_url: str = "https://rest.api.bible/v1"

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def data_path(self) -> Path:
        return Path(self.data_dir).expanduser()

    @property
    def media_path(self) -> Path:
        return self.data_path / "media"

    @property
    def database_path(self) -> Path | None:
        if not self.database_url.startswith("sqlite:///"):
            return None
        raw = self.database_url.removeprefix("sqlite:///")
        if not raw or raw == ":memory:":
            return None
        return Path(raw).expanduser()



@lru_cache
def get_settings() -> Settings:
    return Settings()
