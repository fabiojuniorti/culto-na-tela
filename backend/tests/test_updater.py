"""Atualização automática: check, checksum, overlay e rollback."""

from __future__ import annotations

import hashlib
import io
import json
import zipfile
from pathlib import Path

import httpx
import pytest

from app.services import updater


def _package(version: str = "0.12.0", requires_rebuild: bool = False) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(
            "manifest.json",
            json.dumps({"version": version, "requires_rebuild": requires_rebuild}),
        )
        archive.writestr("backend/app/main.py", "# novo\n")
        archive.writestr("frontend/index.html", "<html>novo</html>")
    return buffer.getvalue()


def _client(release: dict, files: dict[str, bytes]) -> httpx.Client:
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.endswith("/releases/latest"):
            return httpx.Response(200, json=release)
        for suffix, content in files.items():
            if url.endswith(suffix):
                return httpx.Response(200, content=content)
        return httpx.Response(404)

    return httpx.Client(transport=httpx.MockTransport(handler))


def _release(package: bytes, tag: str = "v0.12.0") -> tuple[dict, dict[str, bytes]]:
    name = f"plataforma-atualizacao-{tag}.zip"
    sums = f"{hashlib.sha256(package).hexdigest()}  {name}\n".encode()
    release = {
        "tag_name": tag,
        "html_url": "https://github.com/x/y/releases/tag/" + tag,
        "body": "Notas da versão",
        "assets": [
            {"name": name, "browser_download_url": f"https://example.test/{name}"},
            {"name": "SHA256SUMS.txt", "browser_download_url": "https://example.test/SHA256SUMS.txt"},
        ],
    }
    return release, {name: package, "SHA256SUMS.txt": sums}


def test_check_nova_versao_e_ja_atualizado(tmp_path: Path) -> None:
    package = _package()
    release, files = _release(package)
    status = updater.check_for_update(client=_client(release, files), data=tmp_path)
    assert status["update_available"] is True
    assert status["latest_version"] == "0.12.0"

    release, files = _release(package, tag="v0.11.0")
    status = updater.check_for_update(client=_client(release, files), data=tmp_path)
    assert status["update_available"] is False


def test_check_offline_nao_quebra(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("offline", request=request)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    status = updater.check_for_update(client=client, data=tmp_path)
    assert status["update_available"] is False
    assert "sem internet" in (status["check_error"] or "")


def test_checksum_invalido_recusa(tmp_path: Path) -> None:
    package = _package()
    release, files = _release(package)
    files["SHA256SUMS.txt"] = b"0" * 64 + b"  plataforma-atualizacao-v0.12.0.zip\n"
    with pytest.raises(updater.UpdateError, match="soma de verificação"):
        updater.apply_update(client=_client(release, files), data=tmp_path)
    assert not (tmp_path / "app-overlay").exists()


def test_round_trip_preserva_dados_e_rollback(tmp_path: Path, monkeypatch) -> None:
    # Dados da igreja que não podem ser tocados.
    (tmp_path / "plataforma.db").write_bytes(b"banco")
    (tmp_path / "media").mkdir()
    (tmp_path / "media" / "fundo.png").write_bytes(b"img")
    monkeypatch.setattr(
        "app.services.backup.create_backup_file",
        lambda prefix="backup": tmp_path / "backups" / "pre.zip",
    )
    package = _package()
    release, files = _release(package)
    result = updater.apply_update(client=_client(release, files), data=tmp_path)
    assert result["version"] == "0.12.0"
    assert (tmp_path / "app-overlay" / "frontend" / "index.html").exists()
    assert (tmp_path / "plataforma.db").read_bytes() == b"banco"
    assert (tmp_path / "media" / "fundo.png").read_bytes() == b"img"
    status = updater.update_status(data=tmp_path)
    assert status["state"] == "pending_health"

    # Segunda atualização guarda a anterior; rollback restaura.
    package2 = _package("0.13.0")
    release2, files2 = _release(package2, tag="v0.13.0")
    updater.apply_update(client=_client(release2, files2), data=tmp_path)
    manifest = json.loads(
        (tmp_path / "app-overlay" / "manifest.json").read_text(encoding="utf-8")
    )
    assert manifest["version"] == "0.13.0"
    updater.rollback(data=tmp_path)
    manifest = json.loads(
        (tmp_path / "app-overlay" / "manifest.json").read_text(encoding="utf-8")
    )
    assert manifest["version"] == "0.12.0"
    assert (tmp_path / "plataforma.db").read_bytes() == b"banco"


def test_pacote_com_traversal_e_rebuild_recusados(tmp_path: Path) -> None:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("manifest.json", json.dumps({"version": "0.12.0"}))
        archive.writestr("../fora.txt", "x")
        archive.writestr("backend/app/main.py", "x")
        archive.writestr("frontend/index.html", "x")
    with pytest.raises(updater.UpdateError, match="inesperado"):
        updater.stage_package(buffer.getvalue(), data=tmp_path)

    with pytest.raises(updater.UpdateError, match="infraestrutura"):
        updater.stage_package(_package(requires_rebuild=True), data=tmp_path)
