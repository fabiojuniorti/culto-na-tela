from typing import Any

from pydantic import BaseModel, Field


class SongCreate(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    artist: str = ""
    album: str = ""
    duration_seconds: float | None = Field(default=None, gt=0)
    source: str = "local"
    external_id: str | None = None


class SongUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=300)
    artist: str | None = None
    album: str | None = None
    duration_seconds: float | None = Field(default=None, gt=0)
    # Vínculo com a faixa do Spotify: atualizado quando a mesma música
    # (título/artista/duração) toca por outra versão com id diferente.
    external_id: str | None = Field(default=None, max_length=300)


class LyricLineIn(BaseModel):
    position: int = 0
    start_seconds: float = Field(ge=0)
    text: str = ""


class LyricLineOut(BaseModel):
    position: int
    start_seconds: float
    text: str


class LyricOut(BaseModel):
    id: int
    source: str
    language: str
    confidence: float | None
    plain_text: str = ""
    raw_lrc: str = ""
    synced: bool = False
    lines: list[LyricLineOut]
    # Perfil de sincronia salvo: o acompanhamento automático aplica
    # escala/offset sobre os tempos das linhas (tempo = escala * t + offset).
    sync_scale: float = 1.0
    sync_offset_seconds: float = 0.0


class SongOut(BaseModel):
    id: int
    title: str
    artist: str
    album: str
    duration_seconds: float | None
    source: str
    external_id: str | None
    # Playlist da plataforma: sort_order persistido e posição 1..N na
    # sequência atual (iguais após a normalização; position é o exibido).
    sort_order: int = 0
    position: int = 0
    # Só na importação do Spotify: True quando o louvor já estava na
    # playlist (não duplica nem muda de posição).
    already_in_playlist: bool = False
    lyrics: list[LyricOut] = []


class PlaylistReorderRequest(BaseModel):
    # Nova sequência completa da playlist, na ordem desejada.
    song_ids: list[int] = Field(min_length=0)


class PlaylistCreate(BaseModel):
    name: str = Field(min_length=1, max_length=160)


class PlaylistUpdate(BaseModel):
    name: str = Field(min_length=1, max_length=160)


class PlaylistDuplicateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)


class PlaylistSongAdd(BaseModel):
    song_id: int


class PlaylistOut(BaseModel):
    id: int
    name: str
    song_count: int = 0
    song_ids: list[int] = []
    active: bool = False


class LyricCreate(BaseModel):
    source: str = "manual"
    language: str = "pt-BR"
    raw_lrc: str = ""
    plain_text: str = ""
    confidence: float | None = None
    lines: list[LyricLineIn] | None = None


class LyricUpdate(BaseModel):
    source: str | None = None
    plain_text: str | None = None
    raw_lrc: str | None = None
    confidence: float | None = None
    lines: list[LyricLineIn] | None = None
    scale: float | None = None
    offset_seconds: float | None = None
    anchors: list[dict[str, float]] | None = None
    reviewed: bool | None = None


class CandidateIn(BaseModel):
    title: str
    artist: str = ""
    album: str = ""
    duration_seconds: float | None = None
    synced: bool = False
    source: str = "lrclib"
    external_id: str | None = None
    synced_lyrics: str = ""
    plain_lyrics: str = ""
    confidence: float | None = None


class MatchRequest(BaseModel):
    title: str
    artist: str = ""
    album: str = ""
    duration_seconds: float | None = None
    candidates: list[CandidateIn] = []


class ApplyCandidateRequest(BaseModel):
    candidate: CandidateIn


class AnchorIn(BaseModel):
    source_seconds: float
    target_seconds: float


class SyncFitRequest(BaseModel):
    anchors: list[AnchorIn] = []
    times: list[float] = []


class QueueItemCreate(BaseModel):
    kind: str = "song"
    title: str = Field(min_length=1, max_length=300)
    song_id: int | None = None
    payload: dict[str, Any] = {}


class QueueItemUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=300)
    song_id: int | None = None
    payload: dict[str, Any] | None = None


class QueueMoveRequest(BaseModel):
    direction: str = Field(pattern="^(up|down)$")


class QueueItemOut(BaseModel):
    id: int
    position: int
    kind: str
    title: str
    song_id: int | None
    payload: dict[str, Any]


class SettingIn(BaseModel):
    value: Any = None


class ProjectionStateIn(BaseModel):
    mode: str | None = None
    eyebrow: str | None = None
    title: str | None = None
    subtitle: str | None = None
    body: str | None = None
    footer: str | None = None
    current_line: str | None = None
    next_line: str | None = None
    reference: str | None = None
    attribution: str | None = None
    background: str | None = None
    veil: float | None = Field(default=None, ge=0, le=90)
    logo_url: str | None = None
    align: str | None = None
    font_scale: float | None = Field(default=None, gt=0, le=3)
    blackout: bool | None = None
    bg_speed: float | None = Field(default=None, ge=0, le=2)
    bg_intensity: float | None = Field(default=None, ge=0.2, le=1.6)
