"""Livros canônicos, abreviaturas em português e parser de referências."""

import re
import unicodedata

# (nome em português, abreviaturas aceitas, nome em inglês usado por fontes abertas)
BOOKS: list[tuple[str, tuple[str, ...], str]] = [
    ("Gênesis", ("gn", "gen"), "Genesis"),
    ("Êxodo", ("ex", "exo"), "Exodus"),
    ("Levítico", ("lv", "lev"), "Leviticus"),
    ("Números", ("nm", "num"), "Numbers"),
    ("Deuteronômio", ("dt", "deu"), "Deuteronomy"),
    ("Josué", ("js", "jos"), "Joshua"),
    ("Juízes", ("jz", "jui"), "Judges"),
    ("Rute", ("rt", "rut"), "Ruth"),
    ("1 Samuel", ("1sm", "1samuel", "1 samuel"), "1 Samuel"),
    ("2 Samuel", ("2sm", "2samuel", "2 samuel"), "2 Samuel"),
    ("1 Reis", ("1rs", "1reis", "1 reis"), "1 Kings"),
    ("2 Reis", ("2rs", "2reis", "2 reis"), "2 Kings"),
    ("1 Crônicas", ("1cr", "1cronicas", "1 cronicas"), "1 Chronicles"),
    ("2 Crônicas", ("2cr", "2cronicas", "2 cronicas"), "2 Chronicles"),
    ("Esdras", ("ed", "esd"), "Ezra"),
    ("Neemias", ("ne", "nee"), "Nehemiah"),
    ("Ester", ("et", "est"), "Esther"),
    ("Jó", ("jo",), "Job"),
    ("Salmos", ("sl", "salmo", "salmos", "ps"), "Psalms"),
    ("Provérbios", ("pv", "pro"), "Proverbs"),
    ("Eclesiastes", ("ec", "ecl"), "Ecclesiastes"),
    ("Cânticos", ("ct", "cantares", "cantico dos canticos"), "Song of Solomon"),
    ("Isaías", ("is", "isa"), "Isaiah"),
    ("Jeremias", ("jr", "jer"), "Jeremiah"),
    ("Lamentações", ("lm", "lam"), "Lamentations"),
    ("Ezequiel", ("ez", "eze"), "Ezekiel"),
    ("Daniel", ("dn", "dan"), "Daniel"),
    ("Oseias", ("os", "ose"), "Hosea"),
    ("Joel", ("jl", "joe"), "Joel"),
    ("Amós", ("am", "amo"), "Amos"),
    ("Obadias", ("ob", "oba"), "Obadiah"),
    ("Jonas", ("jn", "jon"), "Jonah"),
    ("Miqueias", ("mq", "miq"), "Micah"),
    ("Naum", ("na", "nau"), "Nahum"),
    ("Habacuque", ("hc", "hab"), "Habakkuk"),
    ("Sofonias", ("sf", "sof"), "Zephaniah"),
    ("Ageu", ("ag", "age"), "Haggai"),
    ("Zacarias", ("zc", "zac"), "Zechariah"),
    ("Malaquias", ("ml", "mal"), "Malachi"),
    ("Mateus", ("mt", "mat"), "Matthew"),
    ("Marcos", ("mc", "mar"), "Mark"),
    ("Lucas", ("lc", "luc"), "Luke"),
    ("João", ("joao", "jhn"), "John"),
    ("Atos", ("at", "atos dos apostolos"), "Acts"),
    ("Romanos", ("rm", "rom"), "Romans"),
    ("1 Coríntios", ("1co", "1corintios", "1 corintios"), "1 Corinthians"),
    ("2 Coríntios", ("2co", "2corintios", "2 corintios"), "2 Corinthians"),
    ("Gálatas", ("gl", "gal"), "Galatians"),
    ("Efésios", ("ef", "efe"), "Ephesians"),
    ("Filipenses", ("fp", "fil"), "Philippians"),
    ("Colossenses", ("cl", "col"), "Colossians"),
    ("1 Tessalonicenses", ("1ts", "1tessalonicenses", "1 tessalonicenses"), "1 Thessalonians"),
    ("2 Tessalonicenses", ("2ts", "2tessalonicenses", "2 tessalonicenses"), "2 Thessalonians"),
    ("1 Timóteo", ("1tm", "1timoteo", "1 timoteo"), "1 Timothy"),
    ("2 Timóteo", ("2tm", "2timoteo", "2 timoteo"), "2 Timothy"),
    ("Tito", ("tt", "tit"), "Titus"),
    ("Filemom", ("fm", "file"), "Philemon"),
    ("Hebreus", ("hb", "heb"), "Hebrews"),
    ("Tiago", ("tg", "tia"), "James"),
    ("1 Pedro", ("1pe", "1pedro", "1 pedro"), "1 Peter"),
    ("2 Pedro", ("2pe", "2pedro", "2 pedro"), "2 Peter"),
    ("1 João", ("1jo", "1joao", "1 joao"), "1 John"),
    ("2 João", ("2jo", "2joao", "2 joao"), "2 John"),
    ("3 João", ("3jo", "3joao", "3 joao"), "3 John"),
    ("Judas", ("jd", "jud"), "Jude"),
    ("Apocalipse", ("ap", "apo"), "Revelation"),
]

# Livros adicionais (deuterocanônicos e outros) presentes em algumas
# versões livres, como a BPM. Ficam depois dos 66 na sequência de
# navegação para não deslocar a numeração canônica 1–66; busca por
# referência, projeção e anterior/próximo funcionam igual.
EXTRA_BOOKS: list[tuple[str, tuple[str, ...], str, str]] = [
    # (nome em português, abreviaturas, nome em inglês, código USFX)
    ("Tobias", ("tb", "tob"), "Tobit", "TOB"),
    ("Judite", ("jdt",), "Judith", "JDT"),
    ("Ester (grego)", ("esg", "ester grego"), "Greek Esther", "ESG"),
    ("Sabedoria", ("sb", "sab"), "Wisdom", "WIS"),
    ("Eclesiástico", ("eclo", "sir", "sirac"), "Sirach", "SIR"),
    ("Baruque", ("br", "bar"), "Baruch", "BAR"),
    ("Carta de Jeremias", ("lje", "carta de jeremias"), "Letter of Jeremiah", "LJE"),
    ("Cântico dos Três Jovens", ("s3y",), "Song of the Three Young Men", "S3Y"),
    ("Susana", ("sus",), "Susanna", "SUS"),
    ("Bel e o Dragão", ("bel",), "Bel and the Dragon", "BEL"),
    ("Adições a Daniel", ("dag", "adicoes a daniel"), "Additions to Daniel", "DAG"),
    ("1 Macabeus", ("1mc", "1macabeus", "1 macabeus"), "1 Maccabees", "1MA"),
    ("2 Macabeus", ("2mc", "2macabeus", "2 macabeus"), "2 Maccabees", "2MA"),
    ("3 Macabeus", ("3mc", "3macabeus", "3 macabeus"), "3 Maccabees", "3MA"),
    ("4 Macabeus", ("4mc", "4macabeus", "4 macabeus"), "4 Maccabees", "4MA"),
    ("1 Esdras", ("1es", "1esdras", "1 esdras"), "1 Esdras", "1ES"),
    ("2 Esdras", ("2es", "2esdras", "2 esdras"), "2 Esdras", "2ES"),
    ("Oração de Manassés", ("man", "oracao de manasses"), "Prayer of Manasseh", "MAN"),
    ("Salmo 151", ("ps2", "salmo 151"), "Psalm 151", "PS2"),
]

ALL_BOOKS = BOOKS + [(name, abbrs, english) for name, abbrs, english, _ in EXTRA_BOOKS]

# "Jo" é ambíguo (Jó/João); no uso comum de igreja, Jo 3:16 é João.
_ALIASES: dict[str, str] = {}
for _name, _abbrs, _english in ALL_BOOKS:
    _ALIASES[_name.casefold()] = _name
    _ALIASES[_english.casefold()] = _name
    for _abbr in _abbrs:
        _ALIASES[_abbr] = _name
_ALIASES["jo"] = "João"
_ALIASES["jó"] = "Jó"
_ALIASES["psalm"] = "Salmos"
_ALIASES["song of songs"] = "Cânticos"
_ALIASES["canticles"] = "Cânticos"
_ALIASES["revelations"] = "Apocalipse"

BOOK_ORDER = {name: index for index, (name, _, _) in enumerate(ALL_BOOKS)}
# Índice do primeiro livro do Novo Testamento (Mateus) na ordem acima.
NEW_TESTAMENT_START = BOOK_ORDER["Mateus"]

# Códigos USFM/USFX dos 66 livros, na mesma ordem de BOOKS (fontes abertas
# como a Bíblia Livre em USFX identificam o livro por esse código).
USFX_BOOK_CODES = (
    "GEN EXO LEV NUM DEU JOS JDG RUT 1SA 2SA 1KI 2KI 1CH 2CH EZR NEH EST "
    "JOB PSA PRO ECC SNG ISA JER LAM EZK DAN HOS JOL AMO OBA JON MIC NAM "
    "HAB ZEP HAG ZEC MAL MAT MRK LUK JHN ACT ROM 1CO 2CO GAL EPH PHP COL "
    "1TH 2TH 1TI 2TI TIT PHM HEB JAS 1PE 2PE 1JN 2JN 3JN JUD REV"
).split()
USFX_BOOKS = {
    code: BOOKS[index][0] for index, code in enumerate(USFX_BOOK_CODES)
}
USFX_BOOKS.update({code: name for name, _, _, code in EXTRA_BOOKS})
# Nome em português → código USFX/API.Bible (ids de livro são os mesmos).
BOOK_CODES = {name: code for code, name in USFX_BOOKS.items()}


def normalize(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value.casefold().strip())
    plain = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", plain).strip(" .")


def canonical_book(value: str | int) -> str | None:
    """Aceita nome PT/EN, abreviatura ou número canônico de 1 a 66."""
    if isinstance(value, int) or (isinstance(value, str) and value.strip().isdigit()):
        number = int(value)
        if 1 <= number <= len(BOOKS):  # só os 66 canônicos
            return BOOKS[number - 1][0]
        return None
    raw = str(value).strip().casefold()
    if raw in _ALIASES:
        return _ALIASES[raw]
    plain = normalize(raw)
    for alias, name in _ALIASES.items():
        if normalize(alias) == plain:
            return name
    return None


_REFERENCE = re.compile(
    r"^\s*(?P<book>.+?)\s+(?P<chapter>\d+)"
    r"(?:\s*[:.]\s*(?P<verse>\d+)(?:\s*[-–—]\s*(?P<end>\d+))?)?\s*$"
)


def parse_reference(value: str) -> dict | None:
    """'Jo 3:16', 'Salmos 23:1', '1 Co 13:4-7' ou 'Salmos 23' (capítulo)."""
    compact = re.sub(r"^([123])\s+", r"\1", value.strip())
    match = _REFERENCE.match(compact) or _REFERENCE.match(value.strip())
    if not match:
        return None
    book = canonical_book(match.group("book"))
    if book is None:
        return None
    chapter = int(match.group("chapter"))
    verse = int(match.group("verse")) if match.group("verse") else None
    end = int(match.group("end")) if match.group("end") else verse
    if verse is not None and end is not None and end < verse:
        verse, end = end, verse
    return {"book": book, "chapter": chapter, "verse_start": verse, "verse_end": end}


def format_reference(
    book: str, chapter: int, verse_start: int | None, verse_end: int | None
) -> str:
    if verse_start is None:
        return f"{book} {chapter}"
    if verse_end and verse_end != verse_start:
        return f"{book} {chapter}:{verse_start}-{verse_end}"
    return f"{book} {chapter}:{verse_start}"
