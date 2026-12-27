# Backend

API em Python/FastAPI da Plataforma Multimídia para Igreja.

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
uvicorn app.main:app --reload --port 8000
pytest
```

A documentação interativa fica em `http://localhost:8000/docs`.
