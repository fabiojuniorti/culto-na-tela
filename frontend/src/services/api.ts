export interface LyricLine { position: number; start_seconds: number; text: string }
export interface Lyric {
  id: number; source: string; language: string; confidence: number | null;
  plain_text: string; raw_lrc: string; lines: LyricLine[];
  // Tempos reais de LRC/ajuste (true) × letra em texto puro (false).
  synced?: boolean;
  // Perfil de sincronia salvo (tempo efetivo = escala * t + offset).
  sync_scale?: number; sync_offset_seconds?: number;
}
export interface Song {
  id: number; title: string; artist: string; album: string;
  duration_seconds: number | null; source: string; external_id: string | null;
  // Playlist da plataforma: ordem persistida e posição 1..N na sequência.
  sort_order?: number; position?: number;
  // Importação do Spotify: já estava na playlist (não duplicou).
  already_in_playlist?: boolean;
  lyrics: Lyric[];
}
export interface SavedPlaylist {
  id: number; name: string; song_count: number; song_ids: number[];
  active: boolean;
}
export interface UpdateStatus {
  current_version: string; repo: string;
  last_checked_at: string | null; latest_version: string | null;
  update_available: boolean; release_url: string | null;
  release_notes: string; requires_rebuild: boolean;
  check_error: string | null; state: string; state_message: string;
}
export interface BackupManifest {
  format: string; app_version: string; created_at: string;
  contains?: string[]; warning?: string;
}
export interface QueueItem {
  id: number; position: number; kind: "song" | "bible" | "slide";
  title: string; song_id: number | null; payload: Record<string, unknown>;
}
export interface SlideData {
  eyebrow: string; title: string; subtitle: string; body: string; footer: string;
  background: string; logoMode: "church" | "none" | "own"; logoUrl: string;
  align: "left" | "center" | "right";
}
export interface AppSettings {
  churchName: string; slideTitle: string; slideSubtitle: string; slideDate: string;
  slideMotto: string; logoUrl: string;
  backgrounds: { slide: string; lyrics: string; bible: string };
  veil: number; fontScale: number; align: "left" | "center" | "right";
  // Movimento dos fundos animados: velocidade e intensidade globais.
  backgroundSpeed: number; backgroundIntensity: number;
  // Adiantamento global da letra (s): positivo = letra antes da voz.
  lyricLeadSeconds: number;
}
export const defaultSettings: AppSettings = {
  churchName: "Igreja", slideTitle: "Culto de Celebração",
  slideSubtitle: "Seja bem-vindo à casa do Pai", slideDate: "", slideMotto: "",
  logoUrl: "", backgrounds: { slide: "estrelas", lyrics: "particulas", bible: "raios" },
  veil: 45, fontScale: 1, align: "center", lyricLeadSeconds: 0.5,
  backgroundSpeed: 0.8, backgroundIntensity: 1,
};
export interface ProjectionState {
  mode: "slide" | "lyrics" | "bible"; eyebrow: string; title: string; subtitle: string;
  body: string; footer: string; current_line: string; next_line: string;
  reference: string; attribution: string; background: string; veil: number;
  logo_url: string; align: string; font_scale: number; blackout: boolean;
  bg_speed?: number; bg_intensity?: number;
}
export const defaultProjection: ProjectionState = {
  mode: "slide", eyebrow: "Culto", title: "Bem-vindos",
  subtitle: "Plataforma Multimídia para Igreja", body: "", footer: "",
  current_line: "", next_line: "", reference: "", attribution: "",
  background: "estrelas", veil: 45, logo_url: "", align: "center",
  font_scale: 1, blackout: false, bg_speed: 0.8, bg_intensity: 1,
};
export interface Candidate {
  title: string; artist: string; album: string; duration_seconds: number | null;
  synced: boolean; source: string; external_id: string | null;
  synced_lyrics: string; plain_lyrics: string; confidence: number;
  reasons: string[]; auto_apply?: boolean;
}
export interface MediaAsset { id: number; kind: string; name: string; url: string }
export interface BibleCatalogEntry {
  code: string; name: string; abbreviation?: string; language: string;
  license_name: string; attribution: string; source_url: string;
  downloadable: boolean; downloaded: boolean; verse_count: number;
  // Camada do catálogo: livre baixável × importada pela igreja.
  kind?: "free" | "imported";
  completeness?: "completa" | "completa+adicionais" | "novo-testamento";
  draft?: boolean; size_label?: string;
}
export interface ApiBibleVersion {
  code: string; bible_id: string; name: string; abbreviation: string;
  language: string; copyright: string; info: string; kind: "apibible";
}
export interface ApiBibleStatus {
  configured: boolean; key_masked: string; last_error: string;
  last_tested_at: string | null; versions: ApiBibleVersion[];
  cache_entries: number; cache_days: number;
}
export interface BibleVerse {
  book: string; chapter: number; verse: number; text: string; reference: string;
  version_code: string; version_name: string; attribution: string;
  fums_token?: string | null; cache_expired?: boolean;
}
export interface BiblePassage {
  reference: string; version_code: string; version_name: string;
  attribution: string; verses: BibleVerse[]; text: string;
  // Posição para o controle anterior/próximo (ausente em itens antigos
  // da fila do culto salvos antes da v0.8.1).
  book?: string; chapter?: number; verse_start?: number | null;
  verse_count?: number; mode?: "verse" | "chapter";
  has_previous?: boolean; has_next?: boolean;
  // Versão licenciada via API.Bible: nome completo, token FUMS para
  // reportar a exibição e aviso de cache vencido sem internet.
  version_full_name?: string; source?: string;
  fums_token?: string | null; cache_expired?: boolean; cache_warning?: string;
}

export interface SpotifyStatus {
  connected: boolean; configured: boolean; client_id: string;
  // Player no navegador (DataShow) autorizado (escopo streaming concedido).
  streaming_ready?: boolean;
  redirect_uri: string; scopes: string[]; granted_scopes: string[];
  account: { id: string; display_name: string; product: string } | null;
  expires_at: string | null; last_error: string;
}
export interface SpotifyTrack {
  id: string; uri: string; title: string; artists: string; album: string;
  duration_ms: number; duration_seconds: number | null;
  image_url: string; is_playable: boolean;
}
export interface SpotifyPlaylist {
  id: string; uri: string; name: string; tracks: number;
  public: boolean; image_url: string;
}
export interface SpotifyDevice {
  id: string; name: string; type: string; type_label?: string;
  is_computer_or_phone?: boolean; is_active: boolean;
  is_restricted: boolean; volume_percent: number | null;
}
export interface SpotifyPlayer {
  is_playing: boolean; progress_ms: number;
  track: SpotifyTrack | null; device: SpotifyDevice | null;
  devices: SpotifyDevice[];
  preferred_device_id?: string | null;
}
export interface SpotifyPage<T> {
  items: T[]; total: number; limit: number; offset: number; has_next: boolean;
}
export interface SpotifyLibrary {
  account: { account_id: string; display_name: string; product: string };
  playlists: SpotifyPlaylist[];
  playlists_total: number; liked_tracks_total: number;
  saved_albums_total: number; followed_artists_total: number;
  now_playing: {
    is_playing: boolean; track: string; artists: string;
    device: string; device_type: string;
  } | null;
  warnings: string[]; status: SpotifyStatus;
}

const API_URL = (import.meta.env.VITE_API_URL as string | undefined) ?? "";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_URL}${path}`, {
    headers: { "Content-Type": "application/json" },
    ...init,
  });
  if (!response.ok) {
    let detail = "Algo falhou na plataforma local "
      + `(erro ${response.status}). Tente de novo; se repetir, reinicie o contêiner.`;
    try {
      const body = (await response.json()) as { detail?: string };
      if (body.detail) detail = body.detail;
    } catch { /* mantém mensagem padrão */ }
    throw new Error(detail);
  }
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}
const json = (value: unknown) => JSON.stringify(value);

export const api = {
  health: () => request<{ status: string }>("/api/health"),
  songs: () => request<Song[]>("/api/songs"),
  createSong: (data: Partial<Song>) =>
    request<Song>("/api/songs", { method: "POST", body: json(data) }),
  updateSong: (id: number, data: Partial<Song>) =>
    request<Song>(`/api/songs/${id}`, { method: "PATCH", body: json(data) }),
  deleteSong: (id: number) => request<void>(`/api/songs/${id}`, { method: "DELETE" }),
  // Nova sequência completa da playlist ativa (arrastar/subir/descer).
  reorderSongs: (songIds: number[]) =>
    request<Song[]>("/api/songs/reorder", {
      method: "POST", body: json({ song_ids: songIds }),
    }),
  // Playlists salvas: biblioteca separada das sequências nomeadas.
  playlists: () => request<SavedPlaylist[]>("/api/playlists"),
  createPlaylist: (name: string) =>
    request<SavedPlaylist>("/api/playlists", {
      method: "POST", body: json({ name }),
    }),
  renamePlaylist: (id: number, name: string) =>
    request<SavedPlaylist>(`/api/playlists/${id}`, {
      method: "PATCH", body: json({ name }),
    }),
  duplicatePlaylist: (id: number, name?: string) =>
    request<SavedPlaylist>(`/api/playlists/${id}/duplicate`, {
      method: "POST", body: json({ name: name || null }),
    }),
  deletePlaylist: (id: number) =>
    request<void>(`/api/playlists/${id}`, { method: "DELETE" }),
  activatePlaylist: (id: number) =>
    request<SavedPlaylist>(`/api/playlists/${id}/activate`, { method: "POST" }),
  addSongToPlaylist: (playlistId: number, songId: number) =>
    request<SavedPlaylist>(`/api/playlists/${playlistId}/songs`, {
      method: "POST", body: json({ song_id: songId }),
    }),
  removeSongFromPlaylist: (playlistId: number, songId: number) =>
    request<SavedPlaylist>(`/api/playlists/${playlistId}/songs/${songId}`, {
      method: "DELETE",
    }),
  reorderPlaylist: (playlistId: number, songIds: number[]) =>
    request<SavedPlaylist>(`/api/playlists/${playlistId}/reorder`, {
      method: "POST", body: json({ song_ids: songIds }),
    }),
  // Backup/restauração da data/ (contém conexão Spotify e chave API.Bible).
  downloadBackup: async () => {
    const response = await fetch(`${API_URL}/api/backup/download`);
    if (!response.ok) throw new Error("Não foi possível gerar o backup.");
    const disposition = response.headers.get("Content-Disposition") ?? "";
    const match = disposition.match(/filename="?([^"]+)"?/);
    return {
      blob: await response.blob(),
      filename: match?.[1] ?? "backup-plataforma-igreja.zip",
    };
  },
  inspectBackup: async (file: File) => {
    const form = new FormData();
    form.append("file", file);
    const response = await fetch(`${API_URL}/api/backup/inspect`, {
      method: "POST", body: form,
    });
    if (!response.ok) {
      let detail = "Arquivo de backup inválido.";
      try {
        const body = (await response.json()) as { detail?: string };
        if (body.detail) detail = body.detail;
      } catch { /* mantém mensagem padrão */ }
      throw new Error(detail);
    }
    return (await response.json()) as { ok: boolean; manifest: BackupManifest };
  },
  restoreBackup: async (file: File) => {
    const form = new FormData();
    form.append("file", file);
    const response = await fetch(`${API_URL}/api/backup/restore`, {
      method: "POST", body: form,
    });
    if (!response.ok) {
      let detail = "Não foi possível restaurar o backup.";
      try {
        const body = (await response.json()) as { detail?: string };
        if (body.detail) detail = body.detail;
      } catch { /* mantém mensagem padrão */ }
      throw new Error(detail);
    }
    return (await response.json()) as {
      ok: boolean; manifest: BackupManifest;
      pre_restore_backup: string; message: string;
    };
  },
  // Atualização automática via GitHub Releases (nunca instala sozinha).
  updateStatus: () => request<UpdateStatus>("/api/update/status"),
  checkUpdate: () =>
    request<UpdateStatus>("/api/update/check", { method: "POST" }),
  applyUpdate: () =>
    request<{ ok: boolean; version: string; message: string }>(
      "/api/update/apply", { method: "POST" },
    ),
  addLyric: (songId: number, data: Record<string, unknown>) =>
    request<Song>(`/api/songs/${songId}/lyrics`, { method: "POST", body: json(data) }),
  updateLyric: (songId: number, lyricId: number, data: Record<string, unknown>) =>
    request<Song>(`/api/songs/${songId}/lyrics/${lyricId}`, {
      method: "PUT", body: json(data),
    }),
  searchOnline: (data: Record<string, unknown>) =>
    request<Candidate[]>("/api/lyrics/search-online", { method: "POST", body: json(data) }),
  autoMatch: (songId: number, data: Record<string, unknown>) =>
    request<{ applied: boolean; candidates: Candidate[]; song: Song | null }>(
      `/api/songs/${songId}/lyrics/auto-match`, { method: "POST", body: json(data) },
    ),
  applyCandidate: (songId: number, candidate: Candidate) =>
    request<Song>(`/api/songs/${songId}/lyrics/apply-candidate`, {
      method: "POST", body: json({ candidate }),
    }),
  queue: () => request<QueueItem[]>("/api/queue"),
  addQueue: (data: Partial<QueueItem>) =>
    request<QueueItem>("/api/queue", { method: "POST", body: json(data) }),
  updateQueue: (id: number, data: Partial<QueueItem>) =>
    request<QueueItem>(`/api/queue/${id}`, { method: "PATCH", body: json(data) }),
  moveQueue: (id: number, direction: "up" | "down") =>
    request<QueueItem[]>(`/api/queue/${id}/move`, {
      method: "POST", body: json({ direction }),
    }),
  duplicateQueue: (id: number) =>
    request<QueueItem>(`/api/queue/${id}/duplicate`, { method: "POST" }),
  deleteQueue: (id: number) => request<void>(`/api/queue/${id}`, { method: "DELETE" }),
  settings: () => request<Record<string, unknown>>("/api/settings"),
  saveSetting: (key: string, value: unknown) =>
    request(`/api/settings/${key}`, { method: "PUT", body: json({ value }) }),
  media: () => request<MediaAsset[]>("/api/media"),
  uploadMedia: async (file: File, kind: "background" | "logo") => {
    const form = new FormData();
    form.append("file", file);
    form.append("kind", kind);
    const response = await fetch(`${API_URL}/api/media/upload`, { method: "POST", body: form });
    if (!response.ok) throw new Error("Não foi possível enviar a imagem");
    return (await response.json()) as MediaAsset;
  },
  deleteMedia: (id: number) => request<void>(`/api/media/${id}`, { method: "DELETE" }),
  bibleCatalog: () => request<BibleCatalogEntry[]>("/api/bible/catalog"),
  downloadBible: (code: string) =>
    request<{ verse_count: number }>(
      `/api/bible/${encodeURIComponent(code)}/download`, { method: "POST" },
    ),
  removeBible: (code: string) =>
    request<void>(`/api/bible/${encodeURIComponent(code)}`, { method: "DELETE" }),
  bibleReference: (code: string, q: string) =>
    request<BiblePassage>(
      `/api/bible/${encodeURIComponent(code)}/reference?q=${encodeURIComponent(q)}`,
    ),
  bibleSearch: (code: string, q: string) =>
    request<BibleVerse[]>(
      `/api/bible/${encodeURIComponent(code)}/search?q=${encodeURIComponent(q)}`,
    ),
  // API.Bible: a chave é da igreja, fica só no backend local e nunca
  // volta ao navegador depois de salva.
  apibibleStatus: () => request<ApiBibleStatus>("/api/bible/apibible/status"),
  saveApiBibleKey: (apiKey: string) =>
    request<ApiBibleStatus>("/api/bible/apibible/key", {
      method: "PUT", body: json({ api_key: apiKey }),
    }),
  removeApiBibleKey: () =>
    request<ApiBibleStatus>("/api/bible/apibible/key", { method: "DELETE" }),
  testApiBible: () =>
    request<ApiBibleStatus>("/api/bible/apibible/test", { method: "POST" }),
  importBible: async (form: FormData) => {
    const response = await fetch(`${API_URL}/api/bible/import`, {
      method: "POST", body: form,
    });
    if (!response.ok) {
      let detail = "Não foi possível importar o arquivo da Bíblia.";
      try {
        const body = (await response.json()) as { detail?: string };
        if (body.detail) detail = body.detail;
      } catch { /* mantém mensagem padrão */ }
      throw new Error(detail);
    }
    return (await response.json()) as { code: string; name: string; verse_count: number };
  },
  bibleNavigate: (passage: BiblePassage, direction: "previous" | "next") => {
    const params = new URLSearchParams({
      book: passage.book ?? "",
      chapter: String(passage.chapter ?? 1),
      direction,
      mode: passage.mode ?? "verse",
      verse_count: String(passage.verse_count ?? passage.verses.length ?? 1),
    });
    if (passage.verse_start != null) {
      params.set("verse_start", String(passage.verse_start));
    }
    return request<BiblePassage>(
      `/api/bible/${encodeURIComponent(passage.version_code)}/navigate?${params.toString()}`,
    );
  },
  spotifyStatus: () => request<SpotifyStatus>("/api/spotify/status"),
  saveSpotifyClientId: (clientId: string) =>
    request<SpotifyStatus>("/api/spotify/config", {
      method: "PUT", body: json({ client_id: clientId }),
    }),
  spotifyConnect: () =>
    request<{ authorize_url: string }>("/api/spotify/connect", { method: "POST" }),
  spotifyDisconnect: () =>
    request<SpotifyStatus>("/api/spotify/disconnect", { method: "POST" }),
  spotifyLibrary: () =>
    request<SpotifyLibrary>("/api/spotify/library", { method: "POST" }),
  spotifySearch: (q: string) =>
    request<SpotifyPage<SpotifyTrack>>(
      `/api/spotify/search?q=${encodeURIComponent(q)}&limit=10`,
    ),
  spotifyPlaylists: (offset = 0) =>
    request<SpotifyPage<SpotifyPlaylist>>(`/api/spotify/playlists?limit=50&offset=${offset}`),
  spotifyPlaylistItems: (playlistId: string, offset = 0) =>
    request<SpotifyPage<SpotifyTrack>>(
      `/api/spotify/playlists/${encodeURIComponent(playlistId)}/items?limit=50&offset=${offset}`,
    ),
  spotifyLikedTracks: (offset = 0) =>
    request<SpotifyPage<SpotifyTrack>>(`/api/spotify/liked-tracks?limit=50&offset=${offset}`),
  spotifyPlayer: () => request<SpotifyPlayer>("/api/spotify/player"),
  // Access token de curta duração para o getOAuthToken do Web Playback SDK.
  spotifyPlayerToken: () =>
    request<{ access_token: string; expires_at: string | null }>(
      "/api/spotify/player-token",
    ),
  spotifyPlay: (uri: string, deviceId?: string, positionMs?: number) =>
    request<{ ok: boolean; message: string }>("/api/spotify/player/play", {
      method: "POST",
      body: json({
        uri, device_id: deviceId || null,
        position_ms: positionMs ? Math.round(positionMs) : null,
      }),
    }),
  spotifyResume: (deviceId?: string) =>
    request<{ ok: boolean; message: string }>("/api/spotify/player/resume", {
      method: "POST", body: json({ device_id: deviceId || null }),
    }),
  spotifyPause: (deviceId?: string) =>
    request<{ ok: boolean; message: string }>("/api/spotify/player/pause", {
      method: "POST", body: json({ device_id: deviceId || null }),
    }),
  spotifyNext: (deviceId?: string) =>
    request<{ ok: boolean; message: string }>("/api/spotify/player/next", {
      method: "POST", body: json({ device_id: deviceId || null }),
    }),
  spotifyPrevious: (deviceId?: string) =>
    request<{ ok: boolean; message: string }>("/api/spotify/player/previous", {
      method: "POST", body: json({ device_id: deviceId || null }),
    }),
  spotifySeek: (positionMs: number, deviceId?: string) =>
    request<{ ok: boolean; message: string }>("/api/spotify/player/seek", {
      method: "POST",
      body: json({ position_ms: Math.round(positionMs), device_id: deviceId || null }),
    }),
  spotifyImport: (track: SpotifyTrack) =>
    request<Song>("/api/spotify/import", {
      method: "POST",
      body: json({
        id: track.id, uri: track.uri, title: track.title,
        artists: track.artists, album: track.album,
        duration_seconds: track.duration_seconds, duration_ms: track.duration_ms,
      }),
    }),
  projection: () => request<ProjectionState>("/api/projection/state"),
  updateProjection: (state: Partial<ProjectionState>) =>
    request<ProjectionState>("/api/projection/state", { method: "POST", body: json(state) }),
  websocketUrl: () => {
    if (API_URL) return `${API_URL.replace(/^http/, "ws")}/api/ws/projection`;
    const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
    return `${protocol}//${window.location.host}/api/ws/projection`;
  },
};
