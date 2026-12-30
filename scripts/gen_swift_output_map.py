#!/usr/bin/env python3
"""Generate an incremental swiftc output-file-map.json and prune stale build artifacts."""
from __future__ import annotations

import json
import os
import sys
import tempfile


def build_output_map(sources_dir: str, obj_dir: str) -> int:
    """Writes <obj_dir>/output-file-map.json for all *.swift under <sources_dir>."""
    src_root = os.path.realpath(sources_dir)
    obj_root = os.path.realpath(obj_dir)
    objects_dir = os.path.join(obj_root, "objects")
    deps_dir = os.path.join(obj_root, "deps")
    os.makedirs(objects_dir, exist_ok=True)
    os.makedirs(deps_dir, exist_ok=True)

    swift_files: list[str] = []
    for root, _, files in os.walk(src_root):
        for name in files:
            if name.endswith(".swift"):
                swift_files.append(os.path.join(root, name))
    swift_files.sort()

    output_map: dict[str, dict[str, str]] = {
        "": {"swift-dependencies": os.path.join(obj_root, "master.swiftdeps")}
    }
    active_stems: set[str] = set()
    for path in swift_files:
        rel = os.path.relpath(path, src_root)
        stem = rel[:-6].replace(os.sep, "__")
        active_stems.add(stem)
        output_map[path] = {
            "object": os.path.join(objects_dir, f"{stem}.o"),
            "swift-dependencies": os.path.join(deps_dir, f"{stem}.swiftdeps"),
            "dependencies": os.path.join(deps_dir, f"{stem}.d"),
        }

    # Prune stale .o / .swiftdeps / .d from deleted or renamed .swift files
    for directory, exts in ((objects_dir, (".o",)), (deps_dir, (".swiftdeps", ".d"))):
        for entry in os.listdir(directory):
            for ext in exts:
                if entry.endswith(ext) and entry[: -len(ext)] not in active_stems:
                    try:
                        os.remove(os.path.join(directory, entry))
                    except OSError:
                        pass
                    break

    map_path = os.path.join(obj_root, "output-file-map.json")
    payload = json.dumps(output_map, indent=2, sort_keys=True) + "\n"
    try:
        with open(map_path, "r", encoding="utf-8") as fh:
            if fh.read() == payload:
                return 0
    except OSError:
        pass

    fd, tmp_path = tempfile.mkstemp(prefix=".output-file-map.", dir=obj_root)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(payload)
        os.replace(tmp_path, map_path)
    finally:
        if os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass
    return 0


def main() -> int:
    if len(sys.argv) != 3:
        sys.stderr.write("Usage: gen_swift_output_map.py <sources_dir> <obj_dir>\n")
        return 2
    return build_output_map(sys.argv[1], sys.argv[2])


if __name__ == "__main__":
    raise SystemExit(main())
