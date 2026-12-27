from typing import Any

import httpx

from app.core.config import get_settings
from app.services.lyrics.matching import LyricCandidate, SongIdentity, rank_candidates


async def search_synced_lyrics(target: SongIdentity) -> list[dict[str, Any]]:
    """Busca candidatas na LRCLIB e devolve a lista já pontuada."""

    settings = get_settings()
    params = {"track_name": target.title, "artist_name": target.artist}
    async with httpx.AsyncClient(timeout=15) as client:
        response = await client.get(f"{settings.lrclib_base_url}/search", params=params)
        response.raise_for_status()
        payload = response.json()

    candidates: list[LyricCandidate] = []
    raw_by_id: dict[str, dict[str, Any]] = {}
    for item in payload if isinstance(payload, list) else []:
        external_id = str(item.get("id")) if item.get("id") is not None else None
        if external_id:
            raw_by_id[external_id] = item
        candidates.append(
            LyricCandidate(
                title=item.get("trackName") or "",
                artist=item.get("artistName") or "",
                album=item.get("albumName") or "",
                duration_seconds=item.get("duration"),
                synced=bool(item.get("syncedLyrics")),
                source="lrclib",
                external_id=external_id,
            )
        )

    results: list[dict[str, Any]] = []
    for scored in rank_candidates(target, candidates):
        raw = raw_by_id.get(scored.candidate.external_id or "", {})
        results.append(
            {
                "title": scored.candidate.title,
                "artist": scored.candidate.artist,
                "album": scored.candidate.album,
                "duration_seconds": scored.candidate.duration_seconds,
                "synced": scored.candidate.synced,
                "confidence": scored.confidence,
                "reasons": list(scored.reasons),
                "external_id": scored.candidate.external_id,
                "synced_lyrics": raw.get("syncedLyrics") or "",
                "plain_lyrics": raw.get("plainLyrics") or "",
            }
        )
    return results
