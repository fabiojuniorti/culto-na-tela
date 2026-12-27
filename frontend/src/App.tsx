import {
  FormEvent, ReactNode, useCallback, useEffect, useMemo, useRef, useState,
} from "react";
import {
  api, ApiBibleStatus, AppSettings, BackupManifest, UpdateStatus, BibleCatalogEntry, BiblePassage,
  BibleVerse, Candidate,
  defaultProjection, defaultSettings, MediaAsset, ProjectionState, QueueItem,
  SavedPlaylist, SlideData, Song, SpotifyDevice, SpotifyLibrary, SpotifyPlayer,
  SpotifyPlaylist, SpotifyStatus, SpotifyTrack,
} from "./services/api";
import {
  loadSpotifySdk, sdkTrackOut, SdkError, SdkPlaybackState, SpotifySdkPlayer,
} from "./services/spotifyPlayer";
import {
  effectiveLineStart, lineIndexAt, normalizeName, trackMatchKind,
  trackMatchesSong,
} from "./services/lyricsFollow";
import { reportFums } from "./services/fums";
import {
  BACKGROUNDS, BACKGROUND_GROUPS, BackgroundLayer, BackgroundSelectOptions,
  effectiveVeil, normalizeBackgroundId,
} from "./backgrounds";

type Tab = "culto" | "louvor" | "biblia" | "slide" | "fundos" | "config";

/** Velocidade/intensidade dos fundos: faixas seguras e padrão suave. */
function clampBackgroundMotion(value: unknown, fallback: number, min: number, max: number): number {
  const numeric = typeof value === "number" ? value : Number(value);
  if (!Number.isFinite(numeric)) return fallback;
  return Math.round(Math.min(max, Math.max(min, numeric)) * 100) / 100;
}

// A API do Spotify só lista dispositivos Connect disponíveis/ativos
// recentemente: caixas de som (Alexa) ficam sempre online, mas o app no
// computador só aparece aberto e ativo. O backend já traduz o tipo e indica
// o preferido; aqui fica o reserva para respostas antigas.
const DEVICE_TYPE_LABELS: Record<string, string> = {
  Computer: "Computador", Smartphone: "Celular", Tablet: "Tablet",
  Speaker: "Caixa de som", TV: "TV", AVR: "Receiver",
  STB: "Aparelho de TV", AudioDongle: "Adaptador de áudio",
  GameConsole: "Console de videogame", CastVideo: "Chromecast (vídeo)",
  CastAudio: "Chromecast (áudio)", Automobile: "Carro", Unknown: "Dispositivo",
};

function deviceTypeLabel(device: SpotifyDevice): string {
  return device.type_label || DEVICE_TYPE_LABELS[device.type] || device.type || "Dispositivo";
}

function isComputerOrPhone(device: SpotifyDevice): boolean {
  return device.is_computer_or_phone
    ?? (device.type === "Computer" || device.type === "Smartphone");
}

function preferredDeviceId(devices: SpotifyDevice[]): string {
  const computers = devices.filter((device) => device.type === "Computer");
  const computer = computers.find((device) => device.is_active) ?? computers[0];
  if (computer) return computer.id;
  return devices.find((device) => device.is_active)?.id ?? devices[0]?.id ?? "";
}

/** Adiantamento global da letra: faixa -2,0..+2,0s em passos de 0,1. */
function clampLyricLead(value: unknown): number {
  const numeric = typeof value === "number" ? value : Number(value);
  if (!Number.isFinite(numeric)) return 0.5;
  return Math.round(Math.min(2, Math.max(-2, numeric)) * 10) / 10;
}

function formatSecondsPt(value: number): string {
  return value.toFixed(1).replace(".", ",");
}

function formatTime(seconds: number): string {
  const safe = Math.max(0, seconds || 0);
  const minutes = Math.floor(safe / 60);
  const rest = safe - minutes * 60;
  return `${minutes}:${rest.toFixed(1).padStart(4, "0")}`;
}

/**
 * Letra vigente do louvor. Reaplicar uma candidata/busca cria um registro
 * novo sem apagar o anterior; usar sempre lyrics[0] prendia o karaokê na
 * letra antiga (tempos errados) mesmo com a nova sincronizada salva.
 * Vigente = sincronizada com linhas mais recente; senão, a mais recente.
 */
function primaryLyric(song: Song | null | undefined) {
  const lyrics = song?.lyrics ?? [];
  if (!lyrics.length) return null;
  const byRecency = [...lyrics].sort((a, b) => b.id - a.id);
  return byRecency.find((lyric) => lyric.synced && lyric.lines.length)
    ?? byRecency.find((lyric) => lyric.lines.length)
    ?? byRecency[0];
}

/** Status pequeno da letra na playlist: sincronizada, texto puro ou sem letra. */
function lyricStatus(song: Song): { kind: "synced" | "plain" | "none"; label: string } {
  const lyric = primaryLyric(song);
  const lineCount = lyric?.lines.length ?? 0;
  if (!lyric || (!lineCount && !lyric.plain_text.trim())) {
    return { kind: "none", label: "Sem letra" };
  }
  if (lineCount && (lyric.synced ?? true)) {
    return {
      kind: "synced",
      label: `Letra sincronizada · ${lineCount} linha${lineCount === 1 ? "" : "s"}`,
    };
  }
  return { kind: "plain", label: "Letra sem sincronia" };
}

/** Louvores de uma playlist salva, na ordem dela, posições 1..N. */
function orderPlaylistSongs(songs: Song[]): Song[] {
  return songs.map((song, index) => ({ ...song, position: index + 1 }));
}

function slideFromSettings(settings: AppSettings): SlideData {
  return {
    eyebrow: settings.churchName,
    title: settings.slideTitle,
    subtitle: settings.slideSubtitle,
    body: settings.slideMotto,
    footer: settings.slideDate,
    background: settings.backgrounds.slide,
    logoMode: settings.logoUrl ? "church" : "none",
    logoUrl: "",
    align: settings.align,
  };
}

function slideToProjection(slide: SlideData, settings: AppSettings): ProjectionState {
  return {
    ...defaultProjection,
    mode: "slide",
    eyebrow: slide.eyebrow,
    title: slide.title,
    subtitle: slide.subtitle,
    body: slide.body,
    footer: slide.footer,
    background: slide.background,
    veil: settings.veil,
    logo_url: slide.logoMode === "church" ? settings.logoUrl
      : slide.logoMode === "own" ? slide.logoUrl : "",
    align: slide.align,
    font_scale: settings.fontScale,
    blackout: false,
    bg_speed: settings.backgroundSpeed,
    bg_intensity: settings.backgroundIntensity,
  };
}

function parseSlide(item: QueueItem, settings: AppSettings): SlideData {
  const raw = item.payload.slide;
  if (raw && typeof raw === "object") {
    return { ...slideFromSettings(settings), ...(raw as Partial<SlideData>) };
  }
  return slideFromSettings(settings);
}

/**
 * Botão Projetar com dois estados inequívocos (Louvor v0.7.2, Bíblia
 * v0.8.1): fora do ar, anel dourado pulsante + ▶ em círculo piscando
 * chamando a ação; ao vivo, vermelho "Projetando ao vivo" com ponto
 * piscando. prefers-reduced-motion desliga o piscar no CSS.
 */
function ProjectButton({
  isLive, inviteLabel, liveLabel = "Projetando ao vivo", disabled,
  ariaLabel, title, onClick, className = "",
}: {
  isLive: boolean;
  inviteLabel: string;
  liveLabel?: string;
  disabled?: boolean;
  ariaLabel: string;
  title: string;
  onClick: () => void;
  className?: string;
}) {
  return (
    <button
      type="button"
      className={`button secondary project-song${isLive ? " is-live" : " invite"} ${className}`}
      disabled={disabled}
      aria-pressed={isLive}
      aria-label={ariaLabel}
      title={title}
      onClick={onClick}
    >
      {isLive ? (
        <>
          <span className="live-dot" aria-hidden="true" />
          {liveLabel}
        </>
      ) : (
        <>
          <span className="project-song-icon" aria-hidden="true">▶</span>
          {inviteLabel}
        </>
      )}
    </button>
  );
}

function Stage({
  state, label, speed, intensity,
}: {
  state: ProjectionState; label?: string; speed?: number; intensity?: number;
}) {
  if (state.blackout) {
    return (
      <div className="stage blackout" aria-label={label ?? "Tela preta"}>
        {label && <span className="stage-label">{label}</span>}
      </div>
    );
  }
  return (
    <div className="stage" aria-label={label}>
      <BackgroundLayer
        background={state.background}
        speed={speed ?? state.bg_speed ?? 0.8}
        intensity={intensity ?? state.bg_intensity ?? 1}
      />
      <div
        className="stage-veil"
        style={{ opacity: effectiveVeil(state.background, state.veil) / 100 }}
      />
      {label && <span className="stage-label">{label}</span>}
      <div
        className={`stage-content${state.mode === "bible" ? " stage-content-bible" : ""}`}
        style={{ textAlign: state.align as "left" | "center" | "right", fontSize: `${state.font_scale}rem` }}
      >
        {state.logo_url && <img className="stage-logo" src={state.logo_url} alt="Logo da igreja" />}
        {state.mode === "slide" && (
          <>
            {state.eyebrow && <p className="stage-eyebrow">{state.eyebrow}</p>}
            <h2>{state.title}</h2>
            {state.subtitle && <p className="stage-subtitle">{state.subtitle}</p>}
            {state.body && <p className="stage-body">{state.body}</p>}
            {state.footer && <p className="stage-footer">{state.footer}</p>}
          </>
        )}
        {state.mode === "lyrics" && (
          <>
            <h2 className="stage-lyric">{state.current_line}</h2>
            {state.next_line && <p className="stage-next">{state.next_line}</p>}
          </>
        )}
        {state.mode === "bible" && (
          <>
            <p className="stage-verse">{state.body}</p>
            <p className="stage-eyebrow stage-reference">{state.reference}</p>
          </>
        )}
      </div>
      {state.mode === "bible" && state.attribution && (
        <p className="stage-bible-attribution">{state.attribution}</p>
      )}
      {state.mode === "lyrics" && state.footer && (
        <p className="stage-lyric-footer">{state.footer}</p>
      )}
    </div>
  );
}

function ProjectionView() {
  const [state, setState] = useState<ProjectionState>(defaultProjection);
  useEffect(() => {
    let socket: WebSocket | null = null;
    let reconnect: number | undefined;
    let closed = false;
    const connect = () => {
      socket = new WebSocket(api.websocketUrl());
      socket.onmessage = (event) => {
        try {
          const message = JSON.parse(event.data) as { state?: ProjectionState };
          if (message.state) setState({ ...defaultProjection, ...message.state });
        } catch { /* ignora mensagem inválida */ }
      };
      socket.onclose = () => {
        if (!closed) reconnect = window.setTimeout(connect, 1500);
      };
    };
    connect();
    api.projection().then((value) => setState({ ...defaultProjection, ...value })).catch(() => undefined);
    return () => {
      closed = true;
      window.clearTimeout(reconnect);
      socket?.close();
    };
  }, []);
  return (
    <main
      className="projection-page"
      title="Clique para tela cheia"
      onClick={() => {
        if (document.fullscreenElement) void document.exitFullscreen();
        else void document.documentElement.requestFullscreen().catch(() => undefined);
      }}
    >
      <Stage state={state} />
    </main>
  );
}

interface EditorState { itemId: number | null; draft: SlideData }

function LouvorSection({
  title, open, onToggle, badge, children, className = "",
}: {
  title: string;
  open: boolean;
  onToggle: () => void;
  badge?: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  return (
    <section className={`card section-card ${className}`.trim()} aria-label={title}>
      <button
        type="button"
        className="section-header"
        aria-expanded={open}
        onClick={onToggle}
      >
        <span className="section-title">{title}</span>
        {badge}
        <span className={open ? "section-chevron open" : "section-chevron"} aria-hidden="true">▾</span>
      </button>
      {open && <div className="section-body">{children}</div>}
    </section>
  );
}

function SlideEditor({
  editor, settings, media, onSaved, onClose, registerFlush, onPreview,
}: {
  editor: EditorState;
  settings: AppSettings;
  media: MediaAsset[];
  onSaved: (item: QueueItem) => void;
  onClose: () => void;
  registerFlush: (flush: (() => Promise<boolean>) | null) => void;
  onPreview: (state: ProjectionState) => void;
}) {
  const [draft, setDraft] = useState<SlideData>(editor.draft);
  const [itemId, setItemId] = useState<number | null>(editor.itemId);
  const [status, setStatus] = useState("Sem alterações");
  const [warning, setWarning] = useState(false);
  const dirtyRef = useRef(false);
  const draftRef = useRef(draft);
  const itemIdRef = useRef(itemId);
  draftRef.current = draft;
  itemIdRef.current = itemId;

  const save = useCallback(async (): Promise<boolean> => {
    const current = draftRef.current;
    if (!current.title.trim()) {
      setStatus("Falta o título para salvar");
      return false;
    }
    setStatus("Salvando…");
    try {
      const payload = { slide: current };
      const item = itemIdRef.current
        ? await api.updateQueue(itemIdRef.current, { title: current.title.trim(), payload })
        : await api.addQueue({ kind: "slide", title: current.title.trim(), payload });
      itemIdRef.current = item.id;
      setItemId(item.id);
      dirtyRef.current = false;
      setStatus("Salvo automaticamente");
      onSaved(item);
      return true;
    } catch (error) {
      setStatus(error instanceof Error ? error.message : "Erro ao salvar");
      return false;
    }
  }, [onSaved]);

  useEffect(() => {
    registerFlush(save);
    return () => registerFlush(null);
  }, [registerFlush, save]);

  useEffect(() => {
    onPreview(slideToProjection(draft, settings));
    if (!dirtyRef.current) return;
    if (!draft.title.trim()) {
      setStatus("Falta o título para salvar");
      return;
    }
    setStatus("Alterações pendentes…");
    const timer = window.setTimeout(() => { void save(); }, 600);
    return () => window.clearTimeout(timer);
  }, [draft, onPreview, save, settings]);

  const update = (patch: Partial<SlideData>) => {
    dirtyRef.current = true;
    setWarning(false);
    setDraft((value) => ({ ...value, ...patch }));
  };

  const close = async () => {
    if (dirtyRef.current && !draftRef.current.title.trim()) {
      setWarning(true);
      return;
    }
    await save();
    onClose();
  };

  return (
    <section className="card editor" aria-label="Editor de slide">
      <div className="row between">
        <h3>{itemId ? "Editar slide" : "Novo slide"}</h3>
        <span className="save-status" role="status">{status}</span>
      </div>
      <div className="form-grid">
        <label>Chamada<input value={draft.eyebrow} onChange={(e) => update({ eyebrow: e.target.value })} /></label>
        <label>Título *<input value={draft.title} onChange={(e) => update({ title: e.target.value })} placeholder="Ex.: Avisos" /></label>
        <label>Subtítulo<input value={draft.subtitle} onChange={(e) => update({ subtitle: e.target.value })} /></label>
        <label>Rodapé<input value={draft.footer} onChange={(e) => update({ footer: e.target.value })} /></label>
        <label className="wide">Texto<textarea rows={4} value={draft.body} onChange={(e) => update({ body: e.target.value })} /></label>
        <label>Fundo
          <select value={draft.background} onChange={(e) => update({ background: e.target.value })}>
            <BackgroundSelectOptions media={media.filter((m) => m.kind === "background")} />
          </select>
        </label>
        <label>Logo
          <select value={draft.logoMode} onChange={(e) => update({ logoMode: e.target.value as SlideData["logoMode"] })}>
            <option value="church">Logo da igreja</option>
            <option value="none">Sem logo</option>
            <option value="own">Logo própria do slide</option>
          </select>
        </label>
        {draft.logoMode === "own" && (
          <label>Enviar logo própria
            <input type="file" accept="image/png,image/jpeg,image/webp,image/gif" onChange={async (e) => {
              const file = e.target.files?.[0];
              if (file) {
                const uploaded = await api.uploadMedia(file, "logo");
                update({ logoUrl: uploaded.url });
              }
            }} />
          </label>
        )}
        <label>Alinhamento
          <select value={draft.align} onChange={(e) => update({ align: e.target.value as SlideData["align"] })}>
            <option value="left">Esquerda</option>
            <option value="center">Centro</option>
            <option value="right">Direita</option>
          </select>
        </label>
      </div>
      <p className="hint">Salvamento automático: fechar ou trocar de aba grava antes o que estiver pendente.</p>
      {warning && (
        <div className="alert" role="alert">
          Falta o título para salvar este slide.
          <div className="row">
            <button className="button" onClick={() => setWarning(false)}>Voltar e dar um título</button>
            <button className="button secondary" onClick={onClose}>Fechar sem salvar</button>
          </div>
        </div>
      )}
      <div className="row">
        <button className="button" onClick={() => void close()}>Fechar editor</button>
        <button className="button secondary" onClick={() => onPreview(slideToProjection(draft, settings))}>
          Mostrar na prévia
        </button>
      </div>
    </section>
  );
}

function OperatorView() {
  const [tab, setTab] = useState<Tab>("culto");
  const [online, setOnline] = useState<boolean | null>(null);
  const [notice, setNotice] = useState("");
  const [settings, setSettings] = useState<AppSettings>(defaultSettings);
  const [settingsStatus, setSettingsStatus] = useState("");
  const [songs, setSongs] = useState<Song[]>([]);
  // Playlists salvas (v0.10.0): biblioteca separada das sequências.
  const [savedPlaylists, setSavedPlaylists] = useState<SavedPlaylist[]>([]);
  const [newPlaylistName, setNewPlaylistName] = useState("");
  const [renamePlaylistName, setRenamePlaylistName] = useState("");
  const [librarySongId, setLibrarySongId] = useState("");
  const [libraryTargetPlaylistId, setLibraryTargetPlaylistId] = useState("");
  const [playlistBusy, setPlaylistBusy] = useState(false);
  // Backup/restauração (Configurações).
  const [backupBusy, setBackupBusy] = useState(false);
  const [restoreFile, setRestoreFile] = useState<File | null>(null);
  const [restoreManifest, setRestoreManifest] = useState<BackupManifest | null>(null);
  // Atualização automática (GitHub Releases): verifica ao abrir e a cada
  // 6h; instalar é sempre clique do operador, nunca silencioso.
  const [updateInfo, setUpdateInfo] = useState<UpdateStatus | null>(null);
  const [updateBusy, setUpdateBusy] = useState(false);
  const [queue, setQueue] = useState<QueueItem[]>([]);

  useEffect(() => {
    let cancelled = false;
    const verify = async () => {
      try {
        const status = await api.checkUpdate();
        if (!cancelled) setUpdateInfo(status);
      } catch { /* offline: segue sem aviso */ }
    };
    void verify();
    const timer = window.setInterval(() => void verify(), 6 * 60 * 60 * 1000);
    return () => { cancelled = true; window.clearInterval(timer); };
  }, []);

  const applyUpdate = async () => {
    if (!updateInfo?.latest_version) return;
    if (!window.confirm(
      `Atualizar para a v${updateInfo.latest_version}? A plataforma faz `
      + "backup automático, preserva todos os dados e reinicia em "
      + "alguns segundos. Faça fora do horário do culto.",
    )) return;
    setUpdateBusy(true);
    try {
      const result = await api.applyUpdate();
      setNotice(result.message);
      // Aguarda o backend voltar na versão nova e recarrega o operador.
      const deadline = Date.now() + 120000;
      const poll = async (): Promise<void> => {
        try {
          const status = await api.updateStatus();
          if (status.current_version === result.version) {
            window.location.reload();
            return;
          }
        } catch { /* reiniciando */ }
        if (Date.now() < deadline) window.setTimeout(() => void poll(), 3000);
        else setNotice("A atualização foi aplicada, mas a plataforma ainda não voltou. Aguarde um pouco e recarregue a página.");
      };
      window.setTimeout(() => void poll(), 4000);
    } catch (error) {
      showError(error);
      setUpdateBusy(false);
    }
  };
  const [media, setMedia] = useState<MediaAsset[]>([]);
  const [preview, setPreview] = useState<ProjectionState>(defaultProjection);
  const [live, setLive] = useState<ProjectionState>(defaultProjection);
  const [editor, setEditor] = useState<EditorState | null>(null);
  const editorFlushRef = useRef<(() => Promise<boolean>) | null>(null);
  const panelRef = useRef<HTMLDivElement | null>(null);
  const settingsLoadedRef = useRef(false);

  const [selectedSongId, setSelectedSongId] = useState<number | null>(null);
  const [position, setPosition] = useState(0);
  const [playing, setPlaying] = useState(false);
  // Acompanhamento automático da letra: a linha projetada segue a posição
  // da música no Spotify. Linha anterior/próxima manual desliga (modo
  // manual) até o operador religar ou projetar o louvor de novo.
  const [followMusic, setFollowMusic] = useState(true);
  // "Só fundo": datashow só com o fundo animado (instrumental/oração),
  // sem parar a música. Louvor sem letra já projeta assim automaticamente.
  const [backgroundOnly, setBackgroundOnly] = useState(false);
  // Playlist ativa: Anterior/Próxima e o fim de cada faixa seguem a
  // sequência dela (não a fila do Spotify nem as outras playlists).
  const [playlistQuery, setPlaylistQuery] = useState("");
  const [dragSongId, setDragSongId] = useState<number | null>(null);
  const [dropTarget, setDropTarget] = useState<{ id: number; before: boolean } | null>(null);
  const [playSequential, setPlaySequential] = useState(true);
  const [repeatPlaylist, setRepeatPlaylist] = useState(false);
  const playSessionRef = useRef(0);
  const prevPlaybackRef = useRef<{
    trackId: string; progressMs: number; durationMs: number;
    isPlaying: boolean; session: number; track: SpotifyTrack;
  } | null>(null);
  const handledEndRef = useRef("");
  const suppressEndRef = useRef("");
  const advancingRef = useRef(false);
  const [projectedSongId, setProjectedSongId] = useState<number | null>(null);
  const [candidates, setCandidates] = useState<Candidate[]>([]);
  const [syncLines, setSyncLines] = useState<{ start_seconds: number; text: string }[]>([]);
  const [syncUndo, setSyncUndo] = useState<{ start_seconds: number; text: string }[][]>([]);
  const [offset, setOffset] = useState(0);
  const [shift, setShift] = useState(0);
  const [scale, setScale] = useState(1);
  const [markIndex, setMarkIndex] = useState(0);

  const [spotify, setSpotify] = useState<SpotifyStatus | null>(null);
  const [clientId, setClientId] = useState("");
  const [spotifyLibrary, setSpotifyLibrary] = useState<SpotifyLibrary | null>(null);
  const [spotifyBusy, setSpotifyBusy] = useState(false);
  const [redirectCopied, setRedirectCopied] = useState(false);
  const [spotifyQuery, setSpotifyQuery] = useState("");
  const [spotifyResults, setSpotifyResults] = useState<SpotifyTrack[] | null>(null);
  const [spotifyPlaylists, setSpotifyPlaylists] = useState<SpotifyPlaylist[] | null>(null);
  const [spotifyBrowse, setSpotifyBrowse] = useState<{
    title: string; tracks: SpotifyTrack[]; total: number;
    offset: number; hasNext: boolean; playlistId: string | null;
  } | null>(null);
  const [spotifyPlayer, setSpotifyPlayer] = useState<SpotifyPlayer | null>(null);
  const [spotifyDeviceId, setSpotifyDeviceId] = useState("");
  // Escolha manual do operador nunca é trocada silenciosamente pela
  // preferência automática (computador) nas atualizações da lista.
  const spotifyDeviceManualRef = useRef(false);
  const [devicesSearching, setDevicesSearching] = useState(false);
  const [devicesCheckedAt, setDevicesCheckedAt] = useState<Date | null>(null);
  const [spotifySectionBusy, setSpotifySectionBusy] = useState(false);
  const [importedSong, setImportedSong] = useState<Song | null>(null);
  // Sub-abas do Louvor (v0.10.1): Player = operação do culto;
  // Playlists = preparação. Lembrada na sessão do navegador.
  const [louvorSubTab, setLouvorSubTab] = useState<"player" | "playlists">(
    () => (sessionStorage.getItem("louvor-subtab") === "playlists"
      ? "playlists" : "player"),
  );
  const changeLouvorSubTab = (next: "player" | "playlists") => {
    setLouvorSubTab(next);
    sessionStorage.setItem("louvor-subtab", next);
    panelRef.current?.scrollTo({ top: 0 });
  };
  const [louvorSections, setLouvorSections] = useState({
    spotify: true, biblioteca: true, letra: false, cadastro: false,
  });
  const toggleSection = (key: keyof typeof louvorSections) =>
    setLouvorSections((value) => ({ ...value, [key]: !value[key] }));
  const openLetraSection = useCallback(
    () => setLouvorSections((value) => ({ ...value, letra: true })), [],
  );

  // Player no navegador (Web Playback SDK): dispositivo "CultoNaTela" criado
  // nesta aba, para tocar sem o aplicativo do Spotify aberto no Mac.
  const [datashowPlayer, setDatashowPlayer] = useState<{
    status: "off" | "loading" | "ready" | "error";
    deviceId: string;
    error: string;
  }>({ status: "off", deviceId: "", error: "" });
  const [sdkPlayback, setSdkPlayback] = useState<{
    track: SpotifyTrack; isPlaying: boolean; progressMs: number;
  } | null>(null);
  const sdkPlayerRef = useRef<SpotifySdkPlayer | null>(null);
  const datashowDeviceIdRef = useRef("");
  // Conexão antiga, sem o escopo streaming: pede uma reconexão única.
  const spotifyNeedsReconnect = Boolean(spotify?.connected)
    && !(spotify?.streaming_ready
      ?? spotify?.granted_scopes.includes("streaming"));
  const datashowReady = datashowPlayer.status === "ready"
    && Boolean(datashowPlayer.deviceId);

  const externalDevices = spotifyPlayer?.devices ?? [];
  // O CultoNaTela entra no seletor assim que o SDK fica pronto; a API pode
  // listá-lo também, então ele é deduplicado pelo device_id.
  const spotifyDevices: SpotifyDevice[] = datashowReady
    ? [
      {
        id: datashowPlayer.deviceId,
        name: "CultoNaTela (neste navegador)",
        type: "Computer",
        type_label: "Neste navegador",
        is_computer_or_phone: true,
        is_active: Boolean(sdkPlayback),
        is_restricted: false,
        volume_percent: null,
      },
      ...externalDevices.filter((device) => device.id !== datashowPlayer.deviceId),
    ]
    : externalDevices;
  const hasComputerOrPhone = spotifyDevices.some(isComputerOrPhone);
  // Pausar/próxima/seek vão para o dispositivo que está tocando; o botão
  // Tocar de uma faixa usa o dispositivo selecionado no seletor.
  const transportDeviceId = spotifyPlayer?.device?.id || spotifyDeviceId;

  const [bibleCatalog, setBibleCatalog] = useState<BibleCatalogEntry[]>([]);
  const [apiBible, setApiBible] = useState<ApiBibleStatus | null>(null);
  const [apiBibleKey, setApiBibleKey] = useState("");
  const [apiBibleBusy, setApiBibleBusy] = useState(false);
  const [importForm, setImportForm] = useState({
    name: "", abbreviation: "", license: "", attribution: "", confirm: false,
  });
  const [importFile, setImportFile] = useState<File | null>(null);
  const [bibleCode, setBibleCode] = useState("BLIVRE");
  const [passage, setPassage] = useState<BiblePassage | null>(null);
  const [passageBusy, setPassageBusy] = useState(false);
  const [verseResults, setVerseResults] = useState<BibleVerse[]>([]);

  const selectedSong = useMemo(
    () => songs.find((song) => song.id === selectedSongId) ?? songs[0] ?? null,
    [songs, selectedSongId],
  );
  const lyric = primaryLyric(selectedSong);
  const lines = lyric?.lines ?? [];
  const syncScale = lyric?.sync_scale ?? 1;
  const syncOffset = lyric?.sync_offset_seconds ?? 0;
  // Adiantamento global (Configurações): soma com o ajuste do louvor.
  const lyricLead = clampLyricLead(settings.lyricLeadSeconds);

  // Reprodução atual, fonte única: quem está TOCANDO manda. Um SDK pausado
  // com a faixa anterior não pode mascarar um dispositivo externo tocando
  // o próximo louvor (e vice-versa) — era um caminho para o acompanhamento
  // ficar preso no louvor anterior. Sem ninguém tocando, vale o SDK.
  const sdkSource = sdkPlayback?.track
    ? {
      track: sdkPlayback.track, isPlaying: sdkPlayback.isPlaying,
      progressMs: sdkPlayback.progressMs, onDatashow: true,
    }
    : null;
  const apiSource = spotifyPlayer?.track
    ? {
      track: spotifyPlayer.track, isPlaying: spotifyPlayer.is_playing,
      progressMs: spotifyPlayer.progress_ms, onDatashow: false,
    }
    : null;
  const playback = sdkSource?.isPlaying
    ? sdkSource
    : apiSource?.isPlaying
      ? apiSource
      : sdkSource ?? apiSource;
  const playbackMatches = Boolean(
    playback && selectedSong && trackMatchesSong(selectedSong, playback.track),
  );
  const followActive = followMusic && playbackMatches && lines.length > 0;
  // Posição que manda na linha: a do Spotify acompanhando; a local
  // ("Testar sincronia"/manual) nos demais casos.
  const lyricPosition = followActive && playback
    ? playback.progressMs / 1000
    : position;
  const rawLineIndex = lineIndexAt(lines, lyricPosition, syncScale, syncOffset, lyricLead);
  const beforeFirstLine = lines.length > 0 && rawLineIndex < 0;
  const lineIndex = Math.max(0, rawLineIndex);
  const duration = selectedSong?.duration_seconds
    ?? (lines.length ? lines[lines.length - 1].start_seconds + 4 : 0);

  const activePlaylist = useMemo(
    () => savedPlaylists.find((item) => item.active) ?? savedPlaylists[0] ?? null,
    [savedPlaylists],
  );
  const playlist = useMemo(() => {
    if (!activePlaylist) return [];
    const byId = new Map(songs.map((song) => [song.id, song]));
    return orderPlaylistSongs(
      activePlaylist.song_ids
        .map((id) => byId.get(id))
        .filter((song): song is Song => Boolean(song)),
    );
  }, [activePlaylist, songs]);
  const filteredPlaylist = useMemo(() => {
    const query = normalizeName(playlistQuery);
    if (!query) return playlist;
    return playlist.filter((song) => (
      normalizeName(`${song.title} ${song.artist}`).includes(query)
    ));
  }, [playlist, playlistQuery]);
  // Ao importar do Spotify, o louvor novo aparece no card ao lado sem o
  // operador precisar rolar: limpa o filtro, abre a playlist e rola só a
  // lista interna até a linha importada (a página não pula).
  useEffect(() => {
    if (!importedSong) return;
    setPlaylistQuery("");
    setLouvorSections((sections) => ({ ...sections, biblioteca: true }));
    const frame = window.requestAnimationFrame(() => {
      const row = document.querySelector<HTMLElement>(
        `[data-playlist-song-id="${importedSong.id}"]`,
      );
      const list = row?.closest<HTMLElement>(".song-list");
      if (row && list) {
        list.scrollTo({
          top: row.offsetTop - list.clientHeight + row.offsetHeight + 8,
          behavior: "smooth",
        });
      }
    });
    return () => window.cancelAnimationFrame(frame);
  }, [importedSong]);

  const playingSong = playback
    ? playlist.find((song) => trackMatchesSong(song, playback.track)) ?? null
    : null;
  // Anterior/Próxima partem do louvor atual: o projetado (inclusive um
  // manual aguardando o operador, com a faixa anterior pausada no player),
  // senão o que está tocando, senão o selecionado.
  const projectedIndex = projectedSongId === null
    ? -1
    : playlist.findIndex((song) => song.id === projectedSongId);
  const currentPlaylistIndex = projectedIndex >= 0
    ? projectedIndex
    : playingSong
      ? playlist.indexOf(playingSong)
      : selectedSong
        ? playlist.findIndex((song) => song.id === selectedSong.id)
        : -1;

  // Estado do botão Projetar louvor: vermelho somente quando o louvor
  // SELECIONADO é o que está ao vivo no datashow (letra, sem tela preta).
  // projectedSongId é a fonte principal; o casamento por título+artista
  // cobre a projeção restaurada do backend ao abrir o operador.
  const selectedSongIsLive = Boolean(
    selectedSong
    && live.mode === "lyrics"
    && !live.blackout
    && (projectedSongId === selectedSong.id
      || (projectedSongId === null
        && live.title === selectedSong.title
        && (live.subtitle ?? "") === (selectedSong.artist ?? ""))),
  );

  const showError = useCallback((error: unknown) => {
    setNotice(error instanceof Error ? error.message : "Algo não deu certo. Tente novamente.");
  }, []);

  const publishLive = useCallback(async (state: ProjectionState) => {
    if (state.mode !== "lyrics") setProjectedSongId(null);
    setLive(state);
    try {
      const saved = await api.updateProjection(state);
      setLive({ ...defaultProjection, ...saved });
      setOnline(true);
    } catch (error) {
      setOnline(false);
      showError(error);
    }
  }, [showError]);

  const songProjection = useCallback((
    song: Song, index: number, intro = false, onlyBackground = backgroundOnly,
  ): ProjectionState => {
    const songLines = primaryLyric(song)?.lines ?? [];
    // Sem letra (nenhuma linha) ou "Só fundo" ligado: datashow mostra
    // SOMENTE o fundo animado das letras — sem linha e sem título/artista
    // no rodapé. Letra sem sincronia tem linhas e projeta normalmente.
    const backgroundOnlyState = onlyBackground || songLines.length === 0;
    return {
      ...defaultProjection, mode: "lyrics", title: song.title, subtitle: song.artist,
      reference: song.artist ? `${song.title} — ${song.artist}` : song.title,
      // Título e artista só no primeiro slide (introdução ou primeira
      // linha), no rodapé; do segundo slide em diante, só a letra.
      footer: !backgroundOnlyState && (intro || index === 0)
        ? (song.artist ? `${song.title} — ${song.artist}` : song.title)
        : "",
      // Introdução instrumental: primeira linha indicada como próxima,
      // sem linha cantada antes da hora (título/artista vão no rodapé).
      current_line: backgroundOnlyState || intro
        ? ""
        : songLines[index]?.text ?? "",
      next_line: backgroundOnlyState
        ? ""
        : intro
          ? (songLines[0] ? `♪ ${songLines[0].text}` : "")
          : songLines[index + 1]?.text ?? "",
      background: settings.backgrounds.lyrics, veil: settings.veil,
      align: settings.align, font_scale: settings.fontScale, blackout: false,
      bg_speed: settings.backgroundSpeed, bg_intensity: settings.backgroundIntensity,
    };
  }, [settings, backgroundOnly]);

  const bibleProjection = useCallback((value: BiblePassage): ProjectionState => ({
    ...defaultProjection, mode: "bible", reference: `${value.reference} (${value.version_name})`,
    body: value.text, attribution: value.attribution,
    background: settings.backgrounds.bible, veil: settings.veil,
    align: settings.align, font_scale: settings.fontScale, blackout: false,
    bg_speed: settings.backgroundSpeed, bg_intensity: settings.backgroundIntensity,
  }), [settings]);

  useEffect(() => {
    let socket: WebSocket | null = null;
    let reconnect: number | undefined;
    let closed = false;
    const connect = () => {
      socket = new WebSocket(api.websocketUrl());
      socket.onmessage = (event) => {
        try {
          const message = JSON.parse(event.data) as { state?: ProjectionState };
          if (message.state) setLive({ ...defaultProjection, ...message.state });
        } catch { /* ignora */ }
      };
      socket.onclose = () => { if (!closed) reconnect = window.setTimeout(connect, 1500); };
    };
    connect();
    (async () => {
      try {
        await api.health();
        const [remoteSongs, remotePlaylists, remoteQueue, remoteSettings,
          remoteMedia, catalog, projection] =
          await Promise.all([
            api.songs(), api.playlists(), api.queue(), api.settings(),
            api.media(), api.bibleCatalog(), api.projection(),
          ]);
        api.apibibleStatus().then(setApiBible).catch(() => undefined);
        setSongs(remoteSongs);
        setSavedPlaylists(remotePlaylists);
        const active = remotePlaylists.find((item) => item.active)
          ?? remotePlaylists[0];
        setRenamePlaylistName(active?.name ?? "");
        setSelectedSongId(active?.song_ids[0] ?? remoteSongs[0]?.id ?? null);
        setQueue(remoteQueue);
        setMedia(remoteMedia);
        setBibleCatalog(catalog);
        const saved = remoteSettings.app_settings as Partial<AppSettings> | undefined;
        const merged = {
          ...defaultSettings, ...(saved ?? {}),
          backgrounds: {
            slide: normalizeBackgroundId(saved?.backgrounds?.slide ?? defaultSettings.backgrounds.slide),
            lyrics: normalizeBackgroundId(saved?.backgrounds?.lyrics ?? defaultSettings.backgrounds.lyrics),
            bible: normalizeBackgroundId(saved?.backgrounds?.bible ?? defaultSettings.backgrounds.bible),
          },
          backgroundSpeed: clampBackgroundMotion(saved?.backgroundSpeed, 0.8, 0, 2),
          backgroundIntensity: clampBackgroundMotion(saved?.backgroundIntensity, 1, 0.2, 1.6),
          // Banco existente sem a chave nasce com o padrão 0,5s; um 0
          // salvo pelo operador é respeitado (não volta ao padrão).
          lyricLeadSeconds: clampLyricLead(saved?.lyricLeadSeconds),
        };
        setSettings(merged);
        settingsLoadedRef.current = true;
        setPreview(slideToProjection(slideFromSettings(merged), merged));
        setLive({ ...defaultProjection, ...projection });
        setOnline(true);
      } catch (error) {
        setOnline(false);
        showError(error);
      }
    })();
    return () => { closed = true; window.clearTimeout(reconnect); socket?.close(); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (!settingsLoadedRef.current) return;
    setSettingsStatus("Alterações pendentes…");
    const timer = window.setTimeout(() => {
      api.saveSetting("app_settings", settings)
        .then(() => setSettingsStatus("Salvo automaticamente"))
        .catch((error) => { setSettingsStatus("Erro ao salvar"); showError(error); });
    }, 600);
    return () => window.clearTimeout(timer);
  }, [settings, showError]);

  useEffect(() => {
    setSyncLines(lines.map((line) => ({ start_seconds: line.start_seconds, text: line.text })));
    setSyncUndo([]);
    setMarkIndex(0);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [lyric?.id]);

  useEffect(() => {
    if (!playing) return;
    const timer = window.setInterval(() => {
      setPosition((value) => {
        const next = value + 0.25;
        if (duration && next >= duration) { setPlaying(false); return duration; }
        return next;
      });
    }, 250);
    return () => window.clearInterval(timer);
  }, [playing, duration]);

  // Propaga a linha atual para Prévia e Ao vivo (e, pelo WebSocket, para a
  // rota /projecao) somente quando a linha muda — nunca a cada tick.
  const lastLiveLineRef = useRef("");
  useEffect(() => {
    if (!selectedSong) return;
    const state = songProjection(selectedSong, lineIndex, beforeFirstLine);
    setPreview((current) => (
      current.mode === "lyrics" && current.title === selectedSong.title
        ? state
        : current
    ));
    const liveIsThisSong = projectedSongId === selectedSong.id
      || (projectedSongId === null && live.title === selectedSong.title);
    const lineKey = `${selectedSong.id}|${backgroundOnly}|${state.current_line}|${state.next_line}|${state.footer}`;
    if (
      live.mode === "lyrics" && liveIsThisSong && !live.blackout
      && lastLiveLineRef.current !== lineKey
    ) {
      lastLiveLineRef.current = lineKey;
      void publishLive(state);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [lineIndex, beforeFirstLine, backgroundOnly, selectedSong?.id, projectedSongId, live.mode, live.title]);

  const loadSpotify = useCallback(async () => {
    try {
      const status = await api.spotifyStatus();
      setSpotify(status);
      setClientId(status.client_id);
    } catch { /* backend offline: a aba mostra o estado vazio */ }
  }, []);

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const result = params.get("spotify");
    if (result) {
      setTab("config");
      if (result === "conectado") {
        setNotice(
          "Spotify conectado. Na aba Louvor, toque em “Ativar player "
          + "CultoNaTela” para tocar neste navegador.",
        );
      }
      else setNotice(params.get("motivo") || "A conexão com o Spotify não foi concluída.");
      window.history.replaceState(null, "", window.location.pathname);
    }
    void loadSpotify();
  }, [loadSpotify]);

  const changeTab = async (next: Tab) => {
    if (editorFlushRef.current) await editorFlushRef.current();
    setTab(next);
    panelRef.current?.scrollTo({ top: 0 });
    if (next === "config" || next === "louvor") void loadSpotify();
  };

  const saveClientId = async (): Promise<boolean> => {
    try {
      const status = await api.saveSpotifyClientId(clientId.trim());
      setSpotify(status);
      setClientId(status.client_id);
      setNotice("Client ID salvo neste computador.");
      return true;
    } catch (error) { showError(error); return false; }
  };

  const connectSpotify = async () => {
    setSpotifyBusy(true);
    try {
      if (clientId.trim() !== (spotify?.client_id ?? "") && !(await saveClientId())) return;
      const { authorize_url: url } = await api.spotifyConnect();
      window.location.assign(url);
    } catch (error) { showError(error); setSpotifyBusy(false); }
  };

  const testSpotifyLibrary = async () => {
    setSpotifyBusy(true);
    try {
      const summary = await api.spotifyLibrary();
      setSpotifyLibrary(summary);
      setSpotify(summary.status);
      setNotice("Biblioteca do Spotify atualizada.");
    } catch (error) {
      showError(error);
      void loadSpotify();
    } finally { setSpotifyBusy(false); }
  };

  // O poll de 5s da aba Louvor já traz player + dispositivos juntos, então a
  // lista se atualiza sozinha (o Mac aparece assim que o Spotify dele fica
  // ativo). Sem escolha manual, a seleção segue a preferência: computador
  // primeiro, em vez de cair numa caixa de som sempre online.
  const refreshSpotifyPlayer = useCallback(async (): Promise<SpotifyPlayer | null> => {
    try {
      const state = await api.spotifyPlayer();
      setSpotifyPlayer(state);
      setDevicesCheckedAt(new Date());
      setSpotifyDeviceId((current) => {
        const datashowId = datashowDeviceIdRef.current;
        const known = (id: string) => id === datashowId
          || state.devices.some((device) => device.id === id);
        if (spotifyDeviceManualRef.current && current && known(current)) {
          return current;
        }
        if (spotifyDeviceManualRef.current) spotifyDeviceManualRef.current = false;
        // Player CultoNaTela ativo é o padrão; depois, a preferência da API
        // (computador antes de caixa de som).
        if (datashowId) return datashowId;
        return state.preferred_device_id || preferredDeviceId(state.devices);
      });
      return state;
    } catch {
      /* desconectado ou sem rede: a seção mostra o aviso */
      return null;
    }
  }, []);

  const searchSpotifyDevices = async () => {
    setDevicesSearching(true);
    try {
      const state = await refreshSpotifyPlayer();
      if (!state) {
        setNotice("Não foi possível procurar dispositivos agora. Confira a conexão e tente de novo.");
      } else if (datashowDeviceIdRef.current) {
        setNotice("Dispositivos atualizados: o player CultoNaTela está ativo neste navegador.");
      } else if (!state.devices.length) {
        setNotice("Nenhum dispositivo encontrado. Abra o Spotify no Mac, toque algo por alguns segundos e procure de novo.");
      } else if (state.devices.some(isComputerOrPhone)) {
        setNotice("Dispositivos atualizados: computador/celular encontrado na lista.");
      } else {
        setNotice("Dispositivos atualizados, mas ainda sem computador/celular — veja o aviso na seção Spotify.");
      }
    } finally {
      setDevicesSearching(false);
    }
  };

  const chooseSpotifyDevice = (deviceId: string) => {
    spotifyDeviceManualRef.current = true;
    setSpotifyDeviceId(deviceId);
  };

  const stopDatashowPlayer = useCallback((message?: string) => {
    sdkPlayerRef.current?.disconnect();
    sdkPlayerRef.current = null;
    datashowDeviceIdRef.current = "";
    setSdkPlayback(null);
    setDatashowPlayer((current) => ({
      status: message ? "error" : "off",
      deviceId: "",
      error: message ?? "",
    }));
    setSpotifyDeviceId((current) => {
      if (current && current === datashowPlayer.deviceId) {
        spotifyDeviceManualRef.current = false;
        return "";
      }
      return current;
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [datashowPlayer.deviceId]);

  // Ativa o player oficial do Spotify nesta aba (dispositivo "CultoNaTela").
  // Precisa do clique do operador (autoplay/activateElement) e de Premium.
  const activateDatashowPlayer = async () => {
    if (datashowPlayer.status === "loading" || datashowPlayer.status === "ready") return;
    setDatashowPlayer({ status: "loading", deviceId: "", error: "" });
    try {
      const sdk = await loadSpotifySdk();
      const player = new sdk.Player({
        name: "CultoNaTela",
        volume: 0.8,
        getOAuthToken: (callback) => {
          api.spotifyPlayerToken()
            .then((result) => callback(result.access_token))
            .catch((error: unknown) => {
              const message = error instanceof Error
                ? error.message
                : "Não foi possível autorizar o player neste navegador.";
              setDatashowPlayer({ status: "error", deviceId: "", error: message });
              setNotice(message);
              void loadSpotify();
            });
        },
      });
      sdkPlayerRef.current = player;
      const fail = (message: string) => {
        datashowDeviceIdRef.current = "";
        setSdkPlayback(null);
        setDatashowPlayer({ status: "error", deviceId: "", error: message });
        setNotice(message);
      };
      player.addListener("ready", ({ device_id: deviceId }: { device_id: string }) => {
        datashowDeviceIdRef.current = deviceId;
        setDatashowPlayer({ status: "ready", deviceId, error: "" });
        // Vira o selecionado por padrão, sem travar escolha manual posterior.
        spotifyDeviceManualRef.current = false;
        setSpotifyDeviceId(deviceId);
        setNotice(
          "Player CultoNaTela ativo neste navegador e já selecionado: "
          + "pesquise um louvor e toque em Tocar.",
        );
      });
      player.addListener("not_ready", () => {
        const goneId = datashowDeviceIdRef.current;
        setSpotifyDeviceId((current) => {
          if (current === goneId) {
            spotifyDeviceManualRef.current = false;
            return "";
          }
          return current;
        });
        fail(
          "O player CultoNaTela ficou indisponível neste navegador. "
          + "Toque em “Ativar player CultoNaTela” para tentar de novo ou "
          + "escolha um dispositivo externo.",
        );
        void refreshSpotifyPlayer();
      });
      player.addListener(
        "player_state_changed",
        (state: SdkPlaybackState | null) => {
          if (!state?.track_window?.current_track) {
            setSdkPlayback(null);
            return;
          }
          setSdkPlayback({
            track: sdkTrackOut(state.track_window.current_track),
            isPlaying: !state.paused,
            progressMs: state.position,
          });
        },
      );
      player.addListener("initialization_error", (error: SdkError) => {
        fail(
          "Este navegador não conseguiu iniciar o player do Spotify "
          + "(ele exige DRM/Widevine). Use Chrome ou Edge atualizados, "
          + `ou toque em um dispositivo externo. (${error.message})`,
        );
      });
      player.addListener("authentication_error", () => {
        fail(
          "A autorização do player expirou ou foi recusada. Reconecte o "
          + "Spotify na aba Configurações e ative o player de novo.",
        );
        void loadSpotify();
      });
      player.addListener("account_error", () => {
        fail(
          "O player neste navegador exige conta Spotify Premium. Confira "
          + "o plano da conta conectada ou toque em um dispositivo externo.",
        );
      });
      player.addListener("playback_error", (error: SdkError) => {
        setNotice(
          "O Spotify não conseguiu tocar esta faixa neste navegador. "
          + `Tente outra faixa ou um dispositivo externo. (${error.message})`,
        );
      });
      // Gesto do usuário: libera o áudio do elemento do SDK quando possível.
      try { await player.activateElement?.(); } catch { /* segue sem */ }
      const connected = await player.connect();
      if (!connected) {
        fail(
          "Não foi possível conectar o player CultoNaTela. Confira se a conta "
          + "é Premium, use Chrome ou Edge e tente de novo.",
        );
      }
    } catch (error) {
      const message = error instanceof Error
        ? error.message
        : "Não foi possível ativar o player neste navegador.";
      setDatashowPlayer({ status: "error", deviceId: "", error: message });
      setNotice(message);
    }
  };

  // Encerra o player ao fechar/recarregar a página do operador.
  useEffect(() => {
    const onPageHide = () => sdkPlayerRef.current?.disconnect();
    window.addEventListener("pagehide", onPageHide);
    return () => {
      window.removeEventListener("pagehide", onPageHide);
      sdkPlayerRef.current?.disconnect();
    };
  }, []);

  // Progresso local do SDK entre eventos (o transporte usa o SDK como fonte
  // de verdade quando ele está tocando, sem brigar com o polling da API).
  useEffect(() => {
    if (!sdkPlayback?.isPlaying) return;
    const timer = window.setInterval(() => {
      setSdkPlayback((state) => (state ? {
        ...state,
        progressMs: Math.min(
          state.progressMs + 250,
          state.track.duration_ms || state.progressMs + 250,
        ),
      } : state));
    }, 250);
    return () => window.clearInterval(timer);
  }, [sdkPlayback?.isPlaying, sdkPlayback?.track.id]);

  // Polling do player na aba Louvor e também fora dela enquanto houver um
  // louvor projetado, para a letra acompanhar em dispositivo externo.
  useEffect(() => {
    if (!spotify?.connected) return;
    // Com a reprodução sequencial ligada, o fim da faixa precisa ser
    // percebido mesmo fora da aba Louvor; desligada e sem louvor projetado,
    // não há por que consultar a API.
    if (tab !== "louvor" && projectedSongId === null && !playSequential) return;
    void refreshSpotifyPlayer();
    const timer = window.setInterval(() => { void refreshSpotifyPlayer(); }, 5000);
    return () => window.clearInterval(timer);
  }, [tab, spotify?.connected, projectedSongId, playSequential, refreshSpotifyPlayer]);

  useEffect(() => {
    if (!spotifyPlayer?.is_playing) return;
    const timer = window.setInterval(() => {
      setSpotifyPlayer((state) => (state?.track ? {
        ...state,
        progress_ms: Math.min(state.progress_ms + 250, state.track.duration_ms || state.progress_ms + 250),
      } : state));
    }, 250);
    return () => window.clearInterval(timer);
  }, [spotifyPlayer?.is_playing, spotifyPlayer?.track?.id]);

  // Faixa trocou para outra sem correspondência com o louvor projetado:
  // o acompanhamento para (a linha congela) e o operador é avisado, sem a
  // projeção trocar sozinha.
  const mismatchNoticeRef = useRef("");
  useEffect(() => {
    if (!playback || projectedSongId === null) return;
    const projected = songs.find((song) => song.id === projectedSongId);
    if (!projected || trackMatchesSong(projected, playback.track)) return;
    const key = `${projectedSongId}:${playback.track.id}`;
    if (mismatchNoticeRef.current === key) return;
    mismatchNoticeRef.current = key;
    setNotice(
      `A música tocando agora é “${playback.track.title}”, diferente do `
      + `louvor projetado (“${projected.title}”). O acompanhamento parou; `
      + "selecione/importe o louvor correspondente para acompanhar.",
    );
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [playback?.track.id, projectedSongId]);

  const spotifyAction = async (action: () => Promise<unknown>, message?: string) => {
    setSpotifySectionBusy(true);
    try {
      await action();
      if (message) setNotice(message);
      window.setTimeout(() => { void refreshSpotifyPlayer(); }, 700);
    } catch (error) { showError(error); }
    finally { setSpotifySectionBusy(false); }
  };

  const searchSpotify = async (event: FormEvent) => {
    event.preventDefault();
    const query = spotifyQuery.trim();
    if (!query) return;
    setSpotifySectionBusy(true);
    try {
      const page = await api.spotifySearch(query);
      setSpotifyResults(page.items);
      setSpotifyBrowse(null);
      setSpotifyPlaylists(null);
      if (!page.items.length) setNotice("Nenhuma faixa encontrada no Spotify para essa busca.");
    } catch (error) { showError(error); }
    finally { setSpotifySectionBusy(false); }
  };

  const openSpotifyPlaylists = async () => {
    setSpotifySectionBusy(true);
    try {
      const page = await api.spotifyPlaylists();
      setSpotifyPlaylists(page.items);
      setSpotifyResults(null);
      setSpotifyBrowse(null);
    } catch (error) { showError(error); }
    finally { setSpotifySectionBusy(false); }
  };

  const openSpotifyPlaylist = async (playlist: SpotifyPlaylist) => {
    setSpotifySectionBusy(true);
    try {
      const page = await api.spotifyPlaylistItems(playlist.id);
      setSpotifyBrowse({
        title: playlist.name, tracks: page.items, total: page.total,
        offset: page.offset + page.items.length, hasNext: page.has_next,
        playlistId: playlist.id,
      });
      setSpotifyPlaylists(null);
      setSpotifyResults(null);
    } catch (error) { showError(error); }
    finally { setSpotifySectionBusy(false); }
  };

  const openSpotifyLiked = async () => {
    setSpotifySectionBusy(true);
    try {
      const page = await api.spotifyLikedTracks();
      setSpotifyBrowse({
        title: "Músicas curtidas", tracks: page.items, total: page.total,
        offset: page.offset + page.items.length, hasNext: page.has_next,
        playlistId: null,
      });
      setSpotifyPlaylists(null);
      setSpotifyResults(null);
    } catch (error) { showError(error); }
    finally { setSpotifySectionBusy(false); }
  };

  const loadMoreSpotifyBrowse = async () => {
    if (!spotifyBrowse) return;
    setSpotifySectionBusy(true);
    try {
      const page = spotifyBrowse.playlistId
        ? await api.spotifyPlaylistItems(spotifyBrowse.playlistId, spotifyBrowse.offset)
        : await api.spotifyLikedTracks(spotifyBrowse.offset);
      setSpotifyBrowse({
        ...spotifyBrowse,
        tracks: [...spotifyBrowse.tracks, ...page.items],
        offset: spotifyBrowse.offset + page.items.length,
        hasNext: page.has_next,
      });
    } catch (error) { showError(error); }
    finally { setSpotifySectionBusy(false); }
  };

  const playSpotifyTrack = (track: SpotifyTrack) => {
    // Faixa que já é louvor da playlist toca PELA playlist: selecionar,
    // projetar e acompanhar o novo louvor. Tocar avulso aqui deixava o
    // selecionado/projetado no louvor anterior e o karaokê não passava.
    const song = playlist.find((item) => trackMatchesSong(item, track));
    if (song) {
      void playPlaylistSong(song, { project: true });
      return Promise.resolve();
    }
    playSessionRef.current += 1;
    suppressEndRef.current = "";
    return spotifyAction(
      () => api.spotifyPlay(track.uri, spotifyDeviceId || undefined),
      `Tocando “${track.title}” no Spotify.`,
    );
  };

  const useSpotifyTrackInLouvor = async (track: SpotifyTrack) => {
    setSpotifySectionBusy(true);
    try {
      const song = await api.spotifyImport(track);
      setSongs((items) => (
        items.some((item) => item.id === song.id)
          ? items.map((item) => (item.id === song.id ? song : item))
          : [...items, song]
      ));
      setSavedPlaylists(await api.playlists());
      setSelectedSongId(song.id);
      setPosition(0);
      setPlaying(false);
      setPreview(songProjection(song, 0, false, false));
      setSearchForm({ title: song.title, artist: song.artist, duration: "" });
      setImportedSong(song);
      openLetraSection();
      setNotice(song.already_in_playlist
        ? `“${song.title}” já está nesta playlist (posição ${song.position}). `
          + "Selecionei o louvor; a sequência não mudou."
        : `“${song.title}” entrou no fim desta playlist (posição ${song.position}). `
          + "Agora busque a letra (LRC) e ajuste a sincronia — a letra vem "
          + "da biblioteca local/LRCLIB, não do Spotify.");
    } catch (error) { showError(error); }
    finally { setSpotifySectionBusy(false); }
  };

  const autoMatchImported = async () => {
    if (!importedSong) return;
    setSpotifySectionBusy(true);
    try {
      const result = await api.autoMatch(importedSong.id, {
        title: importedSong.title, artist: importedSong.artist,
        album: importedSong.album, duration_seconds: importedSong.duration_seconds,
      });
      setCandidates(result.candidates);
      if (result.applied && result.song) {
        setSongs((items) => items.map((song) => (song.id === result.song?.id ? result.song : song)));
        setImportedSong(result.song);
        setPreview(songProjection(result.song, 0, false, false));
        setNotice("Letra aplicada automaticamente (confiança de 85% ou mais).");
      } else {
        setNotice("Nenhuma candidata atingiu 85%; escolha uma na lista de letras abaixo.");
      }
    } catch (error) { showError(error); }
    finally { setSpotifySectionBusy(false); }
  };

  const renderSpotifyTrack = (track: SpotifyTrack) => (
    <li key={track.id} className="spotify-track">
      {track.image_url
        ? <img src={track.image_url} alt="" loading="lazy" />
        : <span className="spotify-cover-empty" aria-hidden="true">♪</span>}
      <div className="spotify-track-info">
        <strong>{track.title}</strong>
        <small>
          {track.artists || "Artista não informado"}
          {track.album ? ` · ${track.album}` : ""}
          {track.duration_seconds ? ` · ${formatTime(track.duration_seconds)}` : ""}
          {!track.is_playable ? " · indisponível" : ""}
        </small>
      </div>
      <div className="row wrap">
        <button className="button small" disabled={spotifySectionBusy || !track.is_playable}
          onClick={() => void playSpotifyTrack(track)}>Tocar</button>
        <button className="button secondary small" disabled={spotifySectionBusy}
          onClick={() => void useSpotifyTrackInLouvor(track)}>Usar no louvor</button>
      </div>
    </li>
  );

  const refreshQueue = async () => setQueue(await api.queue());
  const upsertQueueItem = useCallback((item: QueueItem) => {
    setQueue((items) => {
      const exists = items.some((value) => value.id === item.id);
      const next = exists ? items.map((value) => (value.id === item.id ? item : value)) : [...items, item];
      return next.sort((a, b) => a.position - b.position);
    });
  }, []);

  const queuePreviewState = (item: QueueItem): ProjectionState | null => {
    if (item.kind === "slide") return slideToProjection(parseSlide(item, settings), settings);
    if (item.kind === "song") {
      const song = songs.find((value) => value.id === item.song_id);
      return song ? songProjection(song, 0, false, false) : null;
    }
    const saved = item.payload.passage as BiblePassage | undefined;
    return saved ? bibleProjection(saved) : null;
  };

  const previewQueueItem = (item: QueueItem) => {
    const state = queuePreviewState(item);
    if (state) setPreview(state);
    if (item.kind === "song" && item.song_id) {
      setSelectedSongId(item.song_id);
      setPosition(0);
      setPlaying(false);
    }
  };

  const projectQueueItem = async (item: QueueItem) => {
    previewQueueItem(item);
    const state = queuePreviewState(item);
    if (state && item.kind === "song" && item.song_id) {
      setProjectedSongId(item.song_id);
      setFollowMusic(true);
    }
    if (state) await publishLive(state);
  };

  const openNewSlide = (preset: string) => {
    const base = slideFromSettings(settings);
    const presets: Record<string, SlideData> = {
      branco: { ...base, eyebrow: "", title: "", subtitle: "", body: "", footer: "" },
      avisos: { ...base, eyebrow: "Avisos", title: "Avisos", subtitle: "", body: "", footer: "" },
      dizimos: {
        ...base, eyebrow: "Generosidade", title: "Dízimos e ofertas",
        subtitle: "Obrigado por semear nesta casa", body: "", footer: "",
      },
      encerramento: {
        ...base, eyebrow: "Até logo", title: "Que Deus abençoe sua semana",
        subtitle: "Obrigado pela presença", body: "", footer: "",
      },
      copia: base,
    };
    setEditor({ itemId: null, draft: presets[preset] ?? base });
  };

  const projectSong = async () => {
    if (!selectedSong) return;
    // Projetar religa o acompanhamento e sai do "Só fundo": se a faixa
    // tocando é este louvor, a linha já entra na posição certa da música.
    setFollowMusic(true);
    setBackgroundOnly(false);
    setProjectedSongId(selectedSong.id);
    const state = songProjection(
      selectedSong, lineIndex, playbackMatches && beforeFirstLine, false,
    );
    setPreview(state);
    lastLiveLineRef.current = `${selectedSong.id}|${state.current_line}|${state.next_line}|${state.footer}`;
    await publishLive(state);
    if (playback && !playbackMatches) {
      setNotice(
        "A música tocando é outra; selecione/importe o louvor "
        + "correspondente para a letra acompanhar automaticamente.",
      );
    }
  };

  // "Só fundo": deixa só o fundo animado no datashow sem parar a música
  // (instrumental/oração). Clicar de novo ou em "Projetar louvor" volta
  // à letra. Trocar de louvor também sai do só fundo.
  const toggleBackgroundOnly = async () => {
    if (!selectedSong) return;
    if (backgroundOnly) { await projectSong(); return; }
    setBackgroundOnly(true);
    setProjectedSongId(selectedSong.id);
    const state = songProjection(selectedSong, lineIndex, false, true);
    setPreview(state);
    lastLiveLineRef.current = `${selectedSong.id}|true|${state.current_line}|${state.next_line}|${state.footer}`;
    await publishLive(state);
    setNotice(
      "Só o fundo animado no datashow. A música continua; "
      + "“Projetar louvor” volta à letra.",
    );
  };

  // Linha anterior/próxima é comando manual: desliga o acompanhamento até
  // o operador religar no interruptor ou projetar o louvor de novo.
  const seekLine = (index: number) => {
    const clamped = Math.max(0, Math.min(index, Math.max(lines.length - 1, 0)));
    setFollowMusic(false);
    setPlaying(false);
    setPosition(
      lines[clamped]
        ? effectiveLineStart(lines[clamped], syncScale, syncOffset, lyricLead)
        : 0,
    );
  };

  const selectPlaylistSong = useCallback((song: Song) => {
    setBackgroundOnly(false);
    setSelectedSongId(song.id);
    setPosition(0);
    setPlaying(false);
    setPreview(songProjection(song, 0, false, false));
    setSearchForm({ title: song.title, artist: song.artist, duration: "" });
  }, [songProjection]);

  const projectPlaylistSong = useCallback(async (song: Song) => {
    setFollowMusic(true);
    setBackgroundOnly(false);
    setProjectedSongId(song.id);
    const state = songProjection(
      song, 0, Boolean(primaryLyric(song)?.lines.length), false,
    );
    setPreview(state);
    lastLiveLineRef.current = `${song.id}|${state.current_line}|${state.next_line}|${state.footer}`;
    await publishLive(state);
  }, [publishLive, songProjection]);

  const pauseCurrentPlayback = useCallback(async () => {
    if (sdkPlayback?.track && sdkPlayerRef.current) {
      await sdkPlayerRef.current.pause();
    } else if (spotifyPlayer?.is_playing) {
      await api.spotifyPause(transportDeviceId || undefined);
    }
  }, [sdkPlayback?.track, spotifyPlayer?.is_playing, transportDeviceId]);

  // Toca um louvor da playlist no dispositivo escolhido. Se um louvor já
  // está projetado, o novo entra projetado e acompanhando; senão, só a
  // prévia muda (não rouba o datashow de um slide/versículo).
  const playPlaylistSong = useCallback(async (
    song: Song,
    options: { project?: boolean; announce?: string; positionMs?: number } = {},
  ) => {
    selectPlaylistSong(song);
    // Trocar de louvor tocando (Próxima/Anterior, dois cliques, Tocar,
    // avanço sequencial) religa o acompanhamento ao novo louvor, mesmo
    // se o operador tinha entrado em modo manual no anterior.
    setFollowMusic(true);
    const shouldProject = options.project
      ?? (projectedSongId !== null || followMusic || live.mode === "lyrics");
    if (shouldProject) {
      // A troca foi comandada pela playlist: não avisar "música é outra"
      // enquanto a faixa antiga ainda aparece no player.
      if (playback && !trackMatchesSong(song, playback.track)) {
        mismatchNoticeRef.current = `${song.id}:${playback.track.id}`;
      }
      await projectPlaylistSong(song);
    }
    if (!song.external_id) {
      try { await pauseCurrentPlayback(); } catch { /* segue o aviso */ }
      setNotice(
        `“${song.title}” está selecionado${shouldProject ? " e projetado" : ""}, `
        + "mas não tem áudio do Spotify (cadastro manual). "
        + (primaryLyric(song)?.lines.length
          ? "A letra fica na tela aguardando você"
          : "Só o fundo animado fica na tela aguardando você")
        + " — avance com Próxima quando quiser.",
      );
      return;
    }
    if (!spotify?.connected) {
      setNotice(
        `“${song.title}” selecionado na playlist. Conecte o Spotify em `
        + "Configurações para tocar.",
      );
      return;
    }
    if (!datashowReady && !spotifyDeviceId) {
      setNotice(
        `“${song.title}” selecionado na playlist. Ative o player CultoNaTela `
        + "ou escolha um dispositivo para tocar.",
      );
      return;
    }
    playSessionRef.current += 1;
    suppressEndRef.current = "";
    setSpotifySectionBusy(true);
    try {
      await api.spotifyPlay(
        `spotify:track:${song.external_id}`,
        spotifyDeviceId || undefined,
        options.positionMs,
      );
      setNotice(options.announce
        ?? `Tocando “${song.title}” (${song.position} de ${playlist.length} na playlist).`);
      window.setTimeout(() => { void refreshSpotifyPlayer(); }, 700);
    } catch (error) { showError(error); }
    finally { setSpotifySectionBusy(false); }
  }, [
    datashowReady, followMusic, live.mode, pauseCurrentPlayback, playback,
    playlist.length, projectPlaylistSong,
    projectedSongId, refreshSpotifyPlayer, selectPlaylistSong, showError,
    spotify?.connected, spotifyDeviceId,
  ]);

  // Anterior/Próxima são da playlist da plataforma, nunca da fila do
  // Spotify. Com dispositivo pronto, já toca; sem, apenas seleciona.
  const stepPlaylist = useCallback((direction: 1 | -1) => {
    if (!playlist.length) return;
    const index = currentPlaylistIndex >= 0 ? currentPlaylistIndex : 0;
    let target = index + direction;
    if (target < 0) {
      setNotice("Este já é o primeiro louvor da playlist.");
      return;
    }
    if (target >= playlist.length) {
      if (repeatPlaylist) target = 0;
      else {
        setNotice("Fim da playlist: este já é o último louvor.");
        return;
      }
    }
    void playPlaylistSong(playlist[target]);
  }, [currentPlaylistIndex, playPlaylistSong, playlist, repeatPlaylist]);

  // Adoção da faixa tocando: se a reprodução muda para outro louvor da
  // playlist por qualquer caminho (busca do Spotify, aplicativo externo,
  // avanço sequencial, repetir), o acompanhamento religa nesse louvor —
  // selecionar, projetar e seguir a letra. Só uma vez por faixa: selecionar
  // outro louvor na mão, com a mesma faixa tocando, não é desfeito.
  const adoptedTrackRef = useRef("");
  useEffect(() => {
    if (!playback?.isPlaying || !playback.track.id) return;
    const trackId = playback.track.id;
    if (adoptedTrackRef.current === trackId) return;
    const song = playlist.find((item) => trackMatchesSong(item, playback.track));
    if (!song) { adoptedTrackRef.current = trackId; return; }
    if (selectedSong?.id === song.id && projectedSongId === song.id) {
      adoptedTrackRef.current = trackId;
      return;
    }
    // Sem louvor projetado e com acompanhamento desligado por escolha do
    // operador, não rouba a tela; se ele religar, o efeito adota então.
    if (projectedSongId === null && !followMusic) return;
    adoptedTrackRef.current = trackId;
    selectPlaylistSong(song);
    setFollowMusic(true);
    void projectPlaylistSong(song);
  }, [
    playback?.track.id, playback?.isPlaying, playlist, selectedSong?.id,
    projectedSongId, followMusic, selectPlaylistSong, projectPlaylistSong,
  ]);

  // Vínculo faixa↔louvor: se a música tocando casou por título/artista/
  // duração mas tem id de outra versão, grava esse id no louvor. Assim o
  // próximo play (Próxima, dois cliques, sequencial) usa a versão que o
  // operador realmente toca e o casamento passa a ser pelo id exato.
  const relinkedTrackRef = useRef("");
  useEffect(() => {
    if (!playback?.track.id) return;
    const song = playlist.find(
      (item) => trackMatchKind(item, playback.track) === "metadata",
    );
    if (!song || song.external_id === playback.track.id) return;
    const key = `${song.id}:${playback.track.id}`;
    if (relinkedTrackRef.current === key) return;
    relinkedTrackRef.current = key;
    const trackId = playback.track.id;
    setSongs((items) => items.map(
      (item) => (item.id === song.id ? { ...item, external_id: trackId } : item),
    ));
    void api.updateSong(song.id, { external_id: trackId }).catch(() => {
      // Sem gravar, o casamento por metadados continua acompanhando;
      // tenta de novo na próxima troca de faixa.
      relinkedTrackRef.current = "";
    });
  }, [playback?.track.id, playlist]);

  const refreshPlaylists = useCallback(async () => {
    const items = await api.playlists();
    setSavedPlaylists(items);
    return items;
  }, []);

  // Trocar de playlist NÃO para a música nem troca o datashow: só muda a
  // sequência que Anterior/Próxima e o avanço sequencial vão seguir.
  const switchPlaylist = async (playlistId: number) => {
    if (!playlistId || playlistId === activePlaylist?.id) return;
    setPlaylistBusy(true);
    try {
      await api.activatePlaylist(playlistId);
      const items = await refreshPlaylists();
      const next = items.find((item) => item.id === playlistId);
      setRenamePlaylistName(next?.name ?? "");
      setPlaylistQuery("");
      setNotice(
        `Playlist ativa: “${next?.name ?? ""}”. `
        + "A música e o datashow não foram alterados.",
      );
    } catch (error) { showError(error); }
    finally { setPlaylistBusy(false); }
  };

  const createSavedPlaylist = async () => {
    const name = newPlaylistName.trim();
    if (!name) return;
    setPlaylistBusy(true);
    try {
      const created = await api.createPlaylist(name);
      await api.activatePlaylist(created.id);
      await refreshPlaylists();
      setRenamePlaylistName(created.name);
      setNewPlaylistName("");
      setPlaylistQuery("");
      setNotice(`Playlist “${created.name}” criada e ativa. Adicione louvores pelo Spotify ou da biblioteca.`);
    } catch (error) { showError(error); }
    finally { setPlaylistBusy(false); }
  };

  const renameSavedPlaylist = async () => {
    if (!activePlaylist || !renamePlaylistName.trim()) return;
    setPlaylistBusy(true);
    try {
      await api.renamePlaylist(activePlaylist.id, renamePlaylistName.trim());
      await refreshPlaylists();
      setNotice("Nome da playlist salvo.");
    } catch (error) { showError(error); }
    finally { setPlaylistBusy(false); }
  };

  const duplicateSavedPlaylist = async () => {
    if (!activePlaylist) return;
    setPlaylistBusy(true);
    try {
      const copy = await api.duplicatePlaylist(activePlaylist.id);
      await refreshPlaylists();
      setNotice(`Playlist duplicada como “${copy.name}” (mesma sequência).`);
    } catch (error) { showError(error); }
    finally { setPlaylistBusy(false); }
  };

  const deleteSavedPlaylist = async () => {
    if (!activePlaylist) return;
    if (!window.confirm(
      `Excluir a playlist “${activePlaylist.name}”? `
      + "Os louvores continuam na biblioteca e nas outras playlists.",
    )) return;
    setPlaylistBusy(true);
    try {
      await api.deletePlaylist(activePlaylist.id);
      const items = await refreshPlaylists();
      const next = items.find((item) => item.active) ?? items[0];
      setRenamePlaylistName(next?.name ?? "");
      setNotice("Playlist excluída. Nenhum louvor foi apagado da biblioteca.");
    } catch (error) { showError(error); }
    finally { setPlaylistBusy(false); }
  };

  const addLibrarySongToPlaylist = async () => {
    const songId = Number(librarySongId);
    const targetId = Number(libraryTargetPlaylistId) || activePlaylist?.id;
    if (!songId || !targetId) return;
    setPlaylistBusy(true);
    try {
      const before = savedPlaylists.find((item) => item.id === targetId);
      const updated = await api.addSongToPlaylist(targetId, songId);
      await refreshPlaylists();
      const song = songs.find((item) => item.id === songId);
      setNotice(before?.song_ids.includes(songId)
        ? `“${song?.title ?? "Louvor"}” já está em “${updated.name}”.`
        : `“${song?.title ?? "Louvor"}” entrou no fim de “${updated.name}”.`);
    } catch (error) { showError(error); }
    finally { setPlaylistBusy(false); }
  };

  const removeSongFromActivePlaylist = async (song: Song) => {
    if (!activePlaylist) return;
    if (!window.confirm(
      `Remover “${song.title}” de “${activePlaylist.name}”? `
      + "Ele continua na biblioteca e nas outras playlists.",
    )) return;
    try {
      await api.removeSongFromPlaylist(activePlaylist.id, song.id);
      await refreshPlaylists();
      setNotice(`“${song.title}” saiu de “${activePlaylist.name}” e continua na biblioteca.`);
    } catch (error) { showError(error); }
  };

  const downloadBackup = async () => {
    setBackupBusy(true);
    try {
      const { blob, filename } = await api.downloadBackup();
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = filename;
      link.click();
      URL.revokeObjectURL(url);
      setNotice(
        "Backup baixado. Ele contém a conexão do Spotify e a chave da "
        + "API.Bible: guarde como credencial, fora do computador da igreja.",
      );
    } catch (error) { showError(error); }
    finally { setBackupBusy(false); }
  };

  const inspectRestoreFile = async (file: File | null) => {
    setRestoreFile(file);
    setRestoreManifest(null);
    if (!file) return;
    setBackupBusy(true);
    try {
      const result = await api.inspectBackup(file);
      setRestoreManifest(result.manifest);
    } catch (error) {
      setRestoreFile(null);
      showError(error);
    } finally { setBackupBusy(false); }
  };

  const confirmRestoreBackup = async () => {
    if (!restoreFile || !restoreManifest) return;
    if (!window.confirm(
      "Restaurar este backup? Configurações, slides, playlists, letras e "
      + "conexões atuais serão substituídos. Um backup automático do "
      + "estado atual é gravado antes, em data/backups/.",
    )) return;
    setBackupBusy(true);
    try {
      const result = await api.restoreBackup(restoreFile);
      setNotice(result.message);
      window.setTimeout(() => window.location.reload(), 1200);
    } catch (error) { showError(error); }
    finally { setBackupBusy(false); }
  };

  const applyPlaylistOrder = useCallback(async (ordered: Song[]) => {
    if (!activePlaylist) return;
    const previous = savedPlaylists;
    const ids = ordered.map((song) => song.id);
    setSavedPlaylists((items) => items.map((item) => (
      item.id === activePlaylist.id ? { ...item, song_ids: ids } : item
    )));
    try {
      const updated = await api.reorderPlaylist(activePlaylist.id, ids);
      setSavedPlaylists((items) => items.map((item) => (
        item.id === updated.id ? updated : item
      )));
      setNotice(`Sequência de “${activePlaylist.name}” salva.`);
    } catch (error) {
      setSavedPlaylists(previous);
      showError(error);
    }
  }, [activePlaylist, savedPlaylists, showError]);

  const movePlaylistSong = useCallback((songId: number, direction: 1 | -1) => {
    if (playlistQuery.trim()) return;
    const index = playlist.findIndex((song) => song.id === songId);
    const target = index + direction;
    if (index < 0 || target < 0 || target >= playlist.length) return;
    const ordered = [...playlist];
    [ordered[index], ordered[target]] = [ordered[target], ordered[index]];
    void applyPlaylistOrder(ordered);
  }, [applyPlaylistOrder, playlist, playlistQuery]);

  const dropPlaylistSong = useCallback((targetId: number, before: boolean) => {
    if (dragSongId === null || dragSongId === targetId) return;
    const dragged = playlist.find((song) => song.id === dragSongId);
    if (!dragged) return;
    const ordered = playlist.filter((song) => song.id !== dragSongId);
    const insertAt = ordered.findIndex((song) => song.id === targetId)
      + (before ? 0 : 1);
    ordered.splice(insertAt, 0, dragged);
    setDragSongId(null);
    setDropTarget(null);
    void applyPlaylistOrder(ordered);
  }, [applyPlaylistOrder, dragSongId, playlist]);

  // Reprodução sequencial: fim da faixa da playlist toca o próximo louvor.
  // Não dispara em pausa manual nem em seek do operador para o fim
  // (suppressEndRef), nem duas vezes para a mesma reprodução.
  useEffect(() => {
    const prev = prevPlaybackRef.current;
    const restarted = Boolean(
      prev && playback && prev.trackId === playback.track.id
      && playback.isPlaying && playback.progressMs < prev.progressMs - 2000,
    );
    const current = playback
      ? {
        trackId: playback.track.id,
        track: playback.track,
        progressMs: playback.progressMs,
        durationMs: playback.track.duration_ms,
        isPlaying: playback.isPlaying,
        session: prev && prev.trackId === playback.track.id && !restarted
          ? prev.session
          : playSessionRef.current,
      }
      : null;
    if (playSequential && prev && prev.durationMs > 0 && prev.trackId) {
      const key = `${prev.session}:${prev.trackId}`;
      const reachedEnd = Boolean(
        current && current.trackId === prev.trackId && current.isPlaying
        && current.progressMs >= prev.durationMs - 300,
      );
      const stoppedAtEnd = Boolean(
        prev.isPlaying && prev.progressMs >= prev.durationMs - 6000
        && (!current || current.trackId !== prev.trackId || !current.isPlaying),
      );
      if (
        (reachedEnd || stoppedAtEnd)
        && suppressEndRef.current !== key
        && handledEndRef.current !== key
        && !advancingRef.current
      ) {
        // Mesmo casamento do acompanhamento: id exato ou título/artista/
        // duração (outra versão da faixa também avança a sequência).
        const currentSong = playlist.find(
          (song) => trackMatchesSong(song, prev.track),
        );
        if (currentSong) {
          handledEndRef.current = key;
          advancingRef.current = true;
          const index = playlist.indexOf(currentSong);
          const next = playlist[index + 1]
            ?? (repeatPlaylist ? playlist[0] : undefined);
          window.setTimeout(() => {
            advancingRef.current = false;
            if (next) {
              void playPlaylistSong(next, {
                announce: `Tocando “${next.title}” — próximo da playlist `
                  + `(${next.position} de ${playlist.length}).`,
              });
            } else {
              setNotice("Fim da playlist.");
            }
          }, 50);
        }
      }
    }
    prevPlaybackRef.current = current;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [
    playback?.track.id, playback?.progressMs, playback?.isPlaying,
    playSequential, repeatPlaylist, playlist,
  ]);

  const toggleTransport = async () => {
    if (playback) {
      const key = `${playSessionRef.current}:${playback.track.id}`;
      // Pausa manual nunca vira "fim da faixa"; retomar rearma a sequência.
      suppressEndRef.current = playback.isPlaying ? key : "";
      if (playback.onDatashow && sdkPlayerRef.current) {
        await spotifyAction(() => sdkPlayerRef.current!.togglePlay());
      } else {
        await spotifyAction(() => (playback.isPlaying
          ? api.spotifyPause(transportDeviceId || undefined)
          : api.spotifyResume(transportDeviceId || undefined)));
      }
    } else if (selectedSong?.external_id) {
      void playPlaylistSong(selectedSong);
    } else {
      setPlaying((value) => !value);
    }
  };

  const previewSeekTransport = (valueMs: number) => {
    if (!playback) {
      setPosition(valueMs / 1000);
    } else if (playback.onDatashow) {
      setSdkPlayback((state) => (state ? { ...state, progressMs: valueMs } : state));
    } else if (spotifyPlayer) {
      setSpotifyPlayer({ ...spotifyPlayer, progress_ms: valueMs });
    }
  };

  const seekTransport = (valueMs: number) => {
    if (!playback) {
      setPosition(valueMs / 1000);
      return;
    }
    const key = `${playSessionRef.current}:${playback.track.id}`;
    // Arrastar até o fim é decisão do operador: não avança sozinho.
    if (valueMs >= playback.track.duration_ms - 1000) {
      suppressEndRef.current = key;
    } else if (suppressEndRef.current === key) {
      suppressEndRef.current = "";
    }
    previewSeekTransport(valueMs);
    if (playback.onDatashow) {
      if (sdkPlayerRef.current) {
        void spotifyAction(() => sdkPlayerRef.current!.seek(valueMs));
      }
    } else {
      void spotifyAction(() => api.spotifySeek(
        valueMs, transportDeviceId || undefined,
      ));
    }
  };

  // Dois cliques numa linha da letra: seek para o tempo EFETIVO da linha
  // (ajuste do louvor + adiantamento global), projeta a linha de imediato
  // e a voz dela chega logo em seguida (0,5s depois, no padrão).
  const playFromLine = async (index: number) => {
    if (!selectedSong || !lines[index]) return;
    const startSeconds = effectiveLineStart(lines[index], syncScale, syncOffset, lyricLead);
    setFollowMusic(true);
    setPlaying(false);
    setPosition(startSeconds);
    setProjectedSongId(selectedSong.id);
    setBackgroundOnly(false);
    const state = songProjection(selectedSong, index, false, false);
    setPreview(state);
    lastLiveLineRef.current = `${selectedSong.id}|${state.current_line}|${state.next_line}|${state.footer}`;
    if (!selectedSong.external_id) {
      // Sem áudio do Spotify: posiciona o "Testar sincronia" e toca local.
      await publishLive(state);
      setPlaying(true);
      setNotice(
        `Testando a sincronia a partir de ${formatTime(startSeconds)} `
        + `(linha ${index + 1}). Este louvor não tem áudio do Spotify.`,
      );
      return;
    }
    if (playback && trackMatchesSong(selectedSong, playback.track)) {
      // Já é a faixa atual (tocando ou pausada): posiciona e retoma.
      playSessionRef.current += 1;
      seekTransport(startSeconds * 1000);
      suppressEndRef.current = ""; // comando explícito de tocar
      if (!playback.isPlaying) {
        if (playback.onDatashow && sdkPlayerRef.current) {
          await spotifyAction(() => sdkPlayerRef.current!.resume());
        } else {
          await spotifyAction(() => api.spotifyResume(
            transportDeviceId || undefined,
          ));
        }
      }
      await publishLive(state);
      setNotice(
        `Tocando a partir da linha ${index + 1} (${formatTime(startSeconds)}).`,
      );
      return;
    }
    // Ainda não estava tocando (ou era outra faixa): inicia já no tempo.
    await playPlaylistSong(selectedSong, {
      project: true,
      positionMs: startSeconds * 1000,
      announce: `Tocando “${selectedSong.title}” a partir da linha `
        + `${index + 1} (${formatTime(startSeconds)}).`,
    });
    await publishLive(state);
  };

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement;
      if (["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName)) return;
      if ((event.key === "m" || event.key === "M") && tab === "louvor" && syncLines.length) {
        setSyncUndo((stack) => [...stack, syncLines]);
        setSyncLines((value) => value.map((line, i) => (
          i === markIndex ? { ...line, start_seconds: Number(position.toFixed(2)) } : line
        )));
        setMarkIndex((value) => Math.min(value + 1, syncLines.length - 1));
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [markIndex, position, syncLines, tab]);

  const [songForm, setSongForm] = useState({ title: "", artist: "", album: "", duration: "", text: "" });
  const [searchForm, setSearchForm] = useState({ title: "", artist: "", duration: "" });
  const [reference, setReference] = useState("Jo 3:16");
  const [verseQuery, setVerseQuery] = useState("");

  const addSong = async (event: FormEvent) => {
    event.preventDefault();
    try {
      const created = await api.createSong({
        title: songForm.title.trim(), artist: songForm.artist.trim(), album: songForm.album.trim(),
        duration_seconds: songForm.duration ? Number(songForm.duration) : null, source: "local",
      });
      const text = songForm.text.trim();
      const withLyric = text
        ? await api.addLyric(created.id, text.includes("[")
          ? { raw_lrc: text, source: "manual" }
          : { plain_text: text, source: "manual" })
        : created;
      setSongs((items) => [...items, withLyric]);
      setSavedPlaylists(await api.playlists());
      setSelectedSongId(withLyric.id);
      setSongForm({ title: "", artist: "", album: "", duration: "", text: "" });
      setNotice(
        `Louvor salvo no fim desta playlist (posição ${created.position}). `
        + "Sem faixa do Spotify, ele projeta a letra e aguarda o operador.",
      );
    } catch (error) { showError(error); }
  };

  const identity = () => ({
    title: searchForm.title.trim() || selectedSong?.title || "",
    artist: searchForm.artist.trim() || selectedSong?.artist || "",
    album: selectedSong?.album ?? "",
    duration_seconds: searchForm.duration ? Number(searchForm.duration)
      : selectedSong?.duration_seconds ?? null,
  });

  const searchLyrics = async () => {
    openLetraSection();
    try {
      setCandidates(await api.searchOnline(identity()));
      setNotice("Candidatas da LRCLIB carregadas com confiança.");
    } catch (error) { showError(error); }
  };

  const autoMatch = async () => {
    if (!selectedSong) return;
    openLetraSection();
    try {
      const result = await api.autoMatch(selectedSong.id, identity());
      setCandidates(result.candidates);
      if (result.applied && result.song) {
        setSongs((items) => items.map((song) => (song.id === result.song?.id ? result.song : song)));
        setNotice("Letra aplicada automaticamente (confiança de 85% ou mais).");
      } else {
        setNotice("Nenhuma candidata atingiu 85%; escolha uma na lista.");
      }
    } catch (error) { showError(error); }
  };

  const applyCandidate = async (candidate: Candidate) => {
    if (!selectedSong) return;
    try {
      const updated = await api.applyCandidate(selectedSong.id, candidate);
      setSongs((items) => items.map((song) => (song.id === updated.id ? updated : song)));
      setNotice(`Letra de “${candidate.title}” aplicada com ${candidate.confidence}% de confiança.`);
    } catch (error) { showError(error); }
  };

  const saveSync = async () => {
    if (!selectedSong || !lyric) return;
    try {
      // As ferramentas (offset/escala) já transformaram os tempos das
      // linhas acima; o perfil salvo fica neutro para o acompanhamento
      // não aplicar a correção duas vezes.
      const updated = await api.updateLyric(selectedSong.id, lyric.id, {
        lines: syncLines.map((line, index) => ({ position: index, ...line })),
        scale: 1, offset_seconds: 0, reviewed: true,
      });
      setSongs((items) => items.map((song) => (song.id === updated.id ? updated : song)));
      setNotice("Ajuste de sincronia salvo na biblioteca.");
    } catch (error) { showError(error); }
  };

  const syncChecks = useMemo(() => {
    const checks: string[] = [];
    if (!syncLines.length) return ["Sem linhas para conferir."];
    const ordered = syncLines.every((line, i) => i === 0 || line.start_seconds >= syncLines[i - 1].start_seconds);
    checks.push(ordered ? "Ordem dos tempos correta." : "Há tempos fora de ordem.");
    checks.push(`Primeira linha em ${formatTime(syncLines[0].start_seconds)}; última em ${formatTime(syncLines[syncLines.length - 1].start_seconds)}.`);
    const gaps = syncLines.filter((line, i) => i > 0 && line.start_seconds - syncLines[i - 1].start_seconds > 20).length;
    checks.push(gaps ? `${gaps} buraco(s) instrumental(is) acima de 20s.` : "Sem buracos instrumentais longos.");
    return checks;
  }, [syncLines]);

  const loadPassage = async (query: string) => {
    try {
      const result = await api.bibleReference(bibleCode, query);
      setPassage(result);
      setPreview(bibleProjection(result));
      reportFums(result.fums_token);
      if (result.cache_warning) setNotice(result.cache_warning);
      return result;
    } catch (error) { showError(error); return null; }
  };

  // Estado do botão Projetar versículo: vermelho somente quando o
  // versículo selecionado é o que está ao vivo no datashow (sem tela
  // preta) — mesmo critério do Projetar louvor.
  const passageMatches = (state: ProjectionState) => Boolean(
    passage
    && state.mode === "bible"
    && state.reference === `${passage.reference} (${passage.version_name})`
    && state.body === passage.text,
  );
  const passageIsLive = passageMatches(live) && !live.blackout;
  const passageInPreview = passageMatches(preview);

  // Anterior/próximo do controle: anda na sequência bíblica. Se o
  // versículo está ao vivo, datashow e prévia acompanham a leitura sem
  // reprojetar; fora do ar, atualiza só seleção e prévia.
  const navigatePassage = useCallback(async (direction: "previous" | "next") => {
    if (!passage || passageBusy) return;
    if (direction === "previous" && passage.has_previous === false) return;
    if (direction === "next" && passage.has_next === false) return;
    const wasLive = passageIsLive;
    setPassageBusy(true);
    try {
      const result = await api.bibleNavigate(passage, direction);
      setPassage(result);
      setPreview(bibleProjection(result));
      reportFums(result.fums_token);
      if (result.cache_warning) setNotice(result.cache_warning);
      if (wasLive) await publishLive(bibleProjection(result));
    } catch (error) { showError(error); } finally { setPassageBusy(false); }
  }, [passage, passageBusy, passageIsLive, bibleProjection, publishLive, showError]);

  // Atalhos ←/→ na aba Bíblia (sem disparar ao digitar num campo).
  useEffect(() => {
    if (tab !== "biblia") return undefined;
    const onKey = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement;
      if (["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName)) return;
      if (event.key === "ArrowLeft") {
        event.preventDefault();
        void navigatePassage("previous");
      } else if (event.key === "ArrowRight") {
        event.preventDefault();
        void navigatePassage("next");
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [tab, navigatePassage]);

  const uploadBackground = async (file: File) => {
    try {
      const uploaded = await api.uploadMedia(file, "background");
      setMedia((items) => [uploaded, ...items]);
      setNotice("Fundo enviado e salvo em data/media.");
    } catch (error) { showError(error); }
  };

  const backgroundOptions = (
    <BackgroundSelectOptions media={media.filter((m) => m.kind === "background")} />
  );

  // Velocidade/intensidade refletem na hora também no datashow (/projecao),
  // sem republicar a peça inteira.
  const motionSentRef = useRef("");
  useEffect(() => {
    if (!settingsLoadedRef.current) return;
    const key = `${settings.backgroundSpeed}|${settings.backgroundIntensity}`;
    if (motionSentRef.current === key) return;
    motionSentRef.current = key;
    const timer = window.setTimeout(() => {
      api.updateProjection({
        bg_speed: settings.backgroundSpeed,
        bg_intensity: settings.backgroundIntensity,
      }).then((saved) => {
        setLive((current) => ({
          ...current,
          bg_speed: saved.bg_speed, bg_intensity: saved.bg_intensity,
        }));
      }).catch(() => undefined);
    }, 350);
    return () => window.clearTimeout(timer);
  }, [settings.backgroundSpeed, settings.backgroundIntensity]);

  return (
    <div className="operator">
      <aside
        className="operator-side"
        aria-label="Comandos globais e monitores"
        onWheel={(event) => {
          if (panelRef.current) {
            panelRef.current.scrollTop += event.deltaY;
          }
        }}
      >
        <div className="brand">
          <div>
            <p className="eyebrow dark">Console do operador</p>
            <h1>CultoNaTela</h1>
          </div>
          <span className={online ? "status online" : "status offline"}>
            {online === null ? "Verificando…" : online ? "Backend conectado" : "Backend offline"}
          </span>
        </div>

        <div className="global-commands" aria-label="Comandos globais de projeção">
          <button className="button secondary" onClick={() => {
            const state = slideToProjection(slideFromSettings(settings), settings);
            setPreview(state);
            void publishLive(state);
          }}>Slide inicial</button>
          <button className="button danger" onClick={() => void publishLive({ ...live, blackout: !live.blackout })}>
            {live.blackout ? "Voltar da tela preta" : "Tela preta"}
          </button>
          <button className="button" onClick={() => {
            // Projetar a prévia também sincroniza qual louvor está ao
            // vivo, para o botão Projetar louvor refletir o estado certo.
            if (preview.mode === "lyrics") {
              const song = songs.find((item) => (
                item.title === preview.title
                && (item.artist ?? "") === (preview.subtitle ?? "")
              ));
              setProjectedSongId(song?.id ?? null);
            }
            void publishLive({ ...preview, blackout: false });
          }}>
            Projetar prévia
          </button>
          <a className="button secondary" href="/projecao" target="_blank" rel="noreferrer">
            Abrir tela do datashow
          </a>
        </div>

        <div className="monitors">
          <div className="monitor monitor-live">
            <Stage state={live} label="Ao vivo / datashow" speed={settings.backgroundSpeed} intensity={settings.backgroundIntensity} />
          </div>
          <div className="monitor monitor-preview">
            <Stage state={preview} label="Prévia" speed={settings.backgroundSpeed} intensity={settings.backgroundIntensity} />
          </div>
        </div>

        {notice && <div className="notice" role="status">{notice}</div>}
      </aside>

      <section className="operator-main" aria-label="Áreas de trabalho">
        <div className="tabs-bar">
          <nav className="tabs" aria-label="Áreas do operador">
            {([
              ["culto", "Culto"], ["louvor", "Louvor"], ["biblia", "Bíblia"],
              ["slide", "Slide inicial"], ["fundos", "Fundos"], ["config", "Configurações"],
            ] as [Tab, string][]).map(([value, label]) => (
              <button
                key={value}
                className={tab === value ? "tab active" : "tab"}
                onClick={() => void changeTab(value)}
              >{label}</button>
            ))}
          </nav>
        </div>

        {updateInfo?.update_available && tab !== "config" && (
          <div className="notice" role="status">
            Atualização disponível: v{updateInfo.latest_version} (você está
            na v{updateInfo.current_version}).{" "}
            <button className="button secondary small" onClick={() => void changeTab("config")}>
              Ver em Configurações
            </button>
          </div>
        )}

        <main className="panel-scroll" ref={panelRef}>
        {tab === "culto" && (
          <section className="panel">
            <div className="row between wrap">
              <h2>Fila do culto</h2>
              <div className="row wrap">
                <button className="button" onClick={() => openNewSlide("branco")}>Novo slide</button>
                <button className="button secondary" onClick={() => openNewSlide("avisos")}>Avisos</button>
                <button className="button secondary" onClick={() => openNewSlide("dizimos")}>Dízimos e ofertas</button>
                <button className="button secondary" onClick={() => openNewSlide("encerramento")}>Encerramento</button>
                <button className="button secondary" onClick={() => openNewSlide("copia")}>Cópia do slide inicial</button>
              </div>
            </div>
            <div className="row wrap">
              <p className="hint">
                Louvores vivem na <strong>playlist da aba Louvor</strong> (ordem,
                Anterior/Próxima e reprodução sequencial por lá). Aqui ficam
                os slides do culto; versículos são controlados na aba Bíblia.
                Itens antigos de louvor/leitura na fila continuam exibidos e
                projetáveis.
              </p>
            </div>
            {editor && (
              <SlideEditor
                key={`${editor.itemId ?? "novo"}-${editor.draft.title}`}
                editor={editor}
                settings={settings}
                media={media}
                onSaved={upsertQueueItem}
                onClose={() => setEditor(null)}
                registerFlush={(flush) => { editorFlushRef.current = flush; }}
                onPreview={setPreview}
              />
            )}
            <ol className="queue-list">
              {queue.map((item) => (
                <li key={item.id} className="queue-item">
                  <div>
                    <strong>{item.position}. {item.title}</strong>
                    <small>{item.kind === "song" ? "Louvor" : item.kind === "bible" ? "Leitura bíblica" : "Slide"}</small>
                  </div>
                  <div className="row wrap">
                    <button className="button secondary small" onClick={() => previewQueueItem(item)}>Prévia</button>
                    <button className="button small" onClick={() => void projectQueueItem(item)}>Projetar</button>
                    {item.kind === "slide" && (
                      <button className="button secondary small" onClick={() => setEditor({
                        itemId: item.id, draft: parseSlide(item, settings),
                      })}>Editar</button>
                    )}
                    <button className="button secondary small" aria-label="Mover para cima" onClick={async () => {
                      try { setQueue(await api.moveQueue(item.id, "up")); } catch (error) { showError(error); }
                    }}>↑</button>
                    <button className="button secondary small" aria-label="Mover para baixo" onClick={async () => {
                      try { setQueue(await api.moveQueue(item.id, "down")); } catch (error) { showError(error); }
                    }}>↓</button>
                    <button className="button secondary small" onClick={async () => {
                      try { await api.duplicateQueue(item.id); await refreshQueue(); } catch (error) { showError(error); }
                    }}>Duplicar</button>
                    <button className="button secondary small" onClick={async () => {
                      try { await api.deleteQueue(item.id); await refreshQueue(); } catch (error) { showError(error); }
                    }}>Remover</button>
                  </div>
                </li>
              ))}
            </ol>
            {!queue.length && <p className="hint">Fila vazia. Crie um slide de avisos para começar.</p>}
          </section>
        )}

        {tab === "louvor" && (
          <section className="panel">
            <nav className="subtabs" aria-label="Louvor: operação ou preparação">
              <button
                type="button"
                className={louvorSubTab === "player" ? "subtab active" : "subtab"}
                aria-pressed={louvorSubTab === "player"}
                onClick={() => changeLouvorSubTab("player")}
              >▶ Player</button>
              <button
                type="button"
                className={louvorSubTab === "playlists" ? "subtab active" : "subtab"}
                aria-pressed={louvorSubTab === "playlists"}
                onClick={() => changeLouvorSubTab("playlists")}
              >Playlists</button>
              <span className="subtabs-hint">
                {louvorSubTab === "player"
                  ? "Operação do culto: escolher a playlist salva e tocar."
                  : "Preparação: montar playlists, Spotify, letras e sincronia."}
              </span>
            </nav>
            {louvorSubTab === "player" && (
            <div className="transport" aria-label="Comandos da playlist de louvores">
              <strong>
                {playback
                  ? `Spotify${playback.onDatashow ? " · CultoNaTela" : ""} · ${playback.track.title}`
                    + `${playback.track.artists ? ` — ${playback.track.artists}` : ""}`
                  : selectedSong
                    ? `${selectedSong.title}${selectedSong.artist ? ` — ${selectedSong.artist}` : ""}`
                    : "Nenhum louvor na playlist"}
              </strong>
              <button className="button secondary"
                title="Louvor anterior da playlist"
                disabled={!playlist.length || currentPlaylistIndex <= 0 || spotifySectionBusy}
                onClick={() => stepPlaylist(-1)}>← Anterior</button>
              <button className="button"
                disabled={(!selectedSong && !playback) || spotifySectionBusy}
                onClick={() => void toggleTransport()}>
                {playback
                  ? (playback.isPlaying ? "Pausar" : "Tocar")
                  : selectedSong?.external_id
                    ? "Tocar"
                    : (playing ? "Pausar teste" : "Testar sincronia")}
              </button>
              <button className="button secondary"
                title="Próximo louvor da playlist"
                disabled={
                  !playlist.length || spotifySectionBusy
                  || (currentPlaylistIndex >= playlist.length - 1 && !repeatPlaylist)
                }
                onClick={() => stepPlaylist(1)}>Próxima →</button>
              <input
                aria-label={playback ? "Posição no Spotify" : "Posição do louvor"}
                type="range" min={0}
                max={Math.max(playback ? playback.track.duration_ms : duration * 1000, 1)}
                step={playback ? 1000 : 250}
                value={Math.min(
                  playback ? playback.progressMs : position * 1000,
                  Math.max(playback ? playback.track.duration_ms : duration * 1000, 1),
                )}
                disabled={!selectedSong && !playback}
                onChange={(e) => previewSeekTransport(Number(e.target.value))}
                onMouseUp={(e) => seekTransport(Number((e.target as HTMLInputElement).value))}
                onTouchEnd={(e) => seekTransport(Number((e.target as HTMLInputElement).value))}
              />
              <span>
                {formatTime(playback ? playback.progressMs / 1000 : position)}
                {" / "}
                {formatTime(playback ? playback.track.duration_ms / 1000 : duration)}
              </span>
              <ProjectButton
                isLive={selectedSongIsLive}
                inviteLabel="Projetar louvor"
                disabled={!selectedSong}
                ariaLabel={selectedSongIsLive
                  ? `“${selectedSong?.title}” está projetado ao vivo no datashow. `
                    + "Clique para reprojetar e religar o acompanhamento."
                  : `Projetar “${selectedSong?.title ?? "louvor"}” ao vivo no datashow`}
                title={selectedSongIsLive
                  ? "Este louvor está ao vivo no datashow. Clique para reprojetar/religar o acompanhamento."
                  : "Este louvor ainda não está ao vivo. Clique para projetar no datashow."}
                onClick={() => void projectSong()}
              />
              <button
                className="button secondary"
                disabled={!selectedSong}
                aria-pressed={backgroundOnly || (selectedSongIsLive && !lines.length)}
                title={backgroundOnly
                  ? "Só o fundo animado está no datashow. Clique para voltar à letra."
                  : "Deixar só o fundo animado no datashow, sem parar a música (instrumental/oração)."}
                onClick={() => void toggleBackgroundOnly()}>
                Só fundo
              </button>
              <label className="follow-toggle">
                <input
                  type="checkbox"
                  checked={followMusic}
                  onChange={(e) => setFollowMusic(e.target.checked)}
                />
                Acompanhar música
              </label>
              <label className="follow-toggle">
                <input
                  type="checkbox"
                  checked={playSequential}
                  onChange={(e) => setPlaySequential(e.target.checked)}
                />
                Tocar em sequência
              </label>
              <label className="follow-toggle">
                <input
                  type="checkbox"
                  checked={repeatPlaylist}
                  onChange={(e) => setRepeatPlaylist(e.target.checked)}
                />
                Repetir playlist
              </label>
              <button className="button secondary small" disabled={!lines.length}
                onClick={() => seekLine(lineIndex - 1)}>← Linha anterior</button>
              <button className="button secondary small" disabled={!lines.length}
                onClick={() => seekLine(lineIndex + 1)}>Próxima linha →</button>
              <small className="transport-note" role="status">
                {playlist.length
                  ? `“${activePlaylist?.name ?? "Playlist"}” · louvor ${Math.max(currentPlaylistIndex, 0) + 1} de ${playlist.length}. `
                  : "Playlist vazia: monte a sequência na sub-aba Playlists. "}
                {playbackMatches && lines.length
                  ? followMusic
                    ? beforeFirstLine
                      ? `Acompanhando a música · introdução, primeira linha em ${formatTime(effectiveLineStart(lines[0], syncScale, syncOffset, lyricLead))}.`
                      : `Acompanhando a música · linha ${lineIndex + 1} de ${lines.length}.`
                    : `Manual · linha ${lineIndex + 1} de ${lines.length} (religue “Acompanhar música” para seguir a faixa)`
                  : playback && selectedSong && lines.length
                    ? "A música tocando é outra; selecione/importe o louvor correspondente para acompanhar."
                    : selectedSong && !selectedSong.external_id
                      ? "Louvor manual, sem áudio do Spotify: a letra projeta e aguarda o operador."
                      : "Anterior/Próxima e o fim de cada faixa seguem a ordem da playlist."}
                {lyricLead !== 0
                  ? ` Letra ${lyricLead > 0 ? "adiantada" : "atrasada"} em `
                    + `${formatSecondsPt(Math.abs(lyricLead))}s para todos os `
                    + "louvores (Configurações)."
                  : " Sem adiantamento global da letra (Configurações)."}
                {" "}A letra vem da biblioteca local, não do Spotify.
              </small>
              {selectedSong && !lines.length && (
                <small className="transport-note" role="status">
                  Este louvor está <strong>sem letra</strong>: no datashow
                  fica só o fundo animado, sem texto. A música toca e a
                  sequência avança normalmente.{" "}
                  <button className="button secondary small"
                    onClick={() => {
                      changeLouvorSubTab("playlists");
                      openLetraSection();
                      void autoMatch();
                    }}>
                    Buscar letra
                  </button>
                </small>
              )}
              {selectedSong && lines.length > 0 && backgroundOnly && (
                <small className="transport-note" role="status">
                  Só o fundo animado está no ar; a música continua.
                  “Projetar louvor” volta à letra.
                </small>
              )}
            </div>
            )}

            {louvorSubTab === "player" && (
              <div className="player-grid">
                <section className="card section-card player-playlist" aria-label="Playlist salva ativa">
                  <div className="row between wrap">
                    <h3>Playlist salva</h3>
                    <button className="button secondary small" type="button"
                      onClick={() => changeLouvorSubTab("playlists")}>
                      Montar playlists
                    </button>
                  </div>
                  <label>Playlist ativa
                    <select
                      value={activePlaylist?.id ?? ""}
                      disabled={playlistBusy || !savedPlaylists.length}
                      onChange={(e) => void switchPlaylist(Number(e.target.value))}
                      aria-label="Playlist ativa"
                    >
                      {savedPlaylists.map((item) => (
                        <option key={item.id} value={item.id}>
                          {item.name} ({item.song_count})
                        </option>
                      ))}
                    </select>
                  </label>
                  <p className="hint">
                    Trocar de playlist não para a música nem troca o
                    datashow; Anterior/Próxima passam a seguir a playlist
                    ativa. Dois cliques num louvor para tocar.
                  </p>
                  {playlist.length ? (
                    <ul className="song-list player-song-list">
                      {playlist.map((song) => {
                        const status = lyricStatus(song);
                        const isPlayingSong = playingSong?.id === song.id;
                        return (
                          <li key={song.id} data-playlist-song-id={song.id}>
                            <div
                              className={[
                                "song-row",
                                song.id === selectedSong?.id ? "active" : "",
                                isPlayingSong ? "playing" : "",
                              ].join(" ").trim()}
                              title="Dois cliques para tocar este louvor"
                              onDoubleClick={(event) => {
                                if ((event.target as HTMLElement).closest(
                                  "[data-playlist-action]",
                                )) return;
                                void playPlaylistSong(song, {
                                  project: projectedSongId !== null || followMusic,
                                });
                              }}
                            >
                              <span className="song-position" aria-label={`Posição ${song.position}`}>
                                {song.position}
                              </span>
                              <button
                                type="button"
                                className="song-row-select"
                                onClick={() => selectPlaylistSong(song)}
                              >
                                <span className="song-row-main">
                                  <strong>{song.title}</strong>
                                  <small>
                                    {song.artist || "Artista não informado"}
                                    {song.duration_seconds
                                      ? ` · ${formatTime(song.duration_seconds)}`
                                      : ""}
                                    {isPlayingSong ? " · tocando agora" : ""}
                                  </small>
                                </span>
                              </button>
                              <span className={`lyric-status ${status.kind}`}>
                                {status.label}
                              </span>
                              <div className="row song-row-actions">
                                <button data-playlist-action className="button small"
                                  disabled={spotifySectionBusy}
                                  title={`Tocar “${song.title}”`}
                                  onClick={() => void playPlaylistSong(song)}>
                                  Tocar
                                </button>
                              </div>
                            </div>
                          </li>
                        );
                      })}
                    </ul>
                  ) : (
                    <p className="hint">
                      Playlist vazia. Monte a sequência na sub-aba{" "}
                      <button className="button secondary small" type="button"
                        onClick={() => changeLouvorSubTab("playlists")}>
                        Playlists
                      </button>
                    </p>
                  )}
                </section>
                <section className="card section-card player-device" aria-label="Dispositivo para tocar">
                  <div className="row between wrap">
                    <h3>Dispositivo</h3>
                    <span className={spotify?.connected ? "status online" : "status offline"}>
                      {spotify?.connected
                        ? `Conectado${spotify.account ? ` — ${spotify.account.display_name}` : ""}`
                        : "Desconectado"}
                    </span>
                  </div>
                  {!spotify?.connected ? (
                    <>
                      <p className="hint">Conecte o Spotify para tocar os louvores daqui.</p>
                      <button className="button" type="button"
                        onClick={() => void changeTab("config")}>
                        Conectar na aba Configurações
                      </button>
                    </>
                  ) : (
                    <>
                      {spotifyNeedsReconnect ? (
                        <div className="alert" role="alert">
                          <strong>Reconecte o Spotify uma vez para autorizar o player neste navegador.</strong>
                          <div className="row wrap">
                            <button className="button" disabled={spotifyBusy}
                              onClick={() => void connectSpotify()}>
                              Reconectar Spotify
                            </button>
                          </div>
                        </div>
                      ) : datashowReady ? (
                        <p className="hint" role="status">
                          Player CultoNaTela ativo neste navegador, já
                          selecionado abaixo.
                        </p>
                      ) : (
                        <button className="button" type="button"
                          disabled={datashowPlayer.status === "loading"}
                          onClick={() => void activateDatashowPlayer()}>
                          {datashowPlayer.status === "loading"
                            ? "Ativando player…"
                            : datashowPlayer.status === "error"
                              ? "Tentar ativar player CultoNaTela de novo"
                              : "Ativar player CultoNaTela"}
                        </button>
                      )}
                      {datashowPlayer.status === "error" && datashowPlayer.error && (
                        <p className="hint" role="alert">{datashowPlayer.error}</p>
                      )}
                      {spotifyDevices.length > 0 && (
                        <label>Dispositivo para tocar
                          <select value={spotifyDeviceId}
                            onChange={(e) => chooseSpotifyDevice(e.target.value)}>
                            {spotifyDevices.map((device) => (
                              <option key={device.id} value={device.id}>
                                {device.name} — {deviceTypeLabel(device)}
                                {device.is_active ? " · ativo" : ""}
                              </option>
                            ))}
                          </select>
                        </label>
                      )}
                      <div className="row wrap">
                        <button className="button secondary" type="button"
                          disabled={spotifySectionBusy || devicesSearching}
                          onClick={() => void searchSpotifyDevices()}>
                          {devicesSearching ? "Procurando dispositivos…" : "Procurar dispositivos"}
                        </button>
                      </div>
                      {devicesCheckedAt && (
                        <p className="hint device-checked">
                          {spotifyDevices.length
                            ? `${spotifyDevices.length} dispositivo(s) encontrado(s)`
                            : "Nenhum dispositivo encontrado"}
                          {" · última procura às "}
                          {devicesCheckedAt.toLocaleTimeString("pt-BR")}
                        </p>
                      )}
                    </>
                  )}
                </section>
              </div>
            )}

            {louvorSubTab === "playlists" && (
            <>
            <div className="louvor-duo">
            <LouvorSection
              className="spotify-card"
              title="Spotify"
              open={louvorSections.spotify}
              onToggle={() => toggleSection("spotify")}
              badge={(
                <span className={spotify?.connected ? "status online" : "status offline"}>
                  {spotify?.connected
                    ? `Conectado${spotify.account ? ` — ${spotify.account.display_name}` : ""}`
                    : "Desconectado"}
                </span>
              )}
            >
              {!spotify?.connected ? (
                <>
                  <p className="hint">Conecte para pesquisar, abrir playlists/curtidas e tocar daqui.</p>
                  <div className="row">
                    <button className="button" onClick={() => void changeTab("config")}>
                      Conectar na aba Configurações
                    </button>
                  </div>
                </>
              ) : (
                <>
                  <form className="search-row" onSubmit={(event) => void searchSpotify(event)}>
                    <label className="grow">Pesquisar música no Spotify
                      <input value={spotifyQuery} onChange={(e) => setSpotifyQuery(e.target.value)}
                        placeholder="Ex.: Oceanos Ana Nóbrega" />
                    </label>
                    <button className="button" type="submit"
                      disabled={spotifySectionBusy || !spotifyQuery.trim()}>
                      {spotifySectionBusy ? "Buscando…" : "Pesquisar"}
                    </button>
                  </form>
                  <div className="row wrap spotify-actions">
                    <button className="button secondary" disabled={spotifySectionBusy}
                      onClick={() => void openSpotifyPlaylists()}>Minhas playlists</button>
                    <button className="button secondary" disabled={spotifySectionBusy}
                      onClick={() => void openSpotifyLiked()}>Músicas curtidas</button>
                    <button className="button secondary"
                      disabled={spotifySectionBusy || devicesSearching}
                      onClick={() => void searchSpotifyDevices()}>
                      {devicesSearching ? "Procurando dispositivos…" : "Procurar dispositivos"}
                    </button>
                  </div>
                  {spotifyNeedsReconnect ? (
                    <div className="alert" role="alert">
                      <strong>
                        Para tocar neste navegador, reconecte o Spotify uma
                        vez para autorizar o player.
                      </strong>
                      <span>
                        A conexão atual é anterior ao player CultoNaTela e não
                        tem a permissão de streaming. Reconectar não apaga
                        biblioteca, slides nem a fila — é só aprovar de novo
                        na tela do Spotify, com o mesmo Client ID.
                      </span>
                      <div className="row wrap">
                        <button className="button" disabled={spotifyBusy}
                          onClick={() => void connectSpotify()}>
                          Reconectar Spotify
                        </button>
                      </div>
                    </div>
                  ) : (
                    <div className={datashowReady ? "alert success" : "alert"}
                      role="status">
                      <strong>
                        {datashowReady
                          ? "Player CultoNaTela ativo neste navegador."
                          : "Tocar neste navegador (dispositivo CultoNaTela)"}
                      </strong>
                      <span>
                        {datashowReady
                          ? "Já selecionado em “Dispositivo para tocar”: "
                            + "pesquise e toque em Tocar, sem abrir o app do Spotify."
                          : datashowPlayer.status === "error"
                            ? datashowPlayer.error
                            : "Ative o player oficial do Spotify nesta aba para "
                              + "tocar aqui mesmo, sem depender do aplicativo "
                              + "aberto no Mac. Exige conta Premium e navegador "
                              + "com DRM (Chrome ou Edge). A letra continua "
                              + "vindo da biblioteca local/LRC — a API do "
                              + "Spotify não entrega letras."}
                      </span>
                      {!datashowReady && (
                        <div className="row wrap">
                          <button className="button"
                            disabled={datashowPlayer.status === "loading"}
                            onClick={() => void activateDatashowPlayer()}>
                            {datashowPlayer.status === "loading"
                              ? "Ativando player…"
                              : datashowPlayer.status === "error"
                                ? "Tentar ativar de novo"
                                : "Ativar player CultoNaTela"}
                          </button>
                        </div>
                      )}
                    </div>
                  )}
                  {spotifyDevices.length > 0 && (
                    <label>Dispositivo para tocar
                      <select value={spotifyDeviceId}
                        onChange={(e) => chooseSpotifyDevice(e.target.value)}>
                        {spotifyDevices.map((device) => (
                          <option key={device.id} value={device.id}>
                            {device.name} — {deviceTypeLabel(device)}
                            {device.is_active ? " · ativo" : ""}
                          </option>
                        ))}
                      </select>
                    </label>
                  )}
                  {devicesCheckedAt && (
                    <p className="hint device-checked">
                      {spotifyDevices.length
                        ? `${spotifyDevices.length} dispositivo(s) encontrado(s)`
                        : "Nenhum dispositivo encontrado"}
                      {" · última procura às "}
                      {devicesCheckedAt.toLocaleTimeString("pt-BR")}
                      {" · a lista atualiza sozinha com esta aba aberta."}
                    </p>
                  )}
                  {spotifyPlayer && !hasComputerOrPhone && !spotifyNeedsReconnect && (
                    <div className="alert device-help" role="alert">
                      <strong>
                        {spotifyDevices.length
                          ? "Só caixas de som na lista — o Mac ainda não apareceu."
                          : "Nenhum dispositivo do Spotify encontrado."}
                      </strong>
                      <span>
                        Caixas de som como a Alexa ficam sempre online, mas o Mac só
                        aparece quando o aplicativo do Spotify está aberto e ativo
                        nele. Para tocar no Mac:
                      </span>
                      <ol>
                        <li>Abra o Spotify no Mac, na mesma conta conectada aqui.</li>
                        <li>Toque qualquer música por alguns segundos.</li>
                        <li>
                          Volte aqui: a lista atualiza sozinha, ou toque em
                          “Procurar dispositivos”.
                        </li>
                      </ol>
                      <span>
                        Ou ative o <strong>player CultoNaTela</strong> acima para
                        tocar direto neste navegador. Alternativa: abra{" "}
                        <a href="https://open.spotify.com" target="_blank" rel="noreferrer">
                          open.spotify.com
                        </a>{" "}
                        e toque algo para registrar o “Web Player”.
                        Tocar exige conta Premium.
                      </span>
                    </div>
                  )}
                  {importedSong && (
                    <div className="alert success" role="status">
                      “{importedSong.title}” {importedSong.already_in_playlist
                        ? `já está na playlist (posição ${importedSong.position}).`
                        : `entrou no fim da playlist (posição ${importedSong.position}).`}
                      <div className="row wrap">
                        <button className="button small" disabled={spotifySectionBusy}
                          onClick={() => void autoMatchImported()}>
                          Buscar letra agora (aplica se ≥ 85%)
                        </button>
                        <button className="button secondary small"
                          onClick={() => setImportedSong(null)}>Fechar aviso</button>
                      </div>
                    </div>
                  )}
                  {spotifyResults && (
                    <>
                      <h4>Resultados da pesquisa</h4>
                      <ul className="spotify-track-list">
                        {spotifyResults.map(renderSpotifyTrack)}
                      </ul>
                      {!spotifyResults.length && (
                        <p className="hint">Nenhuma faixa encontrada. Tente título + artista.</p>
                      )}
                    </>
                  )}
                  {spotifyPlaylists && (
                    <>
                      <h4>Minhas playlists</h4>
                      <ul className="spotify-track-list">
                        {spotifyPlaylists.map((playlist) => (
                          <li key={playlist.id} className="spotify-track">
                            {playlist.image_url
                              ? <img src={playlist.image_url} alt="" loading="lazy" />
                              : <span className="spotify-cover-empty" aria-hidden="true">♫</span>}
                            <div className="spotify-track-info">
                              <strong>{playlist.name}</strong>
                              <small>
                                {playlist.tracks} faixa{playlist.tracks === 1 ? "" : "s"}
                                {" · "}{playlist.public ? "pública" : "privada"}
                              </small>
                            </div>
                            <button className="button secondary small"
                              disabled={spotifySectionBusy}
                              onClick={() => void openSpotifyPlaylist(playlist)}>
                              Abrir faixas
                            </button>
                          </li>
                        ))}
                      </ul>
                      {!spotifyPlaylists.length && (
                        <p className="hint">Nenhuma playlist encontrada nesta conta.</p>
                      )}
                    </>
                  )}
                  {spotifyBrowse && (
                    <>
                      <h4>{spotifyBrowse.title} · {spotifyBrowse.total} faixa(s)</h4>
                      <ul className="spotify-track-list">
                        {spotifyBrowse.tracks.map(renderSpotifyTrack)}
                      </ul>
                      {!spotifyBrowse.tracks.length && (
                        <p className="hint">Nenhuma faixa tocável aqui.</p>
                      )}
                      {spotifyBrowse.hasNext && (
                        <div className="row">
                          <button className="button secondary" disabled={spotifySectionBusy}
                            onClick={() => void loadMoreSpotifyBrowse()}>
                            Carregar mais faixas
                          </button>
                        </div>
                      )}
                    </>
                  )}
                </>
              )}
                        </LouvorSection>
            <LouvorSection
              className="playlist-card"
              title="Playlist de louvores"
              open={louvorSections.biblioteca}
              onToggle={() => toggleSection("biblioteca")}
              badge={<span className="section-count">{playlist.length}</span>}
            >
              <div className="playlist-manager">
                <label className="grow">Playlist ativa
                  <select
                    value={activePlaylist?.id ?? ""}
                    disabled={playlistBusy || !savedPlaylists.length}
                    onChange={(e) => void switchPlaylist(Number(e.target.value))}
                    aria-label="Playlist ativa"
                  >
                    {savedPlaylists.map((item) => (
                      <option key={item.id} value={item.id}>
                        {item.name} ({item.song_count})
                      </option>
                    ))}
                  </select>
                </label>
                <div className="row wrap playlist-manager-actions">
                  <input
                    value={newPlaylistName}
                    onChange={(e) => setNewPlaylistName(e.target.value)}
                    placeholder="Nome da nova playlist"
                    aria-label="Nome da nova playlist"
                    maxLength={160}
                  />
                  <button className="button secondary small" disabled={playlistBusy || !newPlaylistName.trim()}
                    onClick={() => void createSavedPlaylist()}>
                    Nova playlist
                  </button>
                </div>
                <div className="row wrap playlist-manager-actions">
                  <input
                    value={renamePlaylistName}
                    onChange={(e) => setRenamePlaylistName(e.target.value)}
                    placeholder="Renomear playlist ativa"
                    aria-label="Renomear playlist ativa"
                    maxLength={160}
                  />
                  <button className="button secondary small" disabled={playlistBusy || !renamePlaylistName.trim()}
                    onClick={() => void renameSavedPlaylist()}>
                    Renomear
                  </button>
                  <button className="button secondary small" disabled={playlistBusy || !activePlaylist}
                    onClick={() => void duplicateSavedPlaylist()}>
                    Duplicar
                  </button>
                  <button className="button danger small"
                    disabled={playlistBusy || savedPlaylists.length <= 1}
                    title={savedPlaylists.length <= 1
                      ? "Crie outra playlist antes de excluir a única"
                      : "Excluir esta playlist (louvores ficam na biblioteca)"}
                    onClick={() => void deleteSavedPlaylist()}>
                    Excluir
                  </button>
                </div>
                <p className="hint">
                  Trocar de playlist não para a música nem troca o datashow;
                  Anterior/Próxima passam a seguir a playlist ativa.
                </p>
              </div>
              <div className="search-row">
                <label className="grow">Pesquisar na playlist
                  <input
                    value={playlistQuery}
                    onChange={(e) => setPlaylistQuery(e.target.value)}
                    placeholder="Título ou artista (sem acento também encontra)"
                  />
                </label>
                {playlistQuery && (
                  <button className="button secondary" type="button"
                    onClick={() => setPlaylistQuery("")}>
                    Limpar pesquisa
                  </button>
                )}
              </div>
              <p className="hint playlist-hint">
                {filteredPlaylist.length} de {playlist.length}{" "}
                louvor{playlist.length === 1 ? "" : "es"}
                {playlistQuery.trim()
                  ? ` para “${playlistQuery.trim()}” — filtrar não muda a ordem; `
                    + "arrastar fica desativado durante a pesquisa."
                  : " na sequência. Arraste ou use ↑ ↓ para organizar; "
                    + "Anterior/Próxima e a reprodução sequencial seguem "
                    + "esta ordem. Dois cliques num louvor para tocar."}
              </p>
              {filteredPlaylist.length ? (
                <ul className="song-list">
                  {filteredPlaylist.map((song) => {
                    const status = lyricStatus(song);
                    const isPlayingSong = playingSong?.id === song.id;
                    const searching = Boolean(playlistQuery.trim());
                    return (
                      <li
                        key={song.id}
                        data-playlist-song-id={song.id}
                        draggable={!searching}
                        onDragStart={(event) => {
                          setDragSongId(song.id);
                          event.dataTransfer.effectAllowed = "move";
                          event.dataTransfer.setData("text/plain", String(song.id));
                        }}
                        onDragOver={(event) => {
                          if (searching || dragSongId === null || dragSongId === song.id) return;
                          event.preventDefault();
                          event.dataTransfer.dropEffect = "move";
                          const rect = event.currentTarget.getBoundingClientRect();
                          setDropTarget({
                            id: song.id,
                            before: event.clientY < rect.top + rect.height / 2,
                          });
                        }}
                        onDragLeave={() => {
                          setDropTarget((current) => (
                            current?.id === song.id ? null : current
                          ));
                        }}
                        onDrop={(event) => {
                          event.preventDefault();
                          if (dropTarget?.id === song.id) {
                            dropPlaylistSong(song.id, dropTarget.before);
                          }
                        }}
                        onDragEnd={() => { setDragSongId(null); setDropTarget(null); }}
                        className={[
                          dropTarget?.id === song.id
                            ? (dropTarget.before ? "drop-before" : "drop-after")
                            : "",
                          dragSongId === song.id ? "dragging" : "",
                        ].join(" ").trim() || undefined}
                      >
                        <div
                          className={[
                            "song-row",
                            song.id === selectedSong?.id ? "active" : "",
                            isPlayingSong ? "playing" : "",
                          ].join(" ").trim()}
                          title="Dois cliques para tocar este louvor"
                          onDoubleClick={(event) => {
                            // Botões de ação (tocar/subir/descer) não viram
                            // play duplo; um clique continua só selecionando.
                            if ((event.target as HTMLElement).closest(
                              "[data-playlist-action]",
                            )) return;
                            void playPlaylistSong(song, {
                              project: projectedSongId !== null || followMusic,
                            });
                          }}
                        >
                          <span className="drag-handle" aria-hidden="true"
                            title={searching
                              ? "Limpe a pesquisa para arrastar"
                              : "Arraste para reorganizar a sequência"}>
                            ⠿
                          </span>
                          <span className="song-position" aria-label={`Posição ${song.position}`}>
                            {song.position}
                          </span>
                          <button
                            type="button"
                            className="song-row-select"
                            onClick={() => selectPlaylistSong(song)}
                          >
                            <span className="song-row-main">
                              <strong>{song.title}</strong>
                              <small>
                                {song.artist || "Artista não informado"}
                                {song.duration_seconds
                                  ? ` · ${formatTime(song.duration_seconds)}`
                                  : ""}
                                {isPlayingSong ? " · tocando agora" : ""}
                              </small>
                            </span>
                          </button>
                          <span className={`lyric-status ${status.kind}`}>
                            {status.label}
                          </span>
                          <div className="row song-row-actions">
                            <button data-playlist-action className="button small"
                              disabled={spotifySectionBusy}
                              title={`Tocar “${song.title}”`}
                              onClick={() => void playPlaylistSong(song)}>
                              Tocar
                            </button>
                            <button data-playlist-action className="button secondary small"
                              aria-label={`Mover ${song.title} para cima`}
                              title="Mover para cima na playlist"
                              disabled={searching || song.position === 1}
                              onClick={() => movePlaylistSong(song.id, -1)}>
                              ↑
                            </button>
                            <button data-playlist-action className="button secondary small"
                              aria-label={`Mover ${song.title} para baixo`}
                              title="Mover para baixo na playlist"
                              disabled={searching || song.position === playlist.length}
                              onClick={() => movePlaylistSong(song.id, 1)}>
                              ↓
                            </button>
                          </div>
                        </div>
                      </li>
                    );
                  })}
                </ul>
              ) : playlist.length ? (
                <p className="hint">
                  Nenhum louvor encontrado para essa pesquisa. Limpe a
                  pesquisa para ver a sequência completa.
                </p>
              ) : (
                <p className="hint">
                  Playlist vazia. Pesquise no Spotify ao lado e use
                  “Usar no louvor” — o louvor entra no fim da sequência — ou
                  cadastre manualmente no fim desta sub-aba.
                </p>
              )}
              <div className="library-add">
                <h4 className="subsection-title">Adicionar da biblioteca</h4>
                <div className="row wrap">
                  <label className="grow">Louvor
                    <select value={librarySongId}
                      onChange={(e) => setLibrarySongId(e.target.value)}
                      aria-label="Louvor da biblioteca">
                      <option value="">Escolha um louvor…</option>
                      {songs.map((song) => (
                        <option key={song.id} value={song.id}>
                          {song.title}{song.artist ? ` — ${song.artist}` : ""}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label className="grow">Para a playlist
                    <select
                      value={libraryTargetPlaylistId || activePlaylist?.id || ""}
                      onChange={(e) => setLibraryTargetPlaylistId(e.target.value)}
                      aria-label="Playlist de destino">
                      {savedPlaylists.map((item) => (
                        <option key={item.id} value={item.id}>{item.name}</option>
                      ))}
                    </select>
                  </label>
                  <button className="button secondary small"
                    disabled={playlistBusy || !librarySongId}
                    onClick={() => void addLibrarySongToPlaylist()}>
                    Adicionar
                  </button>
                </div>
              </div>
              {selectedSong && (
                <div className="row wrap">
                  <button className="button small" disabled={spotifySectionBusy}
                    onClick={() => void playPlaylistSong(selectedSong)}>
                    Tocar este louvor
                  </button>
                  <button className="button secondary small" onClick={() => {
                    setSearchForm({ title: selectedSong.title, artist: selectedSong.artist, duration: "" });
                    openLetraSection();
                  }}>Buscar letra</button>
                  <button className="button secondary small"
                    disabled={!activePlaylist?.song_ids.includes(selectedSong.id)}
                    title="Sai só desta playlist; continua na biblioteca"
                    onClick={() => void removeSongFromActivePlaylist(selectedSong)}>
                    Remover desta playlist
                  </button>
                </div>
              )}
            </LouvorSection>
            </div>
            <LouvorSection
              title="Letra sincronizada e ajuste"
              open={louvorSections.letra}
              onToggle={() => toggleSection("letra")}
              badge={selectedSong ? (
                <span className="section-count">
                  {lines.length ? `${lines.length} linhas` : "sem letra"}
                </span>
              ) : undefined}
            >
              <h4 className="subsection-title">Buscar letra sincronizada na LRCLIB</h4>
              <div className="form-grid">
                <label>Título<input value={searchForm.title} placeholder={selectedSong?.title} onChange={(e) => setSearchForm({ ...searchForm, title: e.target.value })} /></label>
                <label>Artista<input value={searchForm.artist} placeholder={selectedSong?.artist} onChange={(e) => setSearchForm({ ...searchForm, artist: e.target.value })} /></label>
                <label>Duração (segundos)<input type="number" min="1" value={searchForm.duration} onChange={(e) => setSearchForm({ ...searchForm, duration: e.target.value })} /></label>
              </div>
              <div className="row wrap">
                <button className="button secondary" disabled={!selectedSong}
                  onClick={() => void toggleTransport()}>
                  {playing ? "Pausar teste" : "Testar sincronia"}
                </button>
                <button className="button secondary" onClick={() => void searchLyrics()}>Buscar LRC</button>
                <button className="button" onClick={() => void autoMatch()}>Busca automática (aplica se ≥ 85%)</button>
              </div>
              <ul className="candidate-list">
                {candidates.map((candidate, index) => (
                  <li key={`${candidate.external_id ?? index}`}>
                    <div>
                      <strong>{candidate.title} — {candidate.artist}</strong>
                      <small>
                        {candidate.confidence}% de confiança · {candidate.synced ? "sincronizada" : "sem sincronia"}
                        {candidate.duration_seconds ? ` · ${formatTime(candidate.duration_seconds)}` : ""}
                        {candidate.reasons.length ? ` · ${candidate.reasons.join(", ")}` : ""}
                      </small>
                    </div>
                    <button className="button secondary small" onClick={() => void applyCandidate(candidate)}>Aplicar</button>
                  </li>
                ))}
              </ul>
            
              <h4 className="subsection-title">Karaokê e ajuste prévio de sincronia</h4>
              <p className="hint">
                Use “Testar sincronia” acima; selecione a linha e
                pressione <strong>M</strong> no instante certo para marcar.
                <strong> Dois cliques numa linha para tocar a partir dela.</strong>
              </p>
              <ol className="lines">
                {lines.map((line, index) => (
                  <li key={`${line.position}-${line.start_seconds}`}>
                      <button
                        className={index === lineIndex && !beforeFirstLine ? "line active" : "line"}
                        title="Dois cliques para tocar a partir desta linha"
                        onClick={() => seekLine(index)}
                        onDoubleClick={() => void playFromLine(index)}
                      >
                      <time>{formatTime(line.start_seconds)}</time><span>{line.text}</span>
                    </button>
                  </li>
                ))}
              </ol>
              <div className="form-grid">
                <label>Offset fino (segundos)
                  <input type="number" step="0.1" value={offset} onChange={(e) => setOffset(Number(e.target.value))} />
                </label>
                <label>Deslocar todos os tempos (segundos)
                  <input type="number" step="0.1" value={shift} onChange={(e) => setShift(Number(e.target.value))} />
                </label>
                <label>Escala proporcional
                  <input type="number" step="0.01" min="0.5" max="2" value={scale} onChange={(e) => setScale(Number(e.target.value))} />
                </label>
                <label>Linha para marcar com M
                  <input type="number" min="1" max={Math.max(syncLines.length, 1)} value={markIndex + 1}
                    onChange={(e) => setMarkIndex(Math.max(0, Number(e.target.value) - 1))} />
                </label>
              </div>
              <div className="row wrap">
                <button className="button secondary" onClick={() => {
                  setSyncUndo((stack) => [...stack, syncLines]);
                  setSyncLines((value) => value.map((line) => ({
                    ...line, start_seconds: Math.max(0, Number((line.start_seconds + offset).toFixed(2))),
                  })));
                }}>Aplicar offset</button>
                <button className="button secondary" onClick={() => {
                  setSyncUndo((stack) => [...stack, syncLines]);
                  setSyncLines((value) => value.map((line) => ({
                    ...line, start_seconds: Math.max(0, Number((line.start_seconds + shift).toFixed(2))),
                  })));
                }}>Deslocar todos</button>
                <button className="button secondary" onClick={() => {
                  const last = syncLines[syncLines.length - 1]?.start_seconds ?? 0;
                  const suggested = duration && last ? Number((duration / (last + 4)).toFixed(3)) : 1;
                  setScale(suggested);
                  setNotice(`Escala sugerida pela duração: ${suggested}.`);
                }}>Sugerir escala</button>
                <button className="button secondary" onClick={() => {
                  setSyncUndo((stack) => [...stack, syncLines]);
                  setSyncLines((value) => value.map((line) => ({
                    ...line, start_seconds: Number((line.start_seconds * scale).toFixed(2)),
                  })));
                }}>Aplicar escala</button>
                <button className="button secondary" disabled={!syncUndo.length} onClick={() => {
                  const previous = syncUndo[syncUndo.length - 1];
                  setSyncLines(previous);
                  setSyncUndo((stack) => stack.slice(0, -1));
                }}>Desfazer</button>
                <button className="button secondary" onClick={() => {
                  setSyncUndo((stack) => [...stack, syncLines]);
                  setSyncLines(lines.map((line) => ({ start_seconds: line.start_seconds, text: line.text })));
                }}>Restaurar</button>
              </div>
              <div className="sync-lines">
                {syncLines.map((line, index) => (
                  <div className="sync-line" key={index}>
                    <input aria-label={`Tempo da linha ${index + 1}`} type="number" step="0.1" min="0"
                      value={line.start_seconds}
                      onChange={(e) => setSyncLines((value) => value.map((item, i) => (
                        i === index ? { ...item, start_seconds: Number(e.target.value) } : item
                      )))} />
                    <input aria-label={`Texto da linha ${index + 1}`} value={line.text}
                      onChange={(e) => setSyncLines((value) => value.map((item, i) => (
                        i === index ? { ...item, text: e.target.value } : item
                      )))} />
                    <button className="button secondary small" onClick={() => setMarkIndex(index)}>Marcar</button>
                  </div>
                ))}
              </div>
              <ul className="checklist">{syncChecks.map((check) => <li key={check}>{check}</li>)}</ul>
              <button className="button" disabled={!lyric} onClick={() => void saveSync()}>
                Salvar ajuste na biblioteca
              </button>
            
            </LouvorSection>
            <LouvorSection
              title="Cadastro manual / LRC"
              open={louvorSections.cadastro}
              onToggle={() => toggleSection("cadastro")}
            >
              <form className="form" onSubmit={addSong}>
              <div className="form-grid">
                <label>Título<input required value={songForm.title} onChange={(e) => setSongForm({ ...songForm, title: e.target.value })} /></label>
                <label>Artista<input value={songForm.artist} onChange={(e) => setSongForm({ ...songForm, artist: e.target.value })} /></label>
                <label>Álbum<input value={songForm.album} onChange={(e) => setSongForm({ ...songForm, album: e.target.value })} /></label>
                <label>Duração (segundos)<input type="number" min="1" value={songForm.duration} onChange={(e) => setSongForm({ ...songForm, duration: e.target.value })} /></label>
                <label className="wide">Letra em texto ou LRC
                  <textarea rows={6} value={songForm.text} onChange={(e) => setSongForm({ ...songForm, text: e.target.value })}
                    placeholder={"[00:00.00]Primeira linha\n[00:04.00]Segunda linha"} />
                </label>
              </div>
              <button className="button" type="submit">Salvar no fim da playlist</button>
            </form>

            </LouvorSection>
            </>
            )}
          </section>
        )}

        {tab === "biblia" && (
          <section className="panel">
            <h2>Bíblia</h2>
            {bibleCatalog.some(
              (entry) => entry.code === bibleCode && !entry.downloaded,
            ) && (
              <p className="hint" role="status">
                A versão selecionada ainda não foi baixada: use o card
                “Versões livres para download” abaixo das buscas e clique em
                Baixar — depois as buscas funcionam sem internet.
              </p>
            )}
            <div className="card form bible-control">
              <div className="row between wrap">
                <h3>Controle do versículo</h3>
                {passage && (
                  <span className={`bible-control-state${passageIsLive ? " is-live" : ""}`} role="status">
                    {passageIsLive
                      ? "● Ao vivo no datashow"
                      : passageInPreview
                        ? "Na prévia — ainda não está no datashow"
                        : "Selecionado — ainda não está no datashow"}
                  </span>
                )}
              </div>
              {passage ? (
                <>
                  <p className="bible-control-reference">
                    {passage.reference} <span>· {passage.version_name}</span>
                  </p>
                  <p className="bible-control-text">{passage.text}</p>
                </>
              ) : (
                <p className="hint">
                  Nenhum versículo selecionado. Busque por referência ou por
                  texto abaixo e o versículo aparece aqui para projetar e
                  navegar.
                </p>
              )}
              <div className="bible-control-actions">
                <button
                  className="button secondary bible-nav"
                  type="button"
                  disabled={!passage || passageBusy || passage.has_previous === false}
                  title={passage?.mode === "chapter"
                    ? "Capítulo anterior (←)"
                    : "Versículo anterior (←)"}
                  onClick={() => void navigatePassage("previous")}
                >
                  ⏮ {passage?.mode === "chapter" ? "Capítulo anterior" : "Versículo anterior"}
                </button>
                <ProjectButton
                  isLive={passageIsLive}
                  inviteLabel="Projetar versículo"
                  className="bible-project"
                  disabled={!passage || passageBusy}
                  ariaLabel={passageIsLive
                    ? `${passage?.reference} está projetado ao vivo no datashow. `
                      + "Clique para reprojetar."
                    : `Projetar ${passage?.reference ?? "versículo"} ao vivo no datashow`}
                  title={passageIsLive
                    ? "Este versículo está ao vivo no datashow. Anterior/próximo atualiza a leitura no ar."
                    : "Este versículo ainda não está ao vivo. Clique para projetar no datashow."}
                  onClick={() => {
                    if (passage) void publishLive(bibleProjection(passage));
                  }}
                />
                <button
                  className="button secondary bible-nav"
                  type="button"
                  disabled={!passage || passageBusy || passage.has_next === false}
                  title={passage?.mode === "chapter"
                    ? "Próximo capítulo (→)"
                    : "Próximo versículo (→)"}
                  onClick={() => void navigatePassage("next")}
                >
                  {passage?.mode === "chapter" ? "Próximo capítulo" : "Próximo versículo"} ⏭
                </button>
              </div>
              <p className="hint">
                Anterior/próximo anda na sequência bíblica, atravessando
                capítulo e livro — atalhos ← e →. Faixa (ex.: Jo 3:16-17)
                desloca mantendo o tamanho; capítulo inteiro (ex.: Salmos
                23) anda capítulo a capítulo. Com o versículo ao vivo, o
                datashow acompanha a leitura.
              </p>
            </div>
            <div className="bible-search-duo">
              <form className="card form" onSubmit={(event) => { event.preventDefault(); void loadPassage(reference); }}>
                <h3>Buscar por referência</h3>
                <div className="row wrap">
                  <label>Versão
                    <select value={bibleCode} onChange={(e) => setBibleCode(e.target.value)}>
                      <optgroup label="Versões livres e importadas">
                        {bibleCatalog.map((entry) => (
                          <option key={entry.code} value={entry.code}>
                            {entry.name}{entry.downloaded ? "" : " (baixar abaixo)"}
                          </option>
                        ))}
                      </optgroup>
                      {!!apiBible?.versions.length && (
                        <optgroup label="Versões licenciadas — API.Bible">
                          {apiBible.versions.map((version) => (
                            <option key={version.code} value={version.code}>
                              {version.abbreviation ? `${version.abbreviation} — ` : ""}{version.name}
                            </option>
                          ))}
                        </optgroup>
                      )}
                    </select>
                  </label>
                  <label>Referência
                    <input value={reference} onChange={(e) => setReference(e.target.value)} placeholder="Jo 3:16" />
                  </label>
                  <button className="button" type="submit">Buscar</button>
                </div>
                <p className="hint">Exemplos: Jo 3:16 · Salmos 23:1 · 1 Co 13:4-7 · Salmos 23</p>
              </form>
              <form className="card form" onSubmit={async (event) => {
                event.preventDefault();
                try {
                  const results = await api.bibleSearch(bibleCode, verseQuery);
                  setVerseResults(results);
                  reportFums(results[0]?.fums_token);
                  if (results[0]?.cache_expired) {
                    setNotice("Resultados da API.Bible em cache vencido (mais de 30 dias) e sem internet para revalidar.");
                  }
                }
                catch (error) { showError(error); }
              }}>
                <h3>Buscar por texto</h3>
                <div className="row wrap">
                  <label>Trecho<input value={verseQuery} onChange={(e) => setVerseQuery(e.target.value)} placeholder="pastor" /></label>
                  <button className="button" type="submit">Buscar nos versículos</button>
                </div>
                <ul className="candidate-list">
                  {verseResults.map((verse) => (
                    <li key={`${verse.book}-${verse.chapter}-${verse.verse}`}>
                      <div><strong>{verse.reference}</strong><small className="block">{verse.text}</small></div>
                      <button className="button secondary small" type="button"
                        onClick={() => void loadPassage(verse.reference)}>Abrir</button>
                    </li>
                  ))}
                </ul>
              </form>
            </div>

            <div className="card form">
              <h3>Versões livres para download</h3>
              <p className="hint">
                Baixadas sob demanda e guardadas no computador da igreja —
                depois funcionam sem internet. Licença e crédito de cada
                versão aparecem aqui e junto ao versículo projetado.
              </p>
              {bibleCatalog.filter((entry) => entry.kind !== "imported").map((entry) => (
                <div className="row between wrap bible-version-row" key={entry.code}>
                  <div>
                    <strong>{entry.name}</strong>{" "}
                    <span className="bible-badge">{entry.abbreviation ?? entry.code}</span>{" "}
                    <span className="bible-badge">
                      {entry.completeness === "novo-testamento"
                        ? "Novo Testamento"
                        : entry.completeness === "completa+adicionais"
                          ? "Completa + livros adicionais"
                          : "Completa"}
                    </span>
                    {entry.draft && <span className="bible-badge bible-badge-warn">rascunho em revisão</span>}
                    <small className="block">
                      {entry.license_name} · {entry.downloaded
                        ? `${entry.verse_count.toLocaleString("pt-BR")} versículos baixados`
                        : `não baixada${entry.size_label ? ` · ${entry.size_label}` : ""}`}
                    </small>
                    <small className="block">{entry.attribution}</small>
                  </div>
                  {entry.downloaded ? (
                    <button className="button secondary" onClick={async () => {
                      try {
                        await api.removeBible(entry.code);
                        setBibleCatalog(await api.bibleCatalog());
                      } catch (error) { showError(error); }
                    }}>Remover download</button>
                  ) : (
                    <button className="button" disabled={!entry.downloadable} onClick={async () => {
                      setNotice(`Baixando ${entry.name}…`);
                      try {
                        const result = await api.downloadBible(entry.code);
                        setBibleCatalog(await api.bibleCatalog());
                        setNotice(`${entry.name} baixada: ${result.verse_count.toLocaleString("pt-BR")} versículos.`);
                      } catch (error) { showError(error); }
                    }}>Baixar</button>
                  )}
                </div>
              ))}
              <p className="hint">
                Nenhuma tradução licenciada (NVI, ARA, NAA) é embutida ou
                baixada daqui — versões modernas entram pela API.Bible com a
                chave da igreja, logo abaixo.
              </p>
            </div>

            <div className="card form">
              <h3>Versões licenciadas — API.Bible</h3>
              <p className="hint">
                ARA, NAA, NVT, NTLH, ARC e outras versões modernas, pela{" "}
                <a href="https://api.bible" target="_blank" rel="noreferrer">API.Bible</a>{" "}
                (American Bible Society), com a <strong>chave da própria
                igreja</strong> — cada igreja usa a sua conta, sem custo no
                plano Starter para uso não comercial. O texto fica em cache
                local por até {apiBible?.cache_days ?? 30} dias e o crédito
                da editora aparece junto ao versículo projetado.
              </p>
              <ol className="hint bible-steps">
                <li>Crie a conta gratuita em <strong>api.bible</strong> e um aplicativo (uso não comercial).</li>
                <li>No painel, adicione as versões em português que a igreja usa (Starter: até 3 com copyright).</li>
                <li>Gere a chave de API, cole abaixo e clique em Salvar chave.</li>
                <li>Clique em Testar conexão: as versões liberadas entram no seletor das buscas.</li>
              </ol>
              {apiBible?.configured ? (
                <p className="hint" role="status">
                  Chave salva {apiBible.key_masked} — guardada só neste
                  computador. {apiBible.versions.length
                    ? `${apiBible.versions.length} versão(ões) em português carregada(s).`
                    : "Clique em Testar conexão para carregar as versões."}
                  {apiBible.cache_entries
                    ? ` Cache local: ${apiBible.cache_entries} passagem(ns).`
                    : ""}
                </p>
              ) : (
                <p className="hint" role="status">Nenhuma chave salva ainda.</p>
              )}
              {apiBible?.last_error && (
                <p className="hint bible-error" role="alert">{apiBible.last_error}</p>
              )}
              <div className="row wrap">
                <label>Chave da API.Bible
                  <input
                    type="password"
                    autoComplete="off"
                    value={apiBibleKey}
                    onChange={(e) => setApiBibleKey(e.target.value)}
                    placeholder={apiBible?.configured ? "Cole uma nova chave para trocar" : "Cole a chave gerada em api.bible"}
                  />
                </label>
                <button
                  className="button"
                  type="button"
                  disabled={apiBibleBusy || apiBibleKey.trim().length < 8}
                  onClick={async () => {
                    setApiBibleBusy(true);
                    try {
                      setApiBible(await api.saveApiBibleKey(apiBibleKey.trim()));
                      setApiBibleKey("");
                      setNotice("Chave da API.Bible salva neste computador. Agora clique em Testar conexão.");
                    } catch (error) { showError(error); } finally { setApiBibleBusy(false); }
                  }}
                >Salvar chave</button>
                <button
                  className="button secondary"
                  type="button"
                  disabled={apiBibleBusy || !apiBible?.configured}
                  onClick={async () => {
                    setApiBibleBusy(true);
                    setNotice("Testando a conexão com a API.Bible…");
                    try {
                      const status = await api.testApiBible();
                      setApiBible(status);
                      setNotice(status.versions.length
                        ? `API.Bible conectada: ${status.versions.length} versão(ões) em português no seletor das buscas.`
                        : "API.Bible conectada, mas nenhuma versão em português está liberada para esta chave. Adicione versões ao plano em api.bible.");
                    } catch (error) {
                      showError(error);
                      api.apibibleStatus().then(setApiBible).catch(() => undefined);
                    } finally { setApiBibleBusy(false); }
                  }}
                >Testar conexão</button>
                {apiBible?.configured && (
                  <button
                    className="button secondary"
                    type="button"
                    disabled={apiBibleBusy}
                    onClick={async () => {
                      setApiBibleBusy(true);
                      try {
                        setApiBible(await api.removeApiBibleKey());
                        if (bibleCode.startsWith("API:")) setBibleCode("BLIVRE");
                        setNotice("Chave removida. As versões licenciadas e o cache foram apagados deste computador.");
                      } catch (error) { showError(error); } finally { setApiBibleBusy(false); }
                    }}
                  >Remover chave</button>
                )}
              </div>
              {!!apiBible?.versions.length && (
                <ul className="candidate-list">
                  {apiBible.versions.map((version) => (
                    <li key={version.bible_id}>
                      <div>
                        <strong>{version.name}</strong>{" "}
                        <span className="bible-badge">{version.abbreviation || "API.Bible"}</span>
                        {!!version.copyright && (
                          <small className="block">{version.copyright}</small>
                        )}
                      </div>
                      <button
                        className="button secondary small"
                        type="button"
                        onClick={() => {
                          setBibleCode(version.code);
                          setNotice(`${version.abbreviation || version.name} selecionada nas buscas acima.`);
                        }}
                      >Usar nas buscas</button>
                    </li>
                  ))}
                </ul>
              )}
            </div>

            <div className="card form">
              <h3>Importar versão da igreja</h3>
              <p className="hint">
                Arquivo USFX (XML) ou JSON que a igreja possua legalmente.
                Fica guardado só neste computador, nunca é redistribuído.
              </p>
              {bibleCatalog.filter((entry) => entry.kind === "imported").map((entry) => (
                <div className="row between wrap bible-version-row" key={entry.code}>
                  <div>
                    <strong>{entry.name}</strong>{" "}
                    <span className="bible-badge">{entry.abbreviation ?? entry.code}</span>{" "}
                    <span className="bible-badge">
                      {entry.completeness === "novo-testamento"
                        ? "Novo Testamento"
                        : entry.completeness === "completa+adicionais"
                          ? "Completa + livros adicionais"
                          : "Completa"}
                    </span>
                    <small className="block">
                      {entry.license_name} · {entry.verse_count.toLocaleString("pt-BR")} versículos importados
                    </small>
                    <small className="block">{entry.attribution}</small>
                  </div>
                  <button className="button secondary" onClick={async () => {
                    try {
                      await api.removeBible(entry.code);
                      setBibleCatalog(await api.bibleCatalog());
                      if (bibleCode === entry.code) setBibleCode("BLIVRE");
                    } catch (error) { showError(error); }
                  }}>Remover importação</button>
                </div>
              ))}
              <form
                className="form"
                onSubmit={async (event) => {
                  event.preventDefault();
                  if (!importFile) { setNotice("Escolha o arquivo USFX/JSON da versão."); return; }
                  const form = new FormData();
                  form.append("file", importFile);
                  form.append("name", importForm.name);
                  form.append("abbreviation", importForm.abbreviation);
                  form.append("license_name", importForm.license);
                  form.append("attribution", importForm.attribution);
                  form.append("confirm_rights", String(importForm.confirm));
                  try {
                    const result = await api.importBible(form);
                    setBibleCatalog(await api.bibleCatalog());
                    setBibleCode(result.code);
                    setNotice(`${result.name} importada: ${result.verse_count.toLocaleString("pt-BR")} versículos, já selecionada nas buscas.`);
                  } catch (error) { showError(error); }
                }}
              >
                <div className="form-grid">
                  <label>Arquivo USFX/JSON
                    <input
                      type="file"
                      accept=".xml,.usfx,.json"
                      onChange={(e) => setImportFile(e.target.files?.[0] ?? null)}
                    />
                  </label>
                  <label>Nome da versão
                    <input
                      required
                      value={importForm.name}
                      onChange={(e) => setImportForm({ ...importForm, name: e.target.value })}
                      placeholder="Ex.: Almeida Corrigida Fiel"
                    />
                  </label>
                  <label>Sigla
                    <input
                      required
                      value={importForm.abbreviation}
                      onChange={(e) => setImportForm({ ...importForm, abbreviation: e.target.value })}
                      placeholder="Ex.: ACF"
                    />
                  </label>
                  <label>Licença declarada
                    <input
                      value={importForm.license}
                      onChange={(e) => setImportForm({ ...importForm, license: e.target.value })}
                      placeholder="Ex.: Licença da igreja com a editora"
                    />
                  </label>
                  <label className="wide">Crédito exibido na projeção
                    <input
                      value={importForm.attribution}
                      onChange={(e) => setImportForm({ ...importForm, attribution: e.target.value })}
                      placeholder="Ex.: © Editora — usado com permissão"
                    />
                  </label>
                </div>
                <label className="row">
                  <input
                    type="checkbox"
                    checked={importForm.confirm}
                    onChange={(e) => setImportForm({ ...importForm, confirm: e.target.checked })}
                  />
                  Confirmo que a igreja tem direito de usar este arquivo.
                </label>
                <button className="button" type="submit" disabled={!importForm.confirm}>
                  Importar versão
                </button>
              </form>
            </div>


          </section>
        )}

        {tab === "slide" && (
          <section className="panel">
            <div className="row between">
              <h2>Slide inicial de abertura</h2>
              <span className="save-status" role="status">{settingsStatus}</span>
            </div>
            <p className="hint">
              Este é o slide padrão de abertura. Slides individuais da fila têm conteúdo próprio
              e não são alterados aqui.
            </p>
            <div className="card form">
              <div className="form-grid">
                <label>Nome da igreja<input value={settings.churchName}
                  onChange={(e) => setSettings({ ...settings, churchName: e.target.value })} /></label>
                <label>Título<input value={settings.slideTitle}
                  onChange={(e) => setSettings({ ...settings, slideTitle: e.target.value })} /></label>
                <label>Subtítulo<input value={settings.slideSubtitle}
                  onChange={(e) => setSettings({ ...settings, slideSubtitle: e.target.value })} /></label>
                <label>Data<input value={settings.slideDate}
                  onChange={(e) => setSettings({ ...settings, slideDate: e.target.value })} /></label>
                <label className="wide">Lema / texto<input value={settings.slideMotto}
                  onChange={(e) => setSettings({ ...settings, slideMotto: e.target.value })} /></label>
                <label>Fundo do slide
                  <select value={settings.backgrounds.slide}
                    onChange={(e) => setSettings({
                      ...settings, backgrounds: { ...settings.backgrounds, slide: e.target.value },
                    })}>{backgroundOptions}</select>
                </label>
                <label>Alinhamento
                  <select value={settings.align}
                    onChange={(e) => setSettings({ ...settings, align: e.target.value as AppSettings["align"] })}>
                    <option value="left">Esquerda</option><option value="center">Centro</option><option value="right">Direita</option>
                  </select>
                </label>
                <label>Logo da igreja
                  <input type="file" accept="image/png,image/jpeg,image/webp,image/gif" onChange={async (e) => {
                    const file = e.target.files?.[0];
                    if (!file) return;
                    try {
                      const uploaded = await api.uploadMedia(file, "logo");
                      setMedia((items) => [uploaded, ...items]);
                      setSettings((value) => ({ ...value, logoUrl: uploaded.url }));
                    } catch (error) { showError(error); }
                  }} />
                </label>
              </div>
              {settings.logoUrl && (
                <div className="row">
                  <img className="logo-thumb" src={settings.logoUrl} alt="Logo atual" />
                  <button className="button secondary" onClick={() => setSettings({ ...settings, logoUrl: "" })}>
                    Remover logo
                  </button>
                </div>
              )}
              <div className="row wrap">
                <button className="button secondary" onClick={() => setPreview(slideToProjection(slideFromSettings(settings), settings))}>
                  Mostrar na prévia
                </button>
                <button className="button" onClick={() => void publishLive(slideToProjection(slideFromSettings(settings), settings))}>
                  Projetar slide inicial
                </button>
              </div>
            </div>
          </section>
        )}

        {tab === "fundos" && (
          <section className="panel">
            <div className="row between">
              <h2>Fundos</h2>
              <span className="save-status" role="status">{settingsStatus}</span>
            </div>
            <p className="hint">
              Clique num fundo para ver na <strong>prévia</strong> e use os
              botões <strong>Slides</strong>, <strong>Letras</strong> e{" "}
              <strong>Versículos</strong> para aplicar. Os fundos animados
              se movem devagar para não competir com a letra; fundos claros
              ganham um véu mínimo automático para manter a leitura.
            </p>
            <div className="card form">
              <div className="form-grid">
                {(["slide", "lyrics", "bible"] as const).map((target) => (
                  <label key={target}>
                    {target === "slide" ? "Fundo dos slides" : target === "lyrics" ? "Fundo das letras" : "Fundo dos versículos"}
                    <select value={settings.backgrounds[target]}
                      onChange={(e) => {
                        const value = e.target.value;
                        setSettings({
                          ...settings,
                          backgrounds: { ...settings.backgrounds, [target]: value },
                        });
                        setPreview((current) => ({
                          ...current, background: value, veil: settings.veil, blackout: false,
                        }));
                      }}>{backgroundOptions}</select>
                  </label>
                ))}
                <label>Véu de contraste ({settings.veil}%)
                  <input type="range" min="0" max="90" value={settings.veil}
                    onChange={(e) => setSettings({ ...settings, veil: Number(e.target.value) })} />
                </label>
                <label>Velocidade da animação ({settings.backgroundSpeed.toFixed(2).replace(".", ",")}×)
                  <input type="range" min="0" max="2" step="0.05" value={settings.backgroundSpeed}
                    aria-label="Velocidade da animação dos fundos"
                    onChange={(e) => setSettings({
                      ...settings, backgroundSpeed: Number(e.target.value),
                    })} />
                </label>
                <label>Intensidade da animação ({Math.round(settings.backgroundIntensity * 100)}%)
                  <input type="range" min="0.2" max="1.6" step="0.05" value={settings.backgroundIntensity}
                    aria-label="Intensidade da animação dos fundos"
                    onChange={(e) => setSettings({
                      ...settings, backgroundIntensity: Number(e.target.value),
                    })} />
                </label>
                <label>Tamanho da fonte ({settings.fontScale.toFixed(2)}×)
                  <input type="range" min="0.7" max="1.5" step="0.05" value={settings.fontScale}
                    onChange={(e) => setSettings({ ...settings, fontScale: Number(e.target.value) })} />
                </label>
                <label>Enviar fundo próprio
                  <input type="file" accept="image/png,image/jpeg,image/webp,image/gif" onChange={(e) => {
                    const file = e.target.files?.[0];
                    if (file) void uploadBackground(file);
                  }} />
                </label>
              </div>
              <div className="row wrap">
                <button className="button secondary small" onClick={() => setSettings({
                  ...settings, backgroundSpeed: 0.8, backgroundIntensity: 1,
                })}>Movimento padrão (suave)</button>
                <span className="hint">
                  Velocidade 0 congela a animação. O ajuste vale para prévia,
                  ao vivo e datashow, e fica salvo neste computador.
                </span>
              </div>
            </div>

            {BACKGROUND_GROUPS.map((group) => (
              <div className="card form" key={group.kind}>
                <h3>{group.label}</h3>
                <div className="background-grid">
                  {BACKGROUNDS.filter((bg) => bg.kind === group.kind).map((bg) => {
                    const applied = (["slide", "lyrics", "bible"] as const)
                      .filter((target) => settings.backgrounds[target] === bg.id);
                    return (
                      <article
                        key={bg.id}
                        className={`background-card${applied.length ? " applied" : ""}`}
                      >
                        <button
                          type="button"
                          className="background-thumb"
                          aria-label={`Ver ${bg.label} na prévia`}
                          onClick={() => setPreview((current) => ({
                            ...current,
                            mode: "lyrics",
                            current_line: "Grandes coisas fez o Senhor por nós",
                            next_line: "por isso estamos alegres",
                            footer: "",
                            background: bg.id, veil: settings.veil, blackout: false,
                          }))}
                        >
                          <BackgroundLayer
                            background={bg.id}
                            speed={settings.backgroundSpeed}
                            intensity={settings.backgroundIntensity}
                            thumbnail
                          />
                          <span
                            className="background-thumb-veil"
                            style={{ opacity: Math.min(effectiveVeil(bg.id, settings.veil), 28) / 100 }}
                          />
                          <span className="background-thumb-text">Grandes coisas fez o Senhor</span>
                        </button>
                        <div className="background-meta">
                          <strong>{bg.label}</strong>
                          <span className="mood-chip">{bg.mood}</span>
                        </div>
                        {applied.length > 0 && (
                          <small className="background-applied">
                            Em uso: {applied.map((target) => (
                              target === "slide" ? "slides"
                                : target === "lyrics" ? "letras" : "versículos"
                            )).join(", ")}
                          </small>
                        )}
                        <div className="row wrap background-apply">
                          {(["slide", "lyrics", "bible"] as const).map((target) => (
                            <button
                              key={target}
                              type="button"
                              className={`button small ${settings.backgrounds[target] === bg.id ? "" : "secondary"}`}
                              aria-pressed={settings.backgrounds[target] === bg.id}
                              onClick={() => {
                                setSettings({
                                  ...settings,
                                  backgrounds: { ...settings.backgrounds, [target]: bg.id },
                                });
                                setPreview((current) => ({
                                  ...current, background: bg.id,
                                  veil: settings.veil, blackout: false,
                                }));
                              }}
                            >
                              {target === "slide" ? "Slides" : target === "lyrics" ? "Letras" : "Versículos"}
                            </button>
                          ))}
                        </div>
                      </article>
                    );
                  })}
                </div>
              </div>
            ))}

            <div className="card form">
              <h3>Meus fundos</h3>
              {media.filter((m) => m.kind === "background").length === 0 ? (
                <p className="hint">
                  Nenhum fundo próprio ainda. Envie uma imagem no campo
                  “Enviar fundo próprio” acima; ela fica salva neste
                  computador e aparece aqui e nos seletores.
                </p>
              ) : (
                <div className="background-grid">
                  {media.filter((m) => m.kind === "background").map((m) => (
                    <article className="background-card" key={m.id}>
                      <button
                        type="button"
                        className="background-thumb"
                        aria-label={`Ver ${m.name} na prévia`}
                        onClick={() => setPreview((current) => ({
                          ...current, background: m.url,
                          veil: settings.veil, blackout: false,
                        }))}
                      >
                        <BackgroundLayer background={m.url} thumbnail />
                        <span
                          className="background-thumb-veil"
                          style={{ opacity: settings.veil / 100 }}
                        />
                        <span className="background-thumb-text">Grandes coisas fez o Senhor</span>
                      </button>
                      <div className="background-meta"><strong>{m.name}</strong></div>
                      <div className="row wrap background-apply">
                        {(["slide", "lyrics", "bible"] as const).map((target) => (
                          <button
                            key={target}
                            type="button"
                            className={`button small ${settings.backgrounds[target] === m.url ? "" : "secondary"}`}
                            aria-pressed={settings.backgrounds[target] === m.url}
                            onClick={() => setSettings({
                              ...settings,
                              backgrounds: { ...settings.backgrounds, [target]: m.url },
                            })}
                          >
                            {target === "slide" ? "Slides" : target === "lyrics" ? "Letras" : "Versículos"}
                          </button>
                        ))}
                        <button className="button danger small" onClick={async () => {
                          try {
                            await api.deleteMedia(m.id);
                            setMedia((items) => items.filter((value) => value.id !== m.id));
                          } catch (error) { showError(error); }
                        }}>Remover</button>
                      </div>
                    </article>
                  ))}
                </div>
              )}
            </div>
          </section>
        )}

        {tab === "config" && (
          <section className="panel">
            <div className="row between wrap">
              <h2>Configurações</h2>
              <span className={spotify?.connected ? "status online" : "status offline"}>
                {spotify?.connected
                  ? `Spotify conectado${spotify.account ? ` — ${spotify.account.display_name}` : ""}`
                  : "Spotify desconectado"}
              </span>
            </div>

            <div className="card form">
              <div className="row between wrap">
                <h3>Letra do louvor</h3>
                <span className="save-status" role="status">{settingsStatus}</span>
              </div>
              <label>Adiantamento da letra (segundos)
                <input
                  type="number" min="-2" max="2" step="0.1"
                  value={lyricLead}
                  onChange={(e) => setSettings({
                    ...settings,
                    lyricLeadSeconds: clampLyricLead(e.target.value),
                  })}
                />
              </label>
              <label>
                {lyricLead > 0
                  ? `A letra aparece ${formatSecondsPt(lyricLead)}s antes da voz`
                  : lyricLead < 0
                    ? `A letra aparece ${formatSecondsPt(Math.abs(lyricLead))}s depois da voz`
                    : "A letra aparece junto com a voz (sem adiantamento)"}
                <input
                  type="range" min="-2" max="2" step="0.1"
                  value={lyricLead}
                  aria-label="Adiantamento da letra em segundos"
                  onChange={(e) => setSettings({
                    ...settings,
                    lyricLeadSeconds: clampLyricLead(e.target.value),
                  })}
                />
              </label>
              <p className="hint">
                Vale para <strong>todos os louvores</strong>, no acompanhamento
                automático e no “Testar sincronia”.{" "}
                <strong>Positivo adianta</strong> (a linha entra antes da voz,
                para a igreja ler a tempo); <strong>negativo atrasa</strong>.
                O padrão é <strong>0,5s</strong>. Salva automaticamente e
                reflete na hora, mesmo com um louvor projetado.
              </p>
              <p className="hint">
                Este adiantamento <strong>soma</strong> com o ajuste individual
                de cada louvor (offset/escala em “Letra sincronizada e
                ajuste”). Se você já aplicou −0,5s manualmente num louvor, ele
                ficará 1,0s adiantado no total — desfaça o ajuste individual
                dele para ficar só com o global.
              </p>
              <div className="row wrap">
                <button className="button secondary"
                  onClick={() => setSettings({ ...settings, lyricLeadSeconds: 0.5 })}>
                  Voltar a 0,5s
                </button>
                <button className="button secondary"
                  onClick={() => setSettings({ ...settings, lyricLeadSeconds: 0 })}>
                  Zerar
                </button>
              </div>
            </div>

            <div className="card form">
              <h3>Conectar o Spotify</h3>
              <p className="hint">
                A integração traz as bibliotecas e playlists da conta e mostra a
                reprodução atual. Ela usa o fluxo oficial com PKCE: nenhum
                segredo é pedido nem guardado, e os tokens ficam só neste
                computador.
              </p>
              <ol className="steps">
                <li>
                  Crie um app em{" "}
                  <a href="https://developer.spotify.com/dashboard" target="_blank" rel="noreferrer">
                    developer.spotify.com/dashboard
                  </a>{" "}
                  (pode ser um app só para a igreja).
                </li>
                <li>
                  No app, cadastre esta <strong>Redirect URI</strong> exatamente assim
                  (o Spotify não aceita “localhost”):
                </li>
              </ol>
              <div className="code-row">
                <code>{spotify?.redirect_uri ?? "http://127.0.0.1:8080/api/spotify/callback"}</code>
                <button
                  className="button secondary small"
                  onClick={async () => {
                    const uri = spotify?.redirect_uri
                      ?? "http://127.0.0.1:8080/api/spotify/callback";
                    try { await navigator.clipboard.writeText(uri); }
                    catch { /* área de transferência indisponível */ }
                    setRedirectCopied(true);
                    window.setTimeout(() => setRedirectCopied(false), 2000);
                  }}
                >{redirectCopied ? "Copiado" : "Copiar"}</button>
              </div>
              <ol className="steps" start={3}>
                <li>Cole o <strong>Client ID</strong> do app abaixo e salve.</li>
                <li>
                  Clique em <strong>Conectar Spotify</strong> e aprove o acesso.
                  Para o retorno funcionar, abra o operador por{" "}
                  <strong>http://127.0.0.1:8080</strong>.
                </li>
              </ol>
              <div className="row wrap">
                <label className="grow">Client ID do app no Spotify
                  <input
                    value={clientId}
                    onChange={(e) => setClientId(e.target.value)}
                    placeholder="Cole aqui o Client ID"
                    autoComplete="off"
                    spellCheck={false}
                  />
                </label>
                <button className="button secondary" disabled={spotifyBusy || !clientId.trim()}
                  onClick={() => void saveClientId()}>
                  Salvar Client ID
                </button>
                <button className="button" disabled={spotifyBusy || !clientId.trim()}
                  onClick={() => void connectSpotify()}>
                  {spotify?.connected ? "Reconectar Spotify" : "Conectar Spotify"}
                </button>
                {spotify?.connected && (
                  <button className="button danger" disabled={spotifyBusy} onClick={async () => {
                    try {
                      stopDatashowPlayer();
                      setSpotify(await api.spotifyDisconnect());
                      setSpotifyLibrary(null);
                      setNotice("Spotify desconectado e tokens apagados deste computador.");
                    } catch (error) { showError(error); }
                  }}>Desconectar</button>
                )}
              </div>
              {spotify?.connected && spotify.account && (
                <p className="hint">
                  Conta <strong>{spotify.account.display_name}</strong>
                  {spotify.account.product
                    ? ` · plano ${spotify.account.product === "premium" ? "Premium" : spotify.account.product}`
                    : ""}
                  {spotify.granted_scopes.length
                    ? ` · ${spotify.granted_scopes.length} permissões concedidas`
                    : ""}
                </p>
              )}
              {spotifyNeedsReconnect && (
                <div className="alert" role="alert">
                  <strong>
                    Para tocar neste navegador, reconecte o Spotify uma vez
                    para autorizar o player.
                  </strong>
                  <span>
                    A conexão atual não tem a permissão de streaming do
                    player CultoNaTela. Reconectar usa o mesmo Client ID e não
                    apaga biblioteca, slides nem a fila.
                  </span>
                  <div className="row wrap">
                    <button className="button" disabled={spotifyBusy}
                      onClick={() => void connectSpotify()}>
                      Reconectar Spotify
                    </button>
                  </div>
                </div>
              )}
              {spotify?.connected && !spotifyNeedsReconnect && (
                <p className="hint">
                  Player CultoNaTela autorizado: na aba Louvor, toque em
                  “Ativar player CultoNaTela” para tocar neste navegador
                  (exige Premium e Chrome ou Edge).
                </p>
              )}
              {spotify?.last_error && (
                <div className="alert" role="alert">{spotify.last_error}</div>
              )}
            </div>

            <div className="card form">
              <div className="row between wrap">
                <h3>Biblioteca da conta</h3>
                <button className="button" disabled={spotifyBusy || !spotify?.connected}
                  onClick={() => void testSpotifyLibrary()}>
                  {spotifyBusy ? "Consultando…" : "Testar conexão / atualizar biblioteca"}
                </button>
              </div>
              {!spotify?.connected && (
                <p className="hint">
                  Nenhuma conta conectada ainda. Depois de conectar, este botão
                  busca playlists, músicas curtidas, álbuns salvos, artistas
                  seguidos e a reprodução atual direto da sua conta.
                </p>
              )}
              {spotify?.connected && !spotifyLibrary && (
                <p className="hint">
                  Conta conectada. Toque em “Testar conexão / atualizar
                  biblioteca” para ver o resumo da conta aqui.
                </p>
              )}
              {spotifyLibrary && (
                <>
                  <div className="stat-grid">
                    <div className="stat">
                      <strong>{spotifyLibrary.playlists_total}</strong>
                      <span>Playlists</span>
                    </div>
                    <div className="stat">
                      <strong>{spotifyLibrary.liked_tracks_total}</strong>
                      <span>Músicas curtidas</span>
                    </div>
                    <div className="stat">
                      <strong>{spotifyLibrary.saved_albums_total}</strong>
                      <span>Álbuns salvos</span>
                    </div>
                    <div className="stat">
                      <strong>{spotifyLibrary.followed_artists_total}</strong>
                      <span>Artistas seguidos</span>
                    </div>
                  </div>
                  {spotifyLibrary.now_playing ? (
                    <p className="hint">
                      {spotifyLibrary.now_playing.is_playing ? "Tocando agora" : "Pausado"}
                      {spotifyLibrary.now_playing.track
                        ? `: ${spotifyLibrary.now_playing.track}` : ""}
                      {spotifyLibrary.now_playing.artists
                        ? ` — ${spotifyLibrary.now_playing.artists}` : ""}
                      {spotifyLibrary.now_playing.device
                        ? ` · dispositivo ${spotifyLibrary.now_playing.device}` : ""}
                    </p>
                  ) : (
                    <p className="hint">
                      Nenhuma reprodução ativa agora. Comandos de player exigem
                      conta Premium e um dispositivo ativo no Spotify.
                    </p>
                  )}
                  <ul className="candidate-list">
                    {spotifyLibrary.playlists.map((playlist) => (
                      <li key={playlist.name}>
                        <div>
                          <strong>{playlist.name}</strong>
                          <small className="block">
                            {playlist.tracks} faixas · {playlist.public ? "pública" : "privada"}
                          </small>
                        </div>
                      </li>
                    ))}
                  </ul>
                  {spotifyLibrary.warnings.map((warning) => (
                    <div className="alert" role="alert" key={warning}>{warning}</div>
                  ))}
                </>
              )}
            </div>

            <div className="card form">
              <h3>Atualizações do CultoNaTela</h3>
              <p className="hint">
                Versão instalada: <strong>v{updateInfo?.current_version ?? "…"}</strong>.
                A plataforma verifica sozinha, ao abrir e a cada 6 horas, se
                há versão nova publicada no GitHub — mas{" "}
                <strong>nunca instala sem o seu clique</strong>, para não
                interromper um culto. Ao atualizar, ela faz backup
                automático, preserva todos os dados (playlists, letras,
                slides, Bíblias e conexões) e volta sozinha para a versão
                anterior se algo não subir.
              </p>
              {updateInfo?.last_checked_at && (
                <p className="hint">
                  Última verificação:{" "}
                  {new Date(updateInfo.last_checked_at).toLocaleString("pt-BR")}
                  {updateInfo.latest_version
                    ? ` · versão mais recente publicada: v${updateInfo.latest_version}`
                    : ""}
                </p>
              )}
              {updateInfo?.check_error && (
                <div className="alert" role="alert">{updateInfo.check_error}</div>
              )}
              {updateInfo?.state_message && (
                <p className="hint">{updateInfo.state_message}</p>
              )}
              {updateInfo?.update_available ? (
                <>
                  <div className="alert" role="alert">
                    <strong>Nova versão disponível: v{updateInfo.latest_version}</strong>
                    {updateInfo.release_notes && (
                      <span style={{ whiteSpace: "pre-wrap" }}>
                        {updateInfo.release_notes}
                      </span>
                    )}
                  </div>
                  <div className="row wrap">
                    <button className="button" disabled={updateBusy}
                      onClick={() => void applyUpdate()}>
                      {updateBusy ? "Atualizando…" : `Atualizar agora para a v${updateInfo.latest_version}`}
                    </button>
                    {updateInfo.release_url && (
                      <a className="button secondary" href={updateInfo.release_url}
                        target="_blank" rel="noreferrer">
                        Ver no GitHub
                      </a>
                    )}
                  </div>
                </>
              ) : (
                <div className="row wrap">
                  <button className="button secondary" disabled={updateBusy}
                    onClick={async () => {
                      setUpdateBusy(true);
                      try { setUpdateInfo(await api.checkUpdate()); }
                      catch (error) { showError(error); }
                      finally { setUpdateBusy(false); }
                    }}>
                    {updateBusy ? "Verificando…" : "Verificar agora"}
                  </button>
                </div>
              )}
            </div>

            <div className="card form">
              <h3>Backup e restauração</h3>
              <p className="hint">
                O backup guarda <strong>tudo da pasta data/</strong>:
                configurações, slides, playlists, letras, Bíblias baixadas,
                fundos enviados e as conexões. Por isso ele{" "}
                <strong>contém a conexão do Spotify e a chave da API.Bible</strong>:
                guarde o arquivo como credencial, fora do computador da igreja
                (pendrive ou nuvem pessoal).
              </p>
              <div className="row wrap">
                <button className="button" disabled={backupBusy}
                  onClick={() => void downloadBackup()}>
                  {backupBusy ? "Gerando…" : "Baixar backup agora"}
                </button>
              </div>
              <label>Restaurar de um arquivo de backup
                <input
                  type="file" accept=".zip,application/zip"
                  disabled={backupBusy}
                  onChange={(e) => void inspectRestoreFile(e.target.files?.[0] ?? null)}
                />
              </label>
              {restoreManifest && (
                <div className="alert" role="alert">
                  <strong>
                    Backup de {new Date(restoreManifest.created_at).toLocaleString("pt-BR")}
                    {" "}· versão {restoreManifest.app_version}
                  </strong>
                  <span>
                    Restaurar substitui configurações, slides, playlists,
                    letras e conexões atuais. Antes, a plataforma grava um
                    backup automático do estado atual em data/backups/.
                  </span>
                  <div className="row wrap">
                    <button className="button danger" disabled={backupBusy}
                      onClick={() => void confirmRestoreBackup()}>
                      Restaurar este backup
                    </button>
                    <button className="button secondary" disabled={backupBusy}
                      onClick={() => { setRestoreFile(null); setRestoreManifest(null); }}>
                      Cancelar
                    </button>
                  </div>
                </div>
              )}
            </div>

            <div className="card form">
              <h3>Sobre letras e projeção</h3>
              <p className="hint">
                A API do Spotify não entrega letras. O Spotify entra aqui para
                biblioteca, playlists e reprodução; a projeção sincronizada
                continua usando letras que a igreja tem direito de usar, da
                biblioteca local e dos arquivos LRC. Nenhum áudio do Spotify é
                baixado, capturado ou analisado. O player CultoNaTela é o
                player oficial do Spotify no navegador e exige Premium.
              </p>
            </div>
          </section>
        )}
        </main>
      </section>
    </div>
  );
}

export default function App() {
  const isProjection = window.location.pathname.startsWith("/projecao");
  useEffect(() => {
    document.title = isProjection ? "CultoNaTela" : "CultoNaTela · Operador";
  }, [isProjection]);
  return isProjection ? <ProjectionView /> : <OperatorView />;
}
