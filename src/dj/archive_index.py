"""Generation-keyed archive index helpers for immutable playlist snapshots."""
from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any, Dict, Iterable, Optional
import uuid

from core.atomic_io import atomic_write_json

ID_MAP_FILENAME = "_id_map.json"


def new_generation_id(now: Optional[datetime] = None) -> str:
    """Returns a unique, sortable generation snapshot ID."""
    dt = now or datetime.now(timezone.utc)
    return f"gen_{dt.strftime('%Y%m%dT%H%M%SZ')}_{uuid.uuid4().hex[:6]}"


def is_internal_archive_file(filename: str) -> bool:
    """True for internal index/slug files that are not standalone archive snapshots."""
    return str(filename or "").startswith("_")


def load_id_map(archive_dir: Path) -> Dict[str, str]:
    """Loads server playlist_id -> latest generation_id pointer map."""
    map_path = archive_dir / ID_MAP_FILENAME
    if not map_path.exists():
        return {}
    try:
        with open(map_path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        if isinstance(data, dict):
            return {str(k): str(v) for k, v in data.items() if k and v}
    except Exception:
        pass
    return {}


def update_id_map(archive_dir: Path, playlist_id: str, generation_id: str) -> None:
    """Points server playlist_id to its latest immutable generation_id."""
    pid = str(playlist_id or "").strip()
    gid = str(generation_id or "").strip()
    if not pid or not gid:
        return
    mapping = load_id_map(archive_dir)
    if mapping.get(pid) == gid:
        return
    mapping[pid] = gid
    atomic_write_json(archive_dir / ID_MAP_FILENAME, mapping)


def resolve_mapped_generation(archive_dir: Path, playlist_id: str) -> Optional[str]:
    """Returns the latest generation_id for a server playlist_id, if mapped."""
    pid = str(playlist_id or "").strip()
    if not pid:
        return None
    return load_id_map(archive_dir).get(pid)


def remove_from_id_map(archive_dir: Path, removed_ids: Iterable[str]) -> None:
    """Prunes map entries whose key or target generation_id was deleted."""
    targets = {str(x).strip() for x in removed_ids if str(x).strip()}
    if not targets:
        return
    mapping = load_id_map(archive_dir)
    if not mapping:
        return
    filtered = {k: v for k, v in mapping.items() if k not in targets and v not in targets}
    if len(filtered) != len(mapping):
        atomic_write_json(archive_dir / ID_MAP_FILENAME, filtered)
