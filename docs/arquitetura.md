# Arquitetura

## Visão geral

A plataforma é local-first: roda no computador da igreja, guarda os dados em
SQLite e arquivos locais, e usa o navegador como interface do operador e da
tela de projeção.

```text
Operador (React) ──HTTP/WebSocket──> Backend (FastAPI) ──> SQLite + data/
Projeção (React) <──WebSocket────── Backend
                                      ├─ LRCLIB (letras)
                                      ├─ Spotify (biblioteca/reprodução)
                                      └─ Catálogos bíblicos livres
```

## Backend

- `app/api`: rotas HTTP/WebSocket e schemas.
- `app/core`: configuração por ambiente.
- `app/db`: modelos SQLAlchemy e sessão SQLite.
- `app/integrations`: fronteiras com Spotify, LRCLIB e Bíblia.
- `app/services/lyrics`: parser LRC, matching e correção de sincronia.
- `app/services/projection`: estado ao vivo e broadcast.
- `app/services/alignment`: alinhamento opcional de áudio local autorizado.

Migrações com Alembic devem ser adicionadas antes da primeira mudança de schema
após uma release pública; até lá, `create_all` atende à base inicial.

## Frontend

- `/`: console do operador.
- `/projecao`: tela limpa para datashow/segunda tela.
- Sem backend, o frontend mostra a demonstração local e avisa claramente que
  salvar/sincronizar pela rede depende da API.

## Dados e backup

`data/` contém banco, fundos enviados, logos e pacotes baixados. Backup é
copiar essa pasta com a aplicação parada. Atualizações não devem apagar `data/`.
