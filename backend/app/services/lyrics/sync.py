from dataclasses import dataclass


@dataclass(frozen=True)
class Anchor:
    """Um ponto conferido: tempo no LRC -> tempo real na música."""

    source_seconds: float
    target_seconds: float


@dataclass(frozen=True)
class SyncCorrection:
    scale: float = 1.0
    offset_seconds: float = 0.0

    def apply(self, seconds: float) -> float:
        return max(0.0, round(self.scale * seconds + self.offset_seconds, 3))

    def apply_many(self, values: list[float]) -> list[float]:
        return [self.apply(value) for value in values]


def fit_correction(anchors: list[Anchor]) -> SyncCorrection:
    """Estima ``tempo_real = escala * tempo_lrc + offset``.

    Com uma âncora, corrige só o deslocamento. Com duas ou mais, usa
    regressão linear simples para também corrigir drift/duração diferente.
    """

    if not anchors:
        return SyncCorrection()
    if len(anchors) == 1:
        anchor = anchors[0]
        offset = anchor.target_seconds - anchor.source_seconds
        return SyncCorrection(scale=1.0, offset_seconds=offset)

    count = len(anchors)
    mean_source = sum(anchor.source_seconds for anchor in anchors) / count
    mean_target = sum(anchor.target_seconds for anchor in anchors) / count
    denominator = sum((anchor.source_seconds - mean_source) ** 2 for anchor in anchors)
    if denominator == 0:
        return SyncCorrection(scale=1.0, offset_seconds=mean_target - mean_source)

    scale = (
        sum(
            (anchor.source_seconds - mean_source) * (anchor.target_seconds - mean_target)
            for anchor in anchors
        )
        / denominator
    )
    # Evita correções absurdas causadas por marcação errada.
    scale = max(0.5, min(2.0, scale))
    offset = mean_target - scale * mean_source
    return SyncCorrection(scale=round(scale, 6), offset_seconds=round(offset, 3))
