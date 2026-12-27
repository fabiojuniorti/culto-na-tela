"""Parser tolerante do JSON bíblico baixado sob demanda.

Aceita os layouts abertos mais comuns sem embutir nenhum texto no pacote:
- {"books": [{"name": ..., "chapters": [[versículo, ...], ...]}]}
- {"books": [{"name": ..., "chapters": [{"chapter": 1, "verses": [...]}]}]}
- [{"book": ..., "chapter": 1, "verse": 1, "text": ...}, ...]
- {"Gênesis": {"1": {"1": "texto"}}}
"""

import re
import xml.etree.ElementTree as ET
from typing import Any

from app.integrations.bible.books import USFX_BOOKS, canonical_book


def _verse_text(value: Any) -> str:
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, dict):
        for key in ("text", "verse_text", "t", "content"):
            if isinstance(value.get(key), str):
                return value[key].strip()
    return ""


def _verse_number(value: Any, fallback: int) -> int:
    if isinstance(value, dict):
        for key in ("verse", "number", "v", "id"):
            raw = value.get(key)
            if isinstance(raw, int):
                return raw
            if isinstance(raw, str) and raw.isdigit():
                return int(raw)
    return fallback


def parse_bible_json(payload: Any) -> list[dict]:
    verses: list[dict] = []

    def add(book_raw: Any, chapter: Any, verse: Any, text: str) -> None:
        book = canonical_book(book_raw) if isinstance(book_raw, (str, int)) else None
        if book is None or not text:
            return
        try:
            chapter_number = int(chapter)
            verse_number = int(verse)
        except (TypeError, ValueError):
            return
        if chapter_number > 0 and verse_number > 0:
            verses.append(
                {"book": book, "chapter": chapter_number, "verse": verse_number, "text": text}
            )

    def walk_chapters(book_raw: Any, chapters: Any) -> None:
        if isinstance(chapters, dict):
            for chapter_key, chapter_value in chapters.items():
                walk_chapters(book_raw, [{"chapter": chapter_key, "verses": chapter_value}])
            return
        if not isinstance(chapters, list):
            return
        for chapter_index, chapter_value in enumerate(chapters, start=1):
            chapter_number = chapter_index
            chapter_verses = chapter_value
            if isinstance(chapter_value, dict):
                raw_number = chapter_value.get("chapter", chapter_value.get("number"))
                if isinstance(raw_number, (int, str)) and str(raw_number).isdigit():
                    chapter_number = int(raw_number)
                chapter_verses = chapter_value.get("verses", chapter_value.get("verse", []))
            if isinstance(chapter_verses, dict):
                for verse_key, verse_value in chapter_verses.items():
                    add(book_raw, chapter_number, verse_key, _verse_text(verse_value))
            elif isinstance(chapter_verses, list):
                for verse_index, verse_value in enumerate(chapter_verses, start=1):
                    add(
                        book_raw,
                        chapter_number,
                        _verse_number(verse_value, verse_index),
                        _verse_text(verse_value),
                    )

    if isinstance(payload, dict) and isinstance(payload.get("books"), list):
        for book in payload["books"]:
            if isinstance(book, dict):
                name = book.get("name", book.get("book", book.get("id", "")))
                walk_chapters(name, book.get("chapters", []))
    elif isinstance(payload, list):
        for row in payload:
            if isinstance(row, dict):
                add(
                    row.get("book", row.get("book_name", "")),
                    row.get("chapter", row.get("c")),
                    row.get("verse", row.get("v")),
                    _verse_text(row),
                )
    elif isinstance(payload, dict):
        for book_name, chapters in payload.items():
            if canonical_book(book_name):
                walk_chapters(book_name, chapters)

    # Remove duplicatas mantendo a primeira ocorrência.
    seen: set[tuple[str, int, int]] = set()
    unique: list[dict] = []
    for verse in verses:
        key = (verse["book"], verse["chapter"], verse["verse"])
        if key not in seen:
            seen.add(key)
            unique.append(verse)
    return unique


# --------------------------------------------------------------------- USFX

# Marcações que não fazem parte do texto do versículo: notas de rodapé,
# referências cruzadas e títulos/índices.
_USFX_SKIP = {"f", "ft", "fq", "rq", "x", "ref", "toc", "h", "id", "ide", "d", "s"}


def parse_bible_usfx(data: bytes | str) -> list[dict]:
    """Parser USFX (Bíblia Livre): <book id="JHN"><c id="3"/><v id="16"/>…<ve/>.

    O texto do versículo fica entre <v/> e <ve/>, com marcações inline
    (<add> entra no texto; nota <f> e referência <rq> ficam fora).
    Levanta ValueError se o XML estiver inválido.
    """
    raw = data.encode("utf-8") if isinstance(data, str) else data
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        raise ValueError("Arquivo bíblico em formato inválido (XML/USFX).") from exc

    verses: list[dict] = []
    state: dict = {"book": None, "chapter": None, "verse": None, "parts": []}

    def flush() -> None:
        if state["book"] and state["chapter"] and state["verse"]:
            text = re.sub(r"\s+", " ", " ".join(state["parts"])).strip()
            text = re.sub(r"\s+([,.;:!?%])", r"\1", text)
            if text:
                verses.append(
                    {
                        "book": state["book"],
                        "chapter": state["chapter"],
                        "verse": state["verse"],
                        "text": text,
                    }
                )
        state["verse"] = None
        state["parts"] = []

    def walk(element: ET.Element) -> None:
        tag = element.tag.rsplit("}", 1)[-1]
        if tag in _USFX_SKIP:
            return
        if tag == "book":
            flush()
            state["book"] = USFX_BOOKS.get((element.get("id") or "").upper())
            state["chapter"] = None
        elif tag == "c":
            flush()
            raw_chapter = element.get("id") or ""
            state["chapter"] = int(raw_chapter) if raw_chapter.isdigit() else None
        elif tag == "v":
            flush()
            match = re.match(r"\d+", element.get("id") or "")
            state["verse"] = int(match.group()) if match else None
            return  # <v/> é marco vazio; o texto vem no tail/irmãos
        elif tag == "ve":
            flush()
            return
        if state["verse"] is not None and element.text:
            state["parts"].append(element.text)
        for child in element:
            walk(child)
            if state["verse"] is not None and child.tail:
                state["parts"].append(child.tail)

    walk(root)
    flush()

    seen: set[tuple[str, int, int]] = set()
    unique: list[dict] = []
    for verse in verses:
        key = (verse["book"], verse["chapter"], verse["verse"])
        if key not in seen:
            seen.add(key)
            unique.append(verse)
    return unique
