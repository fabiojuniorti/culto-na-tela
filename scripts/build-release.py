#!/usr/bin/env python3
"""Monta os artefatos de uma release em dist-release/:

- culto-na-tela-mac.zip     (kit de instalação Mac/Linux)
- culto-na-tela-windows.zip (kit Windows, com .bat e guia)
- culto-na-tela-atualizacao-vX.Y.Z.zip    (pacote do botão Atualizar:
  backend + frontend pré-compilado + manifesto; cópia idêntica como
  plataforma-atualizacao-vX.Y.Z.zip para a v0.11.0 instalada, cujo
  atualizador só reconhece o nome antigo)
- SHA256SUMS.txt                           (somas de todos os ZIPs)

Uso: python3 scripts/build-release.py [--requires-rebuild]
Requer frontend/dist já compilado (npm run build) para o pacote de
atualização.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "dist-release"
EXCLUDE_DIRS = {
    ".git", "node_modules", "dist", "data", "__pycache__", ".pytest_cache",
    ".ruff_cache", "dist-release", ".venv",
}
EXCLUDE_SUFFIXES = (".pyc", ".db", ".sqlite", ".sqlite3", ".log")
WINDOWS_ONLY = {
    "1-INSTALAR.bat", "2-INICIAR.bat", "3-PARAR.bat", "4-ATUALIZAR.bat",
    "ABRIR-DATASHOW.bat", "GUIA-WINDOWS.txt",
}


def version() -> str:
    text = (ROOT / "backend" / "pyproject.toml").read_text(encoding="utf-8")
    match = re.search(r'^version = "([^"]+)"', text, re.M)
    if not match:
        sys.exit("versão não encontrada em backend/pyproject.toml")
    return match.group(1)


def source_files() -> list[Path]:
    files = []
    for path in sorted(ROOT.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(ROOT)
        if any(part in EXCLUDE_DIRS for part in rel.parts):
            continue
        if rel.suffix in EXCLUDE_SUFFIXES or rel.name == ".env":
            continue
        if rel.parts[0] == "backend" and rel.parts[1:2] == ("data",):
            continue
        if ".egg-info" in str(rel):
            continue
        files.append(rel)
    return files


def write_kit(name: str, include_windows: bool) -> Path:
    target = OUT / name
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for rel in source_files():
            if not include_windows and rel.name in WINDOWS_ONLY and len(rel.parts) == 1:
                continue
            archive.write(ROOT / rel, f"culto-na-tela/{rel.as_posix()}")
    return target


def write_update_package(ver: str, requires_rebuild: bool) -> Path:
    dist = ROOT / "frontend" / "dist"
    if not (dist / "index.html").exists():
        sys.exit("frontend/dist não encontrado: rode npm run build antes")
    target = OUT / f"culto-na-tela-atualizacao-v{ver}.zip"
    manifest = {
        "version": ver,
        "requires_rebuild": requires_rebuild,
        "format": "culto-na-tela-update",
    }
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("manifest.json", json.dumps(manifest, indent=2))
        for path in sorted((ROOT / "backend" / "app").rglob("*")):
            if path.is_file() and "__pycache__" not in path.parts:
                rel = path.relative_to(ROOT / "backend")
                archive.write(path, f"backend/{rel.as_posix()}")
        for path in sorted(dist.rglob("*")):
            if path.is_file():
                rel = path.relative_to(dist)
                archive.write(path, f"frontend/{rel.as_posix()}")
    return target


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--requires-rebuild", action="store_true")
    args = parser.parse_args()
    ver = version()
    OUT.mkdir(exist_ok=True)
    artifacts = [
        write_kit("culto-na-tela-mac.zip", include_windows=False),
        write_kit("culto-na-tela-windows.zip", include_windows=True),
        write_update_package(ver, args.requires_rebuild),
    ]
    # Compatibilidade: instalações v0.11.0 procuram o pacote pelo nome
    # antigo; publica o mesmo conteúdo com os dois nomes.
    legacy = OUT / f"plataforma-atualizacao-v{ver}.zip"
    legacy.write_bytes(artifacts[-1].read_bytes())
    artifacts.append(legacy)
    lines = []
    for artifact in artifacts:
        digest = hashlib.sha256(artifact.read_bytes()).hexdigest()
        lines.append(f"{digest}  {artifact.name}")
        print(f"{artifact.name}: {artifact.stat().st_size} bytes sha256={digest}")
    (OUT / "SHA256SUMS.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"release v{ver} em {OUT}")


if __name__ == "__main__":
    main()
