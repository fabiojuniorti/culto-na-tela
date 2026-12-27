"""Cliente da API.Bible (versões licenciadas, chave da própria igreja).

Documentação oficial conferida em 2026-12-26/27 (docs.api.bible):
- base ``https://rest.api.bible/v1``, chave no cabeçalho ``api-key``;
- ``GET /bibles?language=por&include-full-details=true`` lista as versões
  que a chave alcança, com copyright/info para exibição obrigatória;
- conteúdo em ``/bibles/{id}/verses|passages|chapters|search``; toda
  resposta de Escritura traz ``meta.fumsToken``, que o frontend reporta
  pelo rastreador FUMS oficial (exigido em apps web);
- cache local deve ser atualizado pelo menos a cada 30 dias (termos).

Nenhuma chave é embutida no pacote: cada igreja cadastra a sua, guardada
só no banco local. Erros viram mensagens acionáveis em português.
"""

import html
import logging
import re
from typing import Any

import httpx

from app.core.config import get_settings
from app.integrations.bible.books import USFX_BOOKS

logger = logging.getLogger(__name__)

# Parâmetros de conteúdo: só o texto do versículo, sem notas nem títulos.
CONTENT_PARAMS = {
    "content-type": "html",
    "include-notes": "false",
    "include-titles": "false",
    "include-chapter-numbers": "false",
    "include-verse-numbers": "true",
    "include-verse-spans": "false",
}


class ApiBibleError(Exception):
    """Erro da API.Bible já traduzido para o operador."""

    def __init__(self, status: int, message: str, *, offline: bool = False) -> None:
        super().__init__(message)
        self.status = status
        self.message = message
        self.offline = offline


def _error_for_status(status: int) -> ApiBibleError:
    if status in (401, 403):
        # 401 = chave inválida; 403 também cobre versão fora do plano.
        message = (
            "A API.Bible recusou a chave ou esta versão não está liberada "
            "para a conta da igreja. Confira a chave em api.bible, veja se "
            "a versão foi adicionada ao plano (Starter: até 3 versões com "
            "copyright) e clique em Testar conexão de novo."
        )
        return ApiBibleError(502, message)
    if status == 404:
        return ApiBibleError(
            404, "Referência não encontrada nesta versão da API.Bible."
        )
    if status == 429:
        return ApiBibleError(
            502,
            "Limite de chamadas da API.Bible atingido neste mês (plano "
            "Starter: 5.000). Use uma versão livre enquanto isso ou aguarde "
            "a virada do mês.",
        )
    return ApiBibleError(
        502,
        "A API.Bible respondeu com erro agora. Tente de novo em alguns "
        "minutos; se repetir, use uma versão livre baixada.",
    )


async def api_bible_get(
    api_key: str, path: str, params: dict[str, Any] | None = None
) -> dict[str, Any]:
    """GET na API.Bible; devolve o JSON completo ({data, meta})."""
    base = get_settings().apibible_base_url.rstrip("/")
    try:
        async with httpx.AsyncClient(timeout=30, follow_redirects=True) as client:
            response = await client.get(
                f"{base}{path}",
                params=params or {},
                headers={"api-key": api_key, "Accept": "application/json"},
            )
    except (httpx.HTTPError, httpx.InvalidURL) as exc:
        logger.warning("API.Bible inacessível (%s): %s", path, type(exc).__name__)
        raise ApiBibleError(
            502,
            "Sem internet para falar com a API.Bible agora. Confira a "
            "conexão do computador ou use uma versão livre baixada, que "
            "funciona offline.",
            offline=True,
        ) from exc
    if response.status_code != 200:
        raise _error_for_status(response.status_code)
    try:
        payload = response.json()
    except ValueError as exc:
        raise ApiBibleError(
            502, "A API.Bible respondeu em formato inesperado. Tente de novo."
        ) from exc
    if not isinstance(payload, dict) or "data" not in payload:
        raise ApiBibleError(
            502, "A API.Bible respondeu em formato inesperado. Tente de novo."
        )
    return payload


_VERSE_MARKER = re.compile(
    r'<span[^>]*\bdata-number="(\d+)"[^>]*>.*?</span>', re.DOTALL
)
_TAG = re.compile(r"<[^>]+>")


def _clean(fragment: str) -> str:
    text = html.unescape(_TAG.sub(" ", fragment))
    text = re.sub(r"\s+", " ", text).strip()
    return re.sub(r"\s+([,.;:!?%])", r"\1", text)


def parse_content_verses(content: Any) -> list[tuple[int, str]]:
    """Quebra o HTML de conteúdo em (número do versículo, texto).

    O formato oficial marca cada versículo com
    ``<span data-number="16" data-sid="JHN 3:16" class="v">16</span>``.
    Sem marcadores (formato inesperado), devolve o texto inteiro como um
    único trecho numerado 0 para o chamador decidir.
    """
    if not isinstance(content, str) or not content.strip():
        return []
    markers = list(_VERSE_MARKER.finditer(content))
    if not markers:
        text = _clean(content)
        return [(0, text)] if text else []
    verses: list[tuple[int, str]] = []
    for index, marker in enumerate(markers):
        start = marker.end()
        end = markers[index + 1].start() if index + 1 < len(markers) else len(content)
        text = _clean(content[start:end])
        if text:
            verses.append((int(marker.group(1)), text))
    return verses


def parse_verse_id(verse_id: Any) -> tuple[str, int, int] | None:
    """'JHN.3.16' → ('João', 3, 16). Intro (JHN.intro.0) → None."""
    if not isinstance(verse_id, str):
        return None
    parts = verse_id.split(".")
    if len(parts) != 3:
        return None
    book = USFX_BOOKS.get(parts[0].upper())
    if book is None or not parts[1].isdigit() or not parts[2].isdigit():
        return None
    chapter, verse = int(parts[1]), int(parts[2])
    if chapter < 1 or verse < 1:
        return None
    return book, chapter, verse


def parse_chapter_id(chapter_id: Any) -> tuple[str, int] | None:
    """'JHN.3' → ('João', 3)."""
    if not isinstance(chapter_id, str):
        return None
    parts = chapter_id.split(".")
    if len(parts) != 2:
        return None
    book = USFX_BOOKS.get(parts[0].upper())
    if book is None or not parts[1].isdigit() or int(parts[1]) < 1:
        return None
    return book, int(parts[1])
