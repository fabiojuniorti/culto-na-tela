import type { SpotifyTrack } from "./api";

/**
 * Player oficial do Spotify no navegador (Web Playback SDK).
 *
 * Cria o dispositivo "CultoNaTela" na aba do operador, para tocar sem depender
 * do aplicativo do Spotify aberto em outro aparelho. Exige conta Premium e
 * navegador com DRM (Widevine), como Chrome/Edge. O SDK pede o access token
 * via getOAuthToken; quem entrega é o backend local (ver README). A API
 * continua sem entregar letras: a projeção usa a biblioteca local/LRC.
 */

export const SPOTIFY_SDK_URL = "https://sdk.scdn.co/spotify-player.js";

export interface SdkTrack {
  id: string | null;
  uri: string;
  name: string;
  duration_ms: number;
  artists: { name: string }[];
  album: { name: string; images: { url: string }[] };
}

export interface SdkPlaybackState {
  paused: boolean;
  position: number;
  duration: number;
  track_window: { current_track: SdkTrack };
}

export interface SdkError {
  message: string;
}

export interface SpotifySdkPlayer {
  connect: () => Promise<boolean>;
  disconnect: () => void;
  addListener: (
    event: string,
    callback: (payload: never) => void,
  ) => boolean;
  activateElement?: () => Promise<void>;
  togglePlay: () => Promise<void>;
  pause: () => Promise<void>;
  resume: () => Promise<void>;
  previousTrack: () => Promise<void>;
  nextTrack: () => Promise<void>;
  seek: (positionMs: number) => Promise<void>;
  setVolume: (volume: number) => Promise<void>;
}

interface SpotifySdk {
  Player: new (options: {
    name: string;
    getOAuthToken: (callback: (token: string) => void) => void;
    volume?: number;
  }) => SpotifySdkPlayer;
}

declare global {
  interface Window {
    Spotify?: SpotifySdk;
    onSpotifyWebPlaybackSDKReady?: () => void;
  }
}

let sdkPromise: Promise<SpotifySdk> | null = null;

/** Carrega o SDK oficial uma única vez, sob demanda (clique do operador). */
export function loadSpotifySdk(): Promise<SpotifySdk> {
  if (window.Spotify?.Player) return Promise.resolve(window.Spotify);
  if (sdkPromise) return sdkPromise;
  sdkPromise = new Promise<SpotifySdk>((resolve, reject) => {
    const timeout = window.setTimeout(() => {
      sdkPromise = null;
      reject(new Error(
        "O player do Spotify não carregou neste navegador. Use Chrome ou "
        + "Edge atualizados, confira a internet e tente de novo — ou toque "
        + "em um dispositivo externo da lista.",
      ));
    }, 15000);
    window.onSpotifyWebPlaybackSDKReady = () => {
      window.clearTimeout(timeout);
      if (window.Spotify?.Player) resolve(window.Spotify);
      else {
        sdkPromise = null;
        reject(new Error(
          "Este navegador não suporta o player do Spotify (falta DRM/Widevine). "
          + "Use Chrome ou Edge, ou toque em um dispositivo externo da lista.",
        ));
      }
    };
    const script = document.createElement("script");
    script.src = SPOTIFY_SDK_URL;
    script.async = true;
    script.onerror = () => {
      window.clearTimeout(timeout);
      sdkPromise = null;
      reject(new Error(
        "Não foi possível baixar o player oficial do Spotify. Confira a "
        + "internet e tente de novo, ou toque em um dispositivo externo.",
      ));
    };
    document.body.appendChild(script);
  });
  return sdkPromise;
}

/** Converte a faixa do SDK para o formato usado na aba Louvor. */
export function sdkTrackOut(track: SdkTrack): SpotifyTrack {
  return {
    id: track.id ?? "",
    uri: track.uri,
    title: track.name || "Sem título",
    artists: track.artists.map((artist) => artist.name).join(", "),
    album: track.album?.name ?? "",
    duration_ms: track.duration_ms || 0,
    duration_seconds: track.duration_ms ? track.duration_ms / 1000 : null,
    image_url: track.album?.images?.[0]?.url ?? "",
    is_playable: true,
  };
}
