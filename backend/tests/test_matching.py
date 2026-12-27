from app.services.lyrics.matching import LyricCandidate, SongIdentity, rank_candidates


def test_rank_prefers_same_version_and_duration() -> None:
    target = SongIdentity(
        title="Canção da Manhã", artist="Ministério Exemplo", duration_seconds=240
    )
    ranked = rank_candidates(
        target,
        [
            LyricCandidate(
                title="Cancao da Manha (Ao Vivo)",
                artist="Ministério Exemplo",
                duration_seconds=310,
                synced=True,
            ),
            LyricCandidate(
                title="Canção da Manhã",
                artist="Ministério Exemplo",
                duration_seconds=241,
                synced=True,
            ),
        ],
    )
    assert ranked[0].candidate.title == "Canção da Manhã"
    assert ranked[0].confidence >= 85
    assert ranked[0].confidence > ranked[1].confidence
