"""Catálogo de versões bíblicas livres (camada 1).

Nenhum texto bíblico é embutido no pacote. O download é feito sob demanda,
por ação do operador, a partir do repositório seven1m/open-bibles (USFX),
com licença e crédito registrados no banco local e exibidos na projeção.

São as 7 versões em português do repositório, cada uma com a licença do
texto conferida na fonte:
- Bíblia Livre — CC BY 3.0 BR;
- Almeida 1911 e Bíblia Portuguesa Mundial — domínio público
  (a BPM ainda é rascunho em revisão e traz livros adicionais);
- ONBV, BDL, BLT e TfTP — CC BY-SA 4.0 (BLT/TfTP só Novo Testamento).

Traduções licenciadas (NVI, ARA, NAA etc.) NÃO entram aqui: elas chegam
pela API.Bible com a chave da própria igreja ou por importação local de
arquivo que a igreja possua legalmente — nunca de repositório não oficial.
"""

from app.core.config import get_settings


def free_bible_catalog() -> list[dict]:
    settings = get_settings()
    base = settings.open_bibles_base_url.rstrip("/")

    def entry(**kwargs) -> dict:
        kwargs.setdefault("language", "pt-BR")
        kwargs.setdefault("source_format", "usfx")
        kwargs.setdefault("downloadable", True)
        kwargs.setdefault("kind", "free")
        kwargs.setdefault("draft", False)
        return kwargs

    return [
        entry(
            code="BLIVRE",
            name="Bíblia Livre",
            abbreviation="BLIVRE",
            license_name="Creative Commons Atribuição 3.0 Brasil (CC BY 3.0 BR)",
            attribution=(
                "Bíblia Livre — Diego Santos, Mario Sérgio e Marco Teles. "
                "Texto sob CC BY 3.0 BR; crédito exibido na projeção."
            ),
            source_url=settings.bible_livre_url,
            completeness="completa",
            size_label="≈ 6 MB",
        ),
        entry(
            code="ALM1911",
            name="Almeida 1911",
            abbreviation="ARC1911",
            license_name="Domínio público",
            attribution=(
                "Almeida Revista e Corrigida (Lisboa, 1911) — domínio público. "
                "Transcrição: Projeto Gutenberg / Distributed Proofreaders."
            ),
            source_url=f"{base}/por-arc1911.usfx.xml",
            completeness="completa",
            size_label="≈ 7 MB",
        ),
        entry(
            code="ONBV",
            name="Open Nova Bíblia Viva",
            abbreviation="ONBV",
            license_name="Creative Commons Atribuição-CompartilhaIgual 4.0 (CC BY-SA 4.0)",
            attribution=(
                "Open Nova Bíblia Viva © 2007, 2010 Biblica, Inc. "
                "Texto sob CC BY-SA 4.0; crédito exibido na projeção."
            ),
            source_url=f"{base}/por-onbv.usfx.xml",
            completeness="completa",
            size_label="≈ 6 MB",
        ),
        entry(
            code="BDL",
            name="Bíblia Desbloqueada Literal",
            abbreviation="BDL",
            license_name="Creative Commons Atribuição-CompartilhaIgual 4.0 (CC BY-SA 4.0)",
            attribution=(
                "Bíblia Desbloqueada Literal — Wycliffe Associates. "
                "Texto sob CC BY-SA 4.0; crédito exibido na projeção."
            ),
            source_url=f"{base}/por-bdl.usfx.xml",
            completeness="completa",
            size_label="≈ 5 MB",
        ),
        entry(
            code="BPM",
            name="Bíblia Portuguesa Mundial",
            abbreviation="BPM",
            license_name="Domínio público",
            attribution=(
                "Bíblia Portuguesa Mundial — eBible.org. Domínio público; "
                "tradução ainda em revisão (rascunho), com livros adicionais."
            ),
            source_url=f"{base}/por-bpm.usfx.xml",
            completeness="completa+adicionais",
            draft=True,
            size_label="≈ 7 MB",
        ),
        entry(
            code="BLT",
            name="Bíblia Livre Para Todos",
            abbreviation="BLT",
            license_name="Creative Commons Atribuição-CompartilhaIgual 4.0 (CC BY-SA 4.0)",
            attribution=(
                "Bíblia Livre Para Todos © 2022 Free Bible Ministry, Inc. "
                "Texto sob CC BY-SA 4.0; crédito exibido na projeção."
            ),
            source_url=f"{base}/por-blt.usfx.xml",
            completeness="novo-testamento",
            size_label="≈ 2 MB",
        ),
        entry(
            code="TFTP",
            name="Tradução para Tradutores",
            abbreviation="TfTP",
            license_name="Creative Commons Atribuição-CompartilhaIgual 4.0 (CC BY-SA 4.0)",
            attribution=(
                "Tradução para Tradutores © 2018 Ellis W. Deibler, Jr. "
                "Texto sob CC BY-SA 4.0; crédito exibido na projeção."
            ),
            source_url=f"{base}/por-tftp.usfx.xml",
            completeness="novo-testamento",
            size_label="≈ 3 MB",
        ),
    ]


# Compatibilidade com a base inicial.
FREE_BIBLE_CATALOG = free_bible_catalog()
