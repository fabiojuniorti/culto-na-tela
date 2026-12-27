from app.services.lyrics.sync import Anchor, fit_correction


def test_single_anchor_is_offset_only() -> None:
    correction = fit_correction([Anchor(source_seconds=10, target_seconds=12.5)])
    assert correction.scale == 1.0
    assert correction.offset_seconds == 2.5
    assert correction.apply(20) == 22.5


def test_two_anchors_fit_scale_and_offset() -> None:
    correction = fit_correction(
        [Anchor(source_seconds=0, target_seconds=2), Anchor(source_seconds=100, target_seconds=112)]
    )
    assert correction.scale == 1.1
    assert correction.offset_seconds == 2
    assert correction.apply_many([0, 50, 100]) == [2, 57, 112]
