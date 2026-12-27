"""Backup e restauração da pasta data/ (v0.10.0).

O backup é um ZIP com manifesto, o banco SQLite (cópia consistente pela
API de backup do SQLite, mesmo com a plataforma no ar) e ``media/``.
Ele contém a conexão do Spotify e a chave da API.Bible: deve ser
guardado como credencial. A restauração valida tudo antes de tocar nos
dados atuais, grava um backup automático do estado atual em
``data/backups/`` e só então troca banco e mídia; qualquer erro no
caminho deixa os dados atuais intactos.
"""

from __future__ import annotations

import io
import json
import shutil
import sqlite3
import tempfile
import zipfile
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import Any

from app.core.config import get_settings

BACKUP_FORMAT = "culto-na-tela-backup"
# Backups gerados antes do rename (v0.11.0) continuam restauráveis.
LEGACY_BACKUP_FORMAT = "plataforma-multimidia-igreja-backup"
DB_ENTRY = "plataforma.db"
MANIFEST_ENTRY = "manifest.json"
MAX_ENTRIES = 10_000
MAX_UNCOMPRESSED_BYTES = 500 * 1024 * 1024
REQUIRED_TABLES = {"songs", "settings", "playlists", "playlist_items"}


class BackupError(ValueError):
    """Backup inválido ou restauração recusada (mensagem para o operador)."""


def _now() -> datetime:
    return datetime.now(UTC)


def backup_filename(moment: datetime | None = None) -> str:
    stamp = (moment or _now()).strftime("%Y-%m-%d-%H%M%S")
    return f"backup-plataforma-igreja-{stamp}.zip"


def create_backup_bytes() -> tuple[bytes, dict[str, Any]]:
    settings = get_settings()
    db_path = settings.database_path
    if db_path is None or not db_path.exists():
        raise BackupError("Banco de dados local não encontrado para o backup.")
    manifest: dict[str, Any] = {
        "format": BACKUP_FORMAT,
        "app_version": settings.app_version,
        "created_at": _now().isoformat(),
        "contains": ["plataforma.db", "media/"],
        "warning": (
            "Contém a conexão do Spotify e a chave da API.Bible. "
            "Guarde como credencial."
        ),
    }
    buffer = io.BytesIO()
    with tempfile.TemporaryDirectory(prefix="pmi-backup-") as tmp:
        snapshot = Path(tmp) / DB_ENTRY
        source = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
        try:
            target = sqlite3.connect(snapshot)
            try:
                source.backup(target)
            finally:
                target.close()
        finally:
            source.close()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr(
                MANIFEST_ENTRY, json.dumps(manifest, ensure_ascii=False, indent=2)
            )
            archive.write(snapshot, DB_ENTRY)
            media = settings.media_path
            if media.exists():
                for path in sorted(media.rglob("*")):
                    if path.is_file():
                        archive.write(
                            path, f"media/{path.relative_to(media).as_posix()}"
                        )
    return buffer.getvalue(), manifest


def create_backup_file(prefix: str = "backup") -> Path:
    """Grava um backup completo em data/backups/ e devolve o caminho."""
    content, _manifest = create_backup_bytes()
    backups_dir = get_settings().data_path / "backups"
    backups_dir.mkdir(parents=True, exist_ok=True)
    path = backups_dir / f"{prefix}-{_now().strftime('%Y-%m-%d-%H%M%S')}.zip"
    path.write_bytes(content)
    return path


def _safe_entries(archive: zipfile.ZipFile) -> list[zipfile.ZipInfo]:
    infos = archive.infolist()
    if len(infos) > MAX_ENTRIES:
        raise BackupError("Arquivo de backup com itens demais; restauração recusada.")
    total = 0
    for info in infos:
        name = info.filename
        pure = PurePosixPath(name)
        if (
            pure.is_absolute()
            or ".." in pure.parts
            or "\\" in name
            or name.startswith("/")
        ):
            raise BackupError("Arquivo de backup com caminho inseguro; recusado.")
        if name not in (MANIFEST_ENTRY, DB_ENTRY) and not name.startswith("media/"):
            raise BackupError(
                f"Item inesperado no backup ({name}); restauração recusada."
            )
        total += info.file_size
        if total > MAX_UNCOMPRESSED_BYTES:
            raise BackupError("Backup grande demais; restauração recusada.")
    names = {info.filename for info in infos}
    if MANIFEST_ENTRY not in names or DB_ENTRY not in names:
        raise BackupError(
            "Este arquivo não é um backup da plataforma (manifesto ou banco ausente)."
        )
    return infos


def inspect_backup(content: bytes) -> dict[str, Any]:
    """Valida manifesto, estrutura e integridade do banco. Não altera nada."""
    try:
        archive = zipfile.ZipFile(io.BytesIO(content))
    except zipfile.BadZipFile as exc:
        raise BackupError("Arquivo inválido: não é um ZIP de backup.") from exc
    with archive:
        _safe_entries(archive)
        try:
            manifest = json.loads(archive.read(MANIFEST_ENTRY).decode("utf-8"))
        except (KeyError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise BackupError("Manifesto do backup ilegível; restauração recusada.") from exc
        formats = (BACKUP_FORMAT, LEGACY_BACKUP_FORMAT)
        if not isinstance(manifest, dict) or manifest.get("format") not in formats:
            raise BackupError("Este arquivo não é um backup do CultoNaTela.")
        db_bytes = archive.read(DB_ENTRY)
    with tempfile.TemporaryDirectory(prefix="pmi-inspect-") as tmp:
        candidate = Path(tmp) / DB_ENTRY
        candidate.write_bytes(db_bytes)
        try:
            connection = sqlite3.connect(f"file:{candidate}?mode=ro", uri=True)
            try:
                integrity = connection.execute("PRAGMA integrity_check").fetchone()
                tables = {
                    row[0]
                    for row in connection.execute(
                        "SELECT name FROM sqlite_master WHERE type='table'"
                    )
                }
            finally:
                connection.close()
        except sqlite3.DatabaseError as exc:
            raise BackupError("Banco dentro do backup está corrompido; recusado.") from exc
    if not integrity or integrity[0] != "ok":
        raise BackupError("Banco dentro do backup falhou na integridade; recusado.")
    if not REQUIRED_TABLES.issubset(tables):
        raise BackupError(
            "Backup de versão incompatível (tabelas da plataforma ausentes)."
        )
    return manifest


def restore_backup(content: bytes) -> dict[str, Any]:
    """Restaura após validar; backup automático do estado atual antes."""
    manifest = inspect_backup(content)
    settings = get_settings()
    data_path = settings.data_path
    db_path = settings.database_path
    if db_path is None:
        raise BackupError("Banco de dados local não configurado para restauração.")
    data_path.mkdir(parents=True, exist_ok=True)

    # Backup automático do estado atual (fora do ZIP restaurado).
    pre_bytes, _ = create_backup_bytes()
    backups_dir = data_path / "backups"
    backups_dir.mkdir(parents=True, exist_ok=True)
    pre_name = f"pre-restauracao-{_now().strftime('%Y-%m-%d-%H%M%S')}.zip"
    (backups_dir / pre_name).write_bytes(pre_bytes)

    staging = Path(tempfile.mkdtemp(prefix=".restore-", dir=data_path))
    old_db = data_path / ".plataforma.db.antes"
    old_media = data_path / ".media-antes"
    swapped_db = swapped_media = False
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            for info in _safe_entries(archive):
                if info.is_dir():
                    continue
                destination = staging / info.filename
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_bytes(archive.read(info.filename))
        staged_db = staging / DB_ENTRY
        staged_media = staging / "media"

        # Fecha conexões antes de trocar o arquivo do banco.
        from app.db.session import engine, init_db

        engine.dispose()
        if old_db.exists():
            old_db.unlink()
        if db_path.exists():
            db_path.replace(old_db)
        staged_db.replace(db_path)
        swapped_db = True
        if old_media.exists():
            shutil.rmtree(old_media)
        if settings.media_path.exists():
            settings.media_path.replace(old_media)
        if staged_media.exists():
            staged_media.replace(settings.media_path)
        else:
            settings.media_path.mkdir(parents=True, exist_ok=True)
        swapped_media = True
        init_db()  # migrações idempotentes sobre o banco restaurado
    except Exception:
        # Rollback: dados atuais voltam ao lugar.
        try:
            from app.db.session import engine

            engine.dispose()
            if swapped_db and old_db.exists():
                if db_path.exists():
                    db_path.unlink()
                old_db.replace(db_path)
            if swapped_media and old_media.exists():
                if settings.media_path.exists():
                    shutil.rmtree(settings.media_path)
                old_media.replace(settings.media_path)
        except Exception:
            pass
        raise
    finally:
        shutil.rmtree(staging, ignore_errors=True)
        if old_db.exists():
            old_db.unlink()
        if old_media.exists():
            shutil.rmtree(old_media, ignore_errors=True)
    return {
        "ok": True,
        "manifest": manifest,
        "pre_restore_backup": f"backups/{pre_name}",
        "message": (
            "Backup restaurado. Recarregue a página do operador; se algo "
            "parecer fora do lugar, o estado anterior ficou em "
            f"data/backups/{pre_name}."
        ),
    }
