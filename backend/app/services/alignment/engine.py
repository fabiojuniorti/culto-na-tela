"""Alinhamento automático opcional para áudio local autorizado.

A base inicial define a fronteira do módulo. A implementação com
faster-whisper/WhisperX deve rodar como extra opcional e job em segundo plano,
somente sobre arquivos que a igreja tem direito de usar. Nunca sobre áudio
capturado ou baixado do Spotify.
"""

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class AlignmentRequest:
    audio_path: Path
    lyrics_text: str
    language: str = "pt"


class AlignmentNotInstalled(RuntimeError):
    pass


def align_local_audio(request: AlignmentRequest) -> list[dict[str, object]]:
    raise AlignmentNotInstalled(
        "Módulo de alinhamento ainda não instalado. "
        "Use a busca LRC + correção matemática ou instale o extra opcional."
    )
