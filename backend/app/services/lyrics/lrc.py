import re
from dataclasses import dataclass

_TIMESTAMP = re.compile(r"\[(\d{1,3}):(\d{2})(?:[.:](\d{1,3}))?\]")
_OFFSET = re.compile(r"\[offset:\s*([+-]?\d+)\s*\]", re.IGNORECASE)


@dataclass(frozen=True)
class ParsedLine:
    start_seconds: float
    text: str


def parse_lrc(raw: str) -> list[ParsedLine]:
    """Converte texto LRC em linhas ordenadas.

    Suporta múltiplos timestamps na mesma linha e a tag ``[offset:]`` em
    milissegundos. Linhas de metadados sem timestamp são ignoradas.
    """

    offset_match = _OFFSET.search(raw)
    offset_seconds = int(offset_match.group(1)) / 1000 if offset_match else 0.0
    parsed: list[ParsedLine] = []

    for raw_line in raw.splitlines():
        timestamps = list(_TIMESTAMP.finditer(raw_line))
        if not timestamps:
            continue
        text = _TIMESTAMP.sub("", raw_line).strip()
        for match in timestamps:
            minutes = int(match.group(1))
            seconds = int(match.group(2))
            fraction_raw = match.group(3) or "0"
            fraction = int(fraction_raw) / (10 ** len(fraction_raw))
            start = max(0.0, minutes * 60 + seconds + fraction + offset_seconds)
            parsed.append(ParsedLine(start_seconds=round(start, 3), text=text))

    return sorted(parsed, key=lambda line: line.start_seconds)


def to_lrc(lines: list[ParsedLine]) -> str:
    output: list[str] = []
    for line in sorted(lines, key=lambda item: item.start_seconds):
        total = max(0.0, line.start_seconds)
        minutes = int(total // 60)
        seconds = total - minutes * 60
        output.append(f"[{minutes:02d}:{seconds:05.2f}]{line.text}")
    return "\n".join(output)
