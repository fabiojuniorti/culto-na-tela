"""Entrada do contêiner do backend com overlay de atualização.

Se ``data/app-overlay/backend/app`` existe, ele entra na frente do
PYTHONPATH e o uvicorn sobe o código atualizado. Se uma atualização
pendente falhar em subir saudável por 3 tentativas, o overlay anterior
é restaurado (rollback) e a plataforma volta na versão que funcionava.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path


def _data_path() -> Path:
    return Path(os.environ.get("PMI_DATA_DIR", "/app/data"))


def prepare() -> Path | None:
    data = _data_path()
    updates = data / "updates"
    status_path = updates / "status.json"
    overlay_backend = data / "app-overlay" / "backend"
    status: dict = {}
    try:
        status = json.loads(status_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        status = {}
    if status.get("state") == "pending_health":
        attempts = int(status.get("attempts") or 0) + 1
        status["attempts"] = attempts
        if attempts > 3:
            # A versão nova não subiu: volta para a anterior.
            import shutil

            overlay = data / "app-overlay"
            previous = updates / "previous-overlay"
            if overlay.exists():
                shutil.rmtree(overlay)
            if previous.exists():
                previous.rename(overlay)
            status = {
                "state": "rolled_back",
                "message": (
                    "A atualização não subiu saudável e a versão anterior "
                    "foi restaurada automaticamente. Nenhum dado foi perdido."
                ),
            }
            overlay_backend = data / "app-overlay" / "backend"
        updates.mkdir(parents=True, exist_ok=True)
        status_path.write_text(
            json.dumps(status, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    if (overlay_backend / "app" / "main.py").exists():
        return overlay_backend
    return None


def main() -> None:
    overlay = prepare()
    env = dict(os.environ)
    if overlay is not None:
        env["PYTHONPATH"] = f"{overlay}:{env.get('PYTHONPATH', '')}".rstrip(":")
        sys.path.insert(0, str(overlay))
    os.execvpe(
        "uvicorn",
        ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"],
        env,
    )


if __name__ == "__main__":
    main()
