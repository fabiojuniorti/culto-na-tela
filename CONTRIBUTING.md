# Contribuindo

Obrigado por ajudar outras igrejas a terem uma ferramenta de multimídia simples e confiável.

## Antes de começar

- Abra uma issue descrevendo o problema ou a melhoria, salvo correções pequenas.
- Não envie credenciais, `.env`, bancos locais, dados pessoais, letras, áudios ou
  traduções bíblicas protegidas.
- Respeite os termos das integrações externas e documente qualquer nova fonte de dados.

## Desenvolvimento

Backend:

```bash
cd backend
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
pytest
ruff check .
```

Frontend:

```bash
cd frontend
npm install
npm run build
```

## Pull requests

- Faça mudanças pequenas e focadas.
- Inclua testes para regras novas, especialmente sincronia, matching e projeção.
- Atualize o README ou `docs/` quando o comportamento visível mudar.
- Descreva como testou e qualquer impacto em dados locais ou migrações.
