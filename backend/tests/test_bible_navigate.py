"""Navegação anterior/próximo do controle de versículos (v0.8.1)."""

from fastapi.testclient import TestClient

from app.main import app

CODE = "NAVTEST"

VERSES = [
    ("Gênesis", 1, 1, "No princípio criou Deus os céus e a terra"),
    ("Gênesis", 1, 2, "A terra era sem forma e vazia"),
    ("Gênesis", 2, 1, "Assim foram acabados os céus e a terra"),
    ("Êxodo", 1, 1, "Estes são os nomes dos filhos de Israel"),
    ("Salmos", 23, 1, "O Senhor é o meu pastor"),
    ("Salmos", 23, 2, "Deitar-me faz em pastos verdejantes"),
    ("Salmos", 24, 1, "Do Senhor é a terra e a sua plenitude"),
    ("João", 3, 16, "Porque Deus amou o mundo"),
    ("João", 3, 17, "Porque Deus enviou o seu Filho"),
    ("João", 3, 18, "Quem nele crê não é condenado"),
    ("João", 4, 1, "Quando Jesus soube que os fariseus tinham ouvido"),
]


def _seed() -> None:
    # Tabelas nascem no startup do app: semear dentro do TestClient.
    from app.db.models import BibleVerse, BibleVersion
    from app.db.session import SessionLocal

    with SessionLocal() as db:
        if db.query(BibleVersion).filter_by(code=CODE).first():
            return
        version = BibleVersion(
            code=CODE, name="Versão de teste", downloaded=True,
            attribution="Teste",
        )
        db.add(version)
        db.flush()
        db.add_all(
            BibleVerse(
                version_id=version.id, book=book, chapter=chapter,
                verse=verse, text=text,
            )
            for book, chapter, verse, text in VERSES
        )
        db.commit()


def _navigate(client: TestClient, **params):
    return client.get(f"/api/bible/{CODE}/navigate", params=params)


def test_reference_exposes_navigation_position() -> None:
    with TestClient(app) as client:
        _seed()
        passage = client.get(f"/api/bible/{CODE}/reference", params={"q": "Jo 3:16"})
        assert passage.status_code == 200
        body = passage.json()
        assert body["book"] == "João"
        assert body["chapter"] == 3
        assert body["verse_start"] == 16
        assert body["verse_count"] == 1
        assert body["mode"] == "verse"
        assert body["has_previous"] is True
        assert body["has_next"] is True

        chapter = client.get(f"/api/bible/{CODE}/reference", params={"q": "Salmos 23"})
        assert chapter.json()["mode"] == "chapter"
        assert chapter.json()["verse_start"] is None
        assert chapter.json()["verse_count"] == 2


def test_navigate_next_previous_and_chapter_crossing() -> None:
    with TestClient(app) as client:
        _seed()
        nxt = _navigate(
            client, book="João", chapter=3, verse_start=16, direction="next"
        )
        assert nxt.status_code == 200
        assert nxt.json()["reference"] == "João 3:17"

        # Fim do capítulo atravessa para o próximo capítulo.
        crossing = _navigate(
            client, book="João", chapter=3, verse_start=18, direction="next"
        )
        assert crossing.json()["reference"] == "João 4:1"

        back = _navigate(
            client, book="João", chapter=4, verse_start=1, direction="previous"
        )
        assert back.json()["reference"] == "João 3:18"


def test_navigate_crosses_book_and_stops_at_extremes() -> None:
    with TestClient(app) as client:
        _seed()
        # Último versículo de Gênesis (na fixture) → primeiro de Êxodo.
        crossing = _navigate(
            client, book="Gênesis", chapter=2, verse_start=1, direction="next"
        )
        assert crossing.json()["reference"] == "Êxodo 1:1"

        first = _navigate(
            client, book="Gênesis", chapter=1, verse_start=1, direction="previous"
        )
        assert first.status_code == 404
        assert "primeiro versículo" in first.json()["detail"]

        last = _navigate(
            client, book="João", chapter=4, verse_start=1, direction="next"
        )
        assert last.status_code == 404
        assert "último versículo" in last.json()["detail"]

        reference = client.get(
            f"/api/bible/{CODE}/reference", params={"q": "Gênesis 1:1"}
        )
        assert reference.json()["has_previous"] is False
        assert reference.json()["has_next"] is True


def test_navigate_range_shifts_keeping_size() -> None:
    with TestClient(app) as client:
        _seed()
        shifted = _navigate(
            client, book="João", chapter=3, verse_start=16,
            verse_count=2, direction="next",
        )
        assert shifted.json()["reference"] == "João 3:17-18"
        assert shifted.json()["verse_count"] == 2

        # Faixa atravessando capítulo mantém o tamanho.
        crossing = _navigate(
            client, book="João", chapter=3, verse_start=17,
            verse_count=2, direction="next",
        )
        assert crossing.json()["reference"] == "João 3:18–4:1"
        assert crossing.json()["has_next"] is False

        back = _navigate(
            client, book="João", chapter=3, verse_start=17,
            verse_count=2, direction="previous",
        )
        assert back.json()["reference"] == "João 3:16-17"


def test_navigate_chapter_mode_walks_chapters() -> None:
    with TestClient(app) as client:
        _seed()
        nxt = _navigate(
            client, book="Salmos", chapter=23, mode="chapter", direction="next"
        )
        assert nxt.json()["reference"] == "Salmos 24"
        assert nxt.json()["mode"] == "chapter"
        assert nxt.json()["verse_count"] == 1

        back = _navigate(
            client, book="Salmos", chapter=24, mode="chapter", direction="previous"
        )
        assert back.json()["reference"] == "Salmos 23"
        assert back.json()["verse_count"] == 2

        first = _navigate(
            client, book="Gênesis", chapter=1, mode="chapter", direction="previous"
        )
        assert first.status_code == 404
        assert "primeiro capítulo" in first.json()["detail"]


def test_navigate_validation_messages_in_portuguese() -> None:
    with TestClient(app) as client:
        _seed()
        bad_direction = _navigate(
            client, book="João", chapter=3, verse_start=16, direction="sideways"
        )
        assert bad_direction.status_code == 422
        missing = _navigate(
            client, book="João", chapter=3, verse_start=99, direction="next"
        )
        assert missing.status_code == 404
        assert "não encontrado" in missing.json()["detail"]
