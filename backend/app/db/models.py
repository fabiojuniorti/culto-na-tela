from datetime import UTC, datetime

from sqlalchemy import Boolean, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utcnow() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    pass


class Song(Base):
    __tablename__ = "songs"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(300), index=True)
    artist: Mapped[str] = mapped_column(String(300), default="", index=True)
    album: Mapped[str] = mapped_column(String(300), default="")
    duration_seconds: Mapped[float | None] = mapped_column(Float, nullable=True)
    source: Mapped[str] = mapped_column(String(80), default="local")
    external_id: Mapped[str | None] = mapped_column(String(300), nullable=True, index=True)
    # Posição na playlist da plataforma (1..N, sem buracos). A biblioteca
    # de louvores é a playlist: "Usar no louvor" entra no fim e o
    # operador reordena arrastando; Anterior/Próxima seguem esta ordem.
    sort_order: Mapped[int] = mapped_column(Integer, default=0, index=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    lyrics: Mapped[list["Lyric"]] = relationship(
        back_populates="song", cascade="all, delete-orphan"
    )
    playlist_items: Mapped[list["PlaylistItem"]] = relationship(
        back_populates="song", cascade="all, delete-orphan"
    )


class Playlist(Base):
    """Playlist salva de louvores (v0.10.0).

    A biblioteca (``songs`` + letras) é separada das playlists: o mesmo
    louvor pode estar em várias playlists, em posições diferentes, sem
    duplicar a letra. Os nomes são escolhidos pelo operador — nenhuma
    pré-lista é criada; a sequência antiga migra para "Playlist atual".
    A playlist ativa fica em ``settings`` (chave ``active_playlist_id``).
    """

    __tablename__ = "playlists"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(160))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)

    items: Mapped[list["PlaylistItem"]] = relationship(
        back_populates="playlist",
        cascade="all, delete-orphan",
        order_by="PlaylistItem.position",
    )


class PlaylistItem(Base):
    __tablename__ = "playlist_items"
    __table_args__ = (UniqueConstraint("playlist_id", "song_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    playlist_id: Mapped[int] = mapped_column(
        ForeignKey("playlists.id", ondelete="CASCADE"), index=True
    )
    song_id: Mapped[int] = mapped_column(
        ForeignKey("songs.id", ondelete="CASCADE"), index=True
    )
    position: Mapped[int] = mapped_column(Integer, index=True)

    playlist: Mapped[Playlist] = relationship(back_populates="items")
    song: Mapped[Song] = relationship(back_populates="playlist_items")


class Lyric(Base):
    __tablename__ = "lyrics"

    id: Mapped[int] = mapped_column(primary_key=True)
    song_id: Mapped[int] = mapped_column(ForeignKey("songs.id", ondelete="CASCADE"), index=True)
    source: Mapped[str] = mapped_column(String(80), default="manual")
    language: Mapped[str] = mapped_column(String(20), default="pt-BR")
    plain_text: Mapped[str] = mapped_column(Text, default="")
    raw_lrc: Mapped[str] = mapped_column(Text, default="")
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    # True quando os tempos das linhas vieram de LRC/ajuste do operador;
    # False para letra em texto puro (tempos estimados). Alimenta o
    # status "Letra sincronizada / sem sincronia / sem letra" da playlist.
    synced: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    song: Mapped[Song] = relationship(back_populates="lyrics")
    lines: Mapped[list["LyricLine"]] = relationship(
        back_populates="lyric", cascade="all, delete-orphan", order_by="LyricLine.position"
    )
    sync_profiles: Mapped[list["SyncProfile"]] = relationship(
        back_populates="lyric", cascade="all, delete-orphan"
    )


class LyricLine(Base):
    __tablename__ = "lyric_lines"

    id: Mapped[int] = mapped_column(primary_key=True)
    lyric_id: Mapped[int] = mapped_column(ForeignKey("lyrics.id", ondelete="CASCADE"), index=True)
    position: Mapped[int] = mapped_column(Integer)
    start_seconds: Mapped[float] = mapped_column(Float)
    text: Mapped[str] = mapped_column(Text)

    lyric: Mapped[Lyric] = relationship(back_populates="lines")


class SyncProfile(Base):
    __tablename__ = "sync_profiles"

    id: Mapped[int] = mapped_column(primary_key=True)
    lyric_id: Mapped[int] = mapped_column(ForeignKey("lyrics.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(160), default="Padrão")
    scale: Mapped[float] = mapped_column(Float, default=1.0)
    offset_seconds: Mapped[float] = mapped_column(Float, default=0.0)
    anchors_json: Mapped[str] = mapped_column(Text, default="[]")
    reviewed: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    lyric: Mapped[Lyric] = relationship(back_populates="sync_profiles")


class QueueItem(Base):
    __tablename__ = "queue_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    position: Mapped[int] = mapped_column(Integer, index=True)
    kind: Mapped[str] = mapped_column(String(40), default="song")  # song | bible | slide
    title: Mapped[str] = mapped_column(String(300))
    song_id: Mapped[int | None] = mapped_column(
        ForeignKey("songs.id", ondelete="SET NULL"), nullable=True
    )
    payload_json: Mapped[str] = mapped_column(Text, default="{}")
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class Setting(Base):
    __tablename__ = "settings"

    key: Mapped[str] = mapped_column(String(160), primary_key=True)
    value_json: Mapped[str] = mapped_column(Text, default="null")
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)


class BibleVersion(Base):
    __tablename__ = "bible_versions"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(200))
    language: Mapped[str] = mapped_column(String(20), default="pt-BR")
    license_name: Mapped[str] = mapped_column(String(200), default="")
    attribution: Mapped[str] = mapped_column(Text, default="")
    source_url: Mapped[str] = mapped_column(String(500), default="")
    downloaded: Mapped[bool] = mapped_column(Boolean, default=False)
    # free = catálogo livre baixado sob demanda; imported = arquivo USFX
    # da própria igreja (fica só em data/, nunca é redistribuído).
    kind: Mapped[str] = mapped_column(String(20), default="free")
    abbreviation: Mapped[str] = mapped_column(String(40), default="")
    # completa | completa+adicionais | novo-testamento
    completeness: Mapped[str] = mapped_column(String(40), default="completa")


class MediaAsset(Base):
    """Imagem enviada pelo operador (fundo ou logo), guardada em data/media."""

    __tablename__ = "media_assets"

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(40), default="background", index=True)
    name: Mapped[str] = mapped_column(String(300), default="")
    filename: Mapped[str] = mapped_column(String(300), unique=True)
    content_type: Mapped[str] = mapped_column(String(100), default="image/png")
    size_bytes: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class BibleVerse(Base):
    __tablename__ = "bible_verses"

    id: Mapped[int] = mapped_column(primary_key=True)
    version_id: Mapped[int] = mapped_column(
        ForeignKey("bible_versions.id", ondelete="CASCADE"), index=True
    )
    book: Mapped[str] = mapped_column(String(80), index=True)
    chapter: Mapped[int] = mapped_column(Integer)
    verse: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)


class SpotifyConnection(Base):
    """Conexão Spotify do operador (linha única, id=1).

    Client ID e tokens ficam só no servidor local (SQLite em data/); nunca são
    devolvidos ao frontend nem gravados em log. Tabela própria, fora das
    configurações gerais, para nenhum endpoint genérico expor os tokens.
    """

    __tablename__ = "spotify_connection"

    id: Mapped[int] = mapped_column(primary_key=True)
    client_id: Mapped[str] = mapped_column(String(120), default="")
    access_token: Mapped[str] = mapped_column(Text, default="")
    refresh_token: Mapped[str] = mapped_column(Text, default="")
    token_type: Mapped[str] = mapped_column(String(40), default="Bearer")
    scope: Mapped[str] = mapped_column(Text, default="")
    expires_at: Mapped[datetime | None] = mapped_column(nullable=True)
    account_id: Mapped[str] = mapped_column(String(160), default="")
    display_name: Mapped[str] = mapped_column(String(300), default="")
    product: Mapped[str] = mapped_column(String(40), default="")
    last_error: Mapped[str] = mapped_column(Text, default="")
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)


class ApiBibleConnection(Base):
    """Chave da API.Bible da própria igreja (linha única, id=1).

    A chave fica só no servidor local (SQLite em data/); nunca é devolvida
    ao frontend depois de salva, nem gravada em log. Tabela própria, fora
    das configurações gerais — mesmo padrão da conexão Spotify.
    """

    __tablename__ = "apibible_connection"

    id: Mapped[int] = mapped_column(primary_key=True)
    api_key: Mapped[str] = mapped_column(Text, default="")
    last_error: Mapped[str] = mapped_column(Text, default="")
    last_tested_at: Mapped[datetime | None] = mapped_column(nullable=True)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)


class ApiBibleVersion(Base):
    """Versão licenciada disponível para a chave da igreja (API.Bible).

    Guardada após "Testar conexão" para o seletor de versão funcionar sem
    nova chamada; o texto em si só vem por passagem, com cache de 30 dias.
    """

    __tablename__ = "apibible_versions"

    id: Mapped[int] = mapped_column(primary_key=True)
    bible_id: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(300), default="")
    abbreviation: Mapped[str] = mapped_column(String(40), default="")
    language: Mapped[str] = mapped_column(String(20), default="por")
    copyright: Mapped[str] = mapped_column(Text, default="")
    info: Mapped[str] = mapped_column(Text, default="")
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)


class ApiBibleCache(Base):
    """Cache local de passagens da API.Bible, válido por 30 dias.

    Os termos da API.Bible exigem atualizar o conteúdo cacheado pelo menos
    a cada 30 dias: vencido o prazo, a plataforma revalida na API; sem
    internet, avisa que o texto está vencido e orienta usar versão livre.
    Remover a chave apaga o cache (texto licenciado não fica sem licença).
    """

    __tablename__ = "apibible_cache"

    id: Mapped[int] = mapped_column(primary_key=True)
    bible_id: Mapped[str] = mapped_column(String(80), index=True)
    cache_key: Mapped[str] = mapped_column(String(300), index=True)
    payload_json: Mapped[str] = mapped_column(Text, default="{}")
    fetched_at: Mapped[datetime] = mapped_column(default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(default=utcnow)
