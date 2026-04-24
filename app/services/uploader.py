from __future__ import annotations

from pathlib import Path
import shutil
from typing import Callable

from app.services.downloader import sanitize_title


def normalize_remote_subdir(raw_subdir: str) -> str:
    parts = []
    for part in Path(raw_subdir).parts:
        if part in ("", ".", "/"):
            continue
        safe = sanitize_title(part, max_len=80)
        if safe and safe != "..":
            parts.append(safe)
    return "/".join(parts)


def copy_to_nas_mount(
    source_dir: Path,
    nas_mount_path: Path,
    remote_subdir: str,
    log: Callable[[str], None],
) -> Path:
    if not source_dir.is_dir():
        raise FileNotFoundError(f"source dir not found: {source_dir}")
    if not nas_mount_path.exists():
        raise FileNotFoundError(f"nas mount path not found: {nas_mount_path}")

    safe_subdir = normalize_remote_subdir(remote_subdir)
    if not safe_subdir:
        raise ValueError("remote_subdir resolved to empty path")

    target_dir = nas_mount_path / safe_subdir
    target_dir.mkdir(parents=True, exist_ok=True)
    log(f"copying files to NAS path: {target_dir}")

    for entry in source_dir.iterdir():
        destination = target_dir / entry.name
        if entry.is_dir():
            shutil.copytree(entry, destination, dirs_exist_ok=True)
        else:
            shutil.copy2(entry, destination)

    return target_dir
