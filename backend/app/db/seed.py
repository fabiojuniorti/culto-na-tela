from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.db.models import QueueItem, Song

# Identidade exata da antiga canção de demonstração (v0.2–v0.4). A migração
# só remove registros com source E external_id de demonstração, para nunca
# apagar um louvor real que por acaso tenha o mesmo título.
DEMO_SOURCE = "demo"
DEMO_EXTERNAL_ID = "demo-local"
DEMO_TITLE = "Canção de Demonstração"


def remove_demo_song(db: Session) -> int:
    """Remove a canção de demonstração e referências a ela na fila do culto.

    Instalação nova não semeia mais a demonstração; quem já tinha (dados em
    data/) perde só esse registro e os itens da fila que apontavam para ele.
    Louvores reais, slides, leituras, configurações e a conexão Spotify
    permanecem intactos. Retorna quantas canções de demonstração saíram.
    """
    demo_ids = list(
        db.scalars(
            select(Song.id).where(
                Song.source == DEMO_SOURCE,
                Song.external_id == DEMO_EXTERNAL_ID,
            )
        )
    )
    if not demo_ids:
        return 0
    db.execute(delete(QueueItem).where(QueueItem.song_id.in_(demo_ids)))
    for song_id in demo_ids:
        song = db.get(Song, song_id)
        if song is not None:
            db.delete(song)  # cascata apaga letra e linhas da demonstração
    db.commit()
    return len(demo_ids)
