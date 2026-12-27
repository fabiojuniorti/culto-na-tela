import type { LyricLine, Song, SpotifyTrack } from "./api";

/**
 * Acompanhamento automático da letra (karaokê).
 *
 * A linha projetada é derivada da posição da música tocando no Spotify e
 * dos tempos das linhas LRC da biblioteca local, aplicando o perfil de
 * sincronia salvo (escala e offset) e o adiantamento global da letra
 * (positivo = linha aparece antes da voz). A letra continua vindo da biblioteca
 * local/LRCLIB — a API do Spotify não entrega letras.
 */

/** Normaliza título/artista para casar faixa e louvor sem acento/caixa. */
export function normalizeName(value: string): string {
  return value
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    // Remove sufixos entre colchetes/parênteses: "[Ao Vivo]", "(Live)"…
    .replace(/\[[^\]]*\]/g, " ")
    .replace(/\([^)]*\)/g, " ")
    .replace(/[^a-z0-9]+/g, " ")
    .trim()
    .replace(/\s+/g, " ");
}

/** Como a faixa tocando casou com o louvor: pelo id ou pelos metadados. */
export type TrackMatchKind = "id" | "metadata";

/** Artistas individuais normalizados ("A, B & C" → ["a", "b", "c"]). */
function artistParts(value: string): string[] {
  return value
    .split(/[,;&]|\bfeat\.?\b|\bft\.?\b|\bcom\b/i)
    .map((part) => normalizeName(part))
    .filter(Boolean);
}

function artistsCompatible(songArtist: string, trackArtists: string): boolean {
  const songParts = artistParts(songArtist);
  const trackParts = artistParts(trackArtists);
  if (!songParts.length || !trackParts.length) return true;
  return songParts.some((songPart) => trackParts.some(
    (trackPart) => trackPart.includes(songPart) || songPart.includes(trackPart),
  ));
}

function durationsCompatible(song: Song, track: SpotifyTrack): boolean {
  const trackSeconds = track.duration_seconds
    ?? (track.duration_ms > 0 ? track.duration_ms / 1000 : null);
  if (!song.duration_seconds || !trackSeconds) return true;
  const tolerance = Math.max(4, song.duration_seconds * 0.015);
  return Math.abs(song.duration_seconds - trackSeconds) <= tolerance;
}

/**
 * A faixa tocando corresponde a este louvor da biblioteca?
 * Casa pelo id exato OU por título + artista normalizados com duração
 * compatível: a mesma música pode existir no Spotify como single, faixa
 * de álbum e versão ao vivo, cada uma com um id — importar de uma e tocar
 * outra não pode congelar a letra nem gerar o aviso "a música é outra"
 * com título/artista iguais na tela. Casamento por metadados devolve
 * "metadata" para o operador atualizar o external_id do louvor.
 */
export function trackMatchKind(song: Song, track: SpotifyTrack): TrackMatchKind | null {
  if (song.external_id && (
    song.external_id === track.id
    || track.uri === `spotify:track:${song.external_id}`
  )) {
    return "id";
  }
  const title = normalizeName(song.title);
  if (!title || title !== normalizeName(track.title)) return null;
  if (!artistsCompatible(song.artist, track.artists)) return null;
  if (!durationsCompatible(song, track)) return null;
  return "metadata";
}

export function trackMatchesSong(song: Song, track: SpotifyTrack): boolean {
  return trackMatchKind(song, track) !== null;
}

/**
 * Tempo efetivo de uma linha: perfil de sincronia do louvor (escala/offset)
 * menos o adiantamento global. Positivo adianta (entra antes da voz),
 * negativo atrasa; nunca abaixo de zero (primeira linha/introdução).
 */
export function effectiveLineStart(
  line: LyricLine,
  scale: number,
  offsetSeconds: number,
  leadSeconds = 0,
): number {
  const safeScale = scale > 0 ? scale : 1;
  const safeLead = Number.isFinite(leadSeconds) ? leadSeconds : 0;
  return Math.max(0, safeScale * line.start_seconds + offsetSeconds - safeLead);
}

/**
 * Índice da linha atual para uma posição da música.
 * Retorna -1 antes da primeira linha (introdução instrumental) e mantém
 * a última linha depois do fim da letra (buracos instrumentais idem:
 * a última linha cantada continua na tela até a próxima entrar).
 */
export function lineIndexAt(
  lines: LyricLine[],
  positionSeconds: number,
  scale: number,
  offsetSeconds: number,
  leadSeconds = 0,
): number {
  let index = -1;
  lines.forEach((line, i) => {
    if (positionSeconds >= effectiveLineStart(line, scale, offsetSeconds, leadSeconds)) {
      index = i;
    }
  });
  return index;
}
