"""Atualização automática a partir das Releases do GitHub (v0.11.0).

Desenho: o código da imagem Docker é a base; uma atualização baixada vira
um *overlay* persistido em ``data/app-overlay/`` (backend + frontend
pré-compilado), aplicado na inicialização dos contêineres. Assim o update
sobrevive a recriar contêiner e nunca toca nos dados da igreja (banco,
mídia, conexões ficam fora do overlay, na mesma ``data/``).

Segurança: repositório oficial fixo no código, só HTTPS, SHA-256
obrigatório conferido contra o ``SHA256SUMS.txt`` da release, limites de
tamanho, sem path traversal e nenhum script da release é executado —
o pacote só contém código da própria plataforma (backend/frontend).
Atualizações que mudam dependências/infra vêm marcadas
``requires_rebuild`` no manifesto e são recusadas aqui, com orientação
para baixar o kit novo.
"""

from __future__ import annotations

import hashlib
import io
import json
import re
import shutil
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

from app.core.config import get_settings

# Repositório oficial — fixo de propósito (não é configurável).
OFFICIAL_REPO = "fabiojuniorti/culto-na-tela"
GITHUB_API = "https://api.github.com"
MAX_PACKAGE_BYTES = 60 * 1024 * 1024
MAX_UNCOMPRESSED_BYTES = 250 * 1024 * 1024
MAX_FILES = 4000
_VERSION_RE = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)$")


class UpdateError(RuntimeError):
    """Erro de atualização com mensagem pronta para o operador."""


def parse_version(raw: str) -> tuple[int, int, int] | None:
    match = _VERSION_RE.match((raw or "").strip())
    if not match:
        return None
    return (int(match.group(1)), int(match.group(2)), int(match.group(3)))


def _data_path() -> Path:
    return get_settings().data_path


def overlay_dir(data: Path | None = None) -> Path:
    return (data or _data_path()) / "app-overlay"


def updates_dir(data: Path | None = None) -> Path:
    return (data or _data_path()) / "updates"


def installed_version() -> str:
    """Versão em execução (o overlay, quando ativo, traz a sua)."""
    return get_settings().app_version


def _read_json(path: Path) -> dict[str, Any] | None:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return value if isinstance(value, dict) else None


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def update_status(data: Path | None = None) -> dict[str, Any]:
    """Estado conhecido sem rede: versão, última verificação, resultado."""
    base = updates_dir(data)
    last = _read_json(base / "last-check.json") or {}
    state = _read_json(base / "status.json") or {}
    return {
        "current_version": installed_version(),
        "repo": OFFICIAL_REPO,
        "last_checked_at": last.get("checked_at"),
        "latest_version": last.get("latest_version"),
        "update_available": bool(last.get("update_available")),
        "release_url": last.get("release_url"),
        "release_notes": last.get("release_notes") or "",
        "requires_rebuild": bool(last.get("requires_rebuild")),
        "check_error": last.get("error"),
        "state": state.get("state") or "idle",
        "state_message": state.get("message") or "",
    }


def _pick_assets(release: dict[str, Any]) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    package = None
    sums = None
    for asset in release.get("assets") or []:
        name = str(asset.get("name") or "")
        prefixes = ("culto-na-tela-atualizacao-", "plataforma-atualizacao-")
        if name.startswith(prefixes) and name.endswith(".zip"):
            package = asset
        elif name == "SHA256SUMS.txt":
            sums = asset
    return package, sums


def check_for_update(
    client: httpx.Client | None = None, data: Path | None = None
) -> dict[str, Any]:
    """Consulta a última release oficial e grava o resultado."""
    base = updates_dir(data)
    checked_at = datetime.now(UTC).isoformat()
    own_client = client is None
    client = client or httpx.Client(timeout=15)
    try:
        response = client.get(
            f"{GITHUB_API}/repos/{OFFICIAL_REPO}/releases/latest",
            headers={
                "Accept": "application/vnd.github+json",
                "User-Agent": "culto-na-tela",
            },
        )
        if response.status_code == 404:
            payload = {
                "checked_at": checked_at,
                "latest_version": None,
                "update_available": False,
                "error": "Ainda não há nenhuma versão publicada no GitHub.",
            }
            _write_json(base / "last-check.json", payload)
            return update_status(data)
        response.raise_for_status()
        release = response.json()
    except httpx.HTTPError:
        payload = {
            "checked_at": checked_at,
            "latest_version": None,
            "update_available": False,
            "error": (
                "Não foi possível verificar atualizações agora (sem internet "
                "ou GitHub indisponível). A plataforma segue funcionando."
            ),
        }
        _write_json(base / "last-check.json", payload)
        return update_status(data)
    finally:
        if own_client:
            client.close()

    tag = str(release.get("tag_name") or "")
    latest = parse_version(tag)
    current = parse_version(installed_version())
    package, sums = _pick_assets(release)
    available = bool(latest and current and latest > current and package and sums)
    payload = {
        "checked_at": checked_at,
        "latest_version": tag.lstrip("v") if latest else None,
        "update_available": available,
        "release_url": release.get("html_url"),
        "release_notes": str(release.get("body") or "")[:6000],
        "package_name": package.get("name") if package else None,
        "package_url": package.get("browser_download_url") if package else None,
        "sums_url": sums.get("browser_download_url") if sums else None,
        "error": None
        if package and sums
        else "A versão publicada não traz pacote de atualização automática.",
    }
    _write_json(base / "last-check.json", payload)
    return update_status(data)


def _download(client: httpx.Client, url: str, limit: int) -> bytes:
    if not url.startswith("https://"):
        raise UpdateError("Endereço de download inseguro recusado.")
    chunks: list[bytes] = []
    total = 0
    with client.stream("GET", url, follow_redirects=True) as response:
        response.raise_for_status()
        for chunk in response.iter_bytes():
            total += len(chunk)
            if total > limit:
                raise UpdateError("Pacote de atualização grande demais; download interrompido.")
            chunks.append(chunk)
    return b"".join(chunks)


def verify_checksum(package: bytes, sums_text: str, package_name: str) -> None:
    expected = None
    for line in sums_text.splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[-1].lstrip("*") == package_name:
            expected = parts[0].lower()
            break
    if not expected:
        raise UpdateError(
            "A release não publicou a soma de verificação deste pacote; "
            "atualização recusada por segurança."
        )
    actual = hashlib.sha256(package).hexdigest()
    if actual != expected:
        raise UpdateError(
            "A soma de verificação do pacote não confere (download "
            "corrompido ou adulterado). Nada foi alterado."
        )


def stage_package(package: bytes, data: Path | None = None) -> dict[str, Any]:
    """Valida e extrai o pacote em staging, sem ativar nada."""
    base = updates_dir(data)
    staging = base / "staging"
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir(parents=True)
    try:
        archive = zipfile.ZipFile(io.BytesIO(package))
    except zipfile.BadZipFile as exc:
        raise UpdateError("Pacote de atualização inválido.") from exc
    infos = archive.infolist()
    if len(infos) > MAX_FILES:
        raise UpdateError("Pacote de atualização com arquivos demais; recusado.")
    if sum(info.file_size for info in infos) > MAX_UNCOMPRESSED_BYTES:
        raise UpdateError("Pacote de atualização grande demais ao extrair; recusado.")
    for info in infos:
        name = info.filename
        if name.endswith("/"):
            continue
        parts = Path(name).parts
        if (
            name.startswith("/")
            or ".." in parts
            or not (
                name == "manifest.json"
                or name.startswith("backend/app/")
                or name.startswith("frontend/")
            )
        ):
            raise UpdateError(f"Arquivo inesperado no pacote de atualização: {name}")
        target = staging / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(archive.read(info))
    manifest = _read_json(staging / "manifest.json")
    if not manifest or not parse_version(str(manifest.get("version") or "")):
        raise UpdateError("Pacote de atualização sem manifesto válido; recusado.")
    if manifest.get("requires_rebuild"):
        raise UpdateError(
            "Esta versão muda a infraestrutura e não pode ser aplicada pelo "
            "botão. Baixe o kit novo na página de releases do GitHub e "
            "atualize preservando a pasta data/ — nada se perde."
        )
    if not (staging / "backend" / "app" / "main.py").exists() or not (
        staging / "frontend" / "index.html"
    ).exists():
        raise UpdateError("Pacote de atualização incompleto; recusado.")
    return manifest


def activate_staged(manifest: dict[str, Any], data: Path | None = None) -> None:
    """Troca o overlay pelo staging, guardando o anterior p/ rollback."""
    base = updates_dir(data)
    staging = base / "staging"
    overlay = overlay_dir(data)
    previous = base / "previous-overlay"
    if previous.exists():
        shutil.rmtree(previous)
    if overlay.exists():
        overlay.rename(previous)
    staging.rename(overlay)
    _write_json(
        base / "status.json",
        {
            "state": "pending_health",
            "version": manifest["version"],
            "previous_version": installed_version(),
            "attempts": 0,
            "message": f"Atualização para a v{manifest['version']} aplicada; reiniciando.",
            "at": datetime.now(UTC).isoformat(),
        },
    )


def rollback(data: Path | None = None, reason: str = "") -> bool:
    """Restaura o overlay anterior (ou a base da imagem)."""
    base = updates_dir(data)
    overlay = overlay_dir(data)
    previous = base / "previous-overlay"
    if overlay.exists():
        shutil.rmtree(overlay)
    restored = False
    if previous.exists():
        previous.rename(overlay)
        restored = True
    _write_json(
        base / "status.json",
        {
            "state": "rolled_back",
            "message": reason
            or "A atualização não subiu saudável e a versão anterior foi restaurada. "
            "Nenhum dado foi perdido.",
            "at": datetime.now(UTC).isoformat(),
        },
    )
    return restored


def mark_healthy(data: Path | None = None) -> None:
    """Chamado na subida do backend: confirma a atualização pendente."""
    base = updates_dir(data)
    state = _read_json(base / "status.json") or {}
    if state.get("state") == "pending_health" and str(state.get("version")) == installed_version():
        _write_json(
            base / "status.json",
            {
                "state": "ok",
                "version": installed_version(),
                "message": f"Atualizado para a v{installed_version()} com sucesso.",
                "at": datetime.now(UTC).isoformat(),
            },
        )


def apply_update(
    client: httpx.Client | None = None, data: Path | None = None
) -> dict[str, Any]:
    """Baixa, confere, faz backup, ativa o overlay. Quem chama reinicia."""
    from app.services import backup as backup_service

    status = check_for_update(client=client, data=data)
    if not status["update_available"]:
        raise UpdateError(
            status.get("check_error") or "Você já está na versão mais recente."
        )
    last = _read_json(updates_dir(data) / "last-check.json") or {}
    own_client = client is None
    client = client or httpx.Client(timeout=120)
    try:
        package = _download(client, str(last["package_url"]), MAX_PACKAGE_BYTES)
        sums = _download(client, str(last["sums_url"]), 1024 * 1024).decode(
            "utf-8", errors="replace"
        )
    except httpx.HTTPError as exc:
        raise UpdateError(
            "Falha ao baixar a atualização. Nada foi alterado; tente de novo."
        ) from exc
    finally:
        if own_client:
            client.close()
    verify_checksum(package, sums, str(last["package_name"]))
    manifest = stage_package(package, data=data)
    if parse_version(str(manifest["version"])) != parse_version(
        str(status["latest_version"])
    ):
        raise UpdateError("Versão do pacote difere da release anunciada; recusado.")
    # Backup automático antes de tocar em qualquer coisa.
    backup_service.create_backup_file(prefix="pre-atualizacao")
    activate_staged(manifest, data=data)
    return {
        "ok": True,
        "version": manifest["version"],
        "message": (
            f"Atualização para a v{manifest['version']} baixada e conferida. "
            "A plataforma vai reiniciar agora; seus dados estão preservados "
            "e um backup automático foi gravado em data/backups/."
        ),
    }
