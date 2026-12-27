from app.integrations.bible.books import parse_reference
from app.integrations.bible.parser import parse_bible_json


def test_parse_references() -> None:
    assert parse_reference("Jo 3:16") == {
        "book": "João",
        "chapter": 3,
        "verse_start": 16,
        "verse_end": 16,
    }
    assert parse_reference("1 Co 13:4-7")["book"] == "1 Coríntios"
    assert parse_reference("Salmos 23")["verse_start"] is None


def test_parse_bible_layouts() -> None:
    john_chapter_3 = [""] * 15 + ["Porque Deus amou o mundo"]
    payload = {
        "books": [
            {"name": "John", "chapters": [[], [], john_chapter_3]},
            {
                "name": "Psalms",
                "chapters": [
                    {"chapter": 23, "verses": [{"verse": 1, "text": "O Senhor é o meu pastor"}]}
                ],
            },
        ]
    }
    verses = parse_bible_json(payload)
    assert {(v["book"], v["chapter"], v["verse"]) for v in verses} == {
        ("João", 3, 16),
        ("Salmos", 23, 1),
    }


def test_parse_bible_usfx_ignores_notes_and_references() -> None:
    from app.integrations.bible.parser import parse_bible_usfx

    xml = """<?xml version="1.0" encoding="utf-8"?>
    <usfx><book id="JHN"><id id="JHN">João</id><h>João</h>
    <c id="3" /><p style="p">
    <v id="16" bcv="JHN.3.16" />Porque Deus amou ao mundo
    <f caller="+"><ft>nota de rodapé fora do texto</ft></f>
    de tal maneira<add>, que deu o seu Filho</add>.
    <rq><ref tgt="ROM.5.8">Romanos 5:8</ref></rq>
    <ve />
    <v id="17" bcv="JHN.3.17" />Porque Deus enviou o seu Filho.<ve />
    </p></book>
    <book id="PSA"><c id="23" /><p style="p">
    <v id="1" bcv="PSA.23.1" />O SENHOR é meu pastor, nada me faltará.<ve />
    </p></book></usfx>"""
    verses = parse_bible_usfx(xml)
    by_ref = {(v["book"], v["chapter"], v["verse"]): v["text"] for v in verses}
    assert by_ref[("João", 3, 16)] == (
        "Porque Deus amou ao mundo de tal maneira, que deu o seu Filho."
    )
    assert by_ref[("Salmos", 23, 1)] == "O SENHOR é meu pastor, nada me faltará."
    assert "nota" not in by_ref[("João", 3, 16)]
    assert "Romanos" not in by_ref[("João", 3, 16)]


def test_parse_bible_usfx_invalid_xml() -> None:
    import pytest

    from app.integrations.bible.parser import parse_bible_usfx

    with pytest.raises(ValueError):
        parse_bible_usfx(b"<usfx><book")
