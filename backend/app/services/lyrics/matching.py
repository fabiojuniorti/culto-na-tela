import re
import unicodedata
from dataclasses import dataclass
from difflib import SequenceMatcher

_LIVE_WORDS = {"ao vivo", "live", "acustico", "acoustic", "remix", "karaoke", "playback"}


@dataclass(frozen=True)
class SongIdentity:
    title: str
    artist: str = ""
    album: str = ""
    duration_seconds: float | None = None


@dataclass(frozen=True)
class LyricCandidate:
    title: str
    artist: str = ""
    album: str = ""
    duration_seconds: float | None = None
    synced: bool = False
    source: str = "lrclib"
    external_id: str | None = None


@dataclass(frozen=True)
class ScoredCandidate:
    candidate: LyricCandidate
    confidence: float
    reasons: tuple[str, ...]


def normalize(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value.casefold())
    without_accents = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9]+", " ", without_accents).strip()


def _similarity(left: str, right: str) -> float:
    if not left or not right:
        return 0.0
    if left == right:
        return 1.0
    return SequenceMatcher(None, left, right).ratio()


def _has_live_marker(value: str) -> bool:
    normalized = normalize(value)
    return any(marker in normalized for marker in _LIVE_WORDS)


def score_candidate(target: SongIdentity, candidate: LyricCandidate) -> ScoredCandidate:
    """Pontua uma candidata de 0 a 100 de forma explicável."""

    reasons: list[str] = []
    title_score = _similarity(normalize(target.title), normalize(candidate.title)) * 45
    artist_score = _similarity(normalize(target.artist), normalize(candidate.artist)) * 30
    album_score = _similarity(normalize(target.album), normalize(candidate.album)) * 10
    score = title_score + artist_score + album_score

    if title_score >= 40:
        reasons.append("título muito próximo")
    if artist_score >= 27:
        reasons.append("artista confere")

    if target.duration_seconds and candidate.duration_seconds:
        difference = abs(target.duration_seconds - candidate.duration_seconds)
        if difference <= 2:
            score += 15
            reasons.append("duração praticamente igual")
        elif difference <= 5:
            score += 11
            reasons.append("duração próxima")
        elif difference <= 15:
            score += 5
            reasons.append("duração razoável")
        else:
            score -= min(20, difference / 3)
            reasons.append("duração bem diferente")
    elif candidate.synced:
        score += 4

    target_live = _has_live_marker(f"{target.title} {target.album}")
    candidate_live = _has_live_marker(f"{candidate.title} {candidate.album}")
    if target_live != candidate_live:
        score -= 12
        reasons.append("versão ao vivo/estúdio divergente")

    if candidate.synced:
        score += 5
        reasons.append("letra sincronizada disponível")
    else:
        score -= 8
        reasons.append("sem sincronia")

    confidence = round(max(0.0, min(100.0, score)), 1)
    return ScoredCandidate(candidate=candidate, confidence=confidence, reasons=tuple(reasons))


def rank_candidates(
    target: SongIdentity, candidates: list[LyricCandidate]
) -> list[ScoredCandidate]:
    return sorted(
        (score_candidate(target, candidate) for candidate in candidates),
        key=lambda item: item.confidence,
        reverse=True,
    )
