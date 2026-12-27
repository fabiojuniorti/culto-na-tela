from app.services.lyrics.lrc import parse_lrc, to_lrc


def test_parse_lrc_with_metadata_offset_and_multiple_timestamps() -> None:
    raw = """
    [ti:Exemplo]
    [offset:+500]
    [00:01.00]Primeira linha
    [00:05.50][00:20.00]Refrão
    linha sem tempo
    """
    lines = parse_lrc(raw)
    assert [(line.start_seconds, line.text) for line in lines] == [
        (1.5, "Primeira linha"),
        (6.0, "Refrão"),
        (20.5, "Refrão"),
    ]


def test_to_lrc_round_trip() -> None:
    lines = parse_lrc("[00:02.25]Olá\n[01:03.00]Mundo")
    assert parse_lrc(to_lrc(lines)) == lines
