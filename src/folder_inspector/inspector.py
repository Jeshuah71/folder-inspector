from __future__ import annotations

import fnmatch
import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple


DEFAULT_EXCLUDE_DIRS = {".git", ".hg", ".svn", "__pycache__", ".mypy_cache", ".pytest_cache", "venv", ".venv", "node_modules"}


@dataclass(frozen=True)
class FileInfo:
    path: str
    size: int


@dataclass
class Report:
    root: str
    total_files: int
    total_bytes: int
    by_extension: Dict[str, Dict[str, int]]  # ext -> {"files": int, "bytes": int}
    largest_files: List[FileInfo]
    duplicates: List[List[FileInfo]]  # groups of dup files

    def to_dict(self) -> dict:
        return {
            "root": self.root,
            "total_files": self.total_files,
            "total_bytes": self.total_bytes,
            "by_extension": self.by_extension,
            "largest_files": [fi.__dict__ for fi in self.largest_files],
            "duplicates": [[fi.__dict__ for fi in group] for group in self.duplicates],
        }

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=2)


def format_bytes(n: int) -> str:
    # Simple, readable formatter
    units = ["B", "KB", "MB", "GB", "TB"]
    value = float(n)
    idx = 0
    while value >= 1024 and idx < len(units) - 1:
        value /= 1024.0
        idx += 1
    if idx == 0:
        return f"{int(value)} {units[idx]}"
    return f"{value:.2f} {units[idx]}"


def iter_files(
    root: Path,
    *,
    follow_symlinks: bool = False,
    exclude_dirs: Optional[set[str]] = None,
    exclude_globs: Optional[List[str]] = None,
) -> Iterable[Path]:
    exclude_dirs = exclude_dirs or set(DEFAULT_EXCLUDE_DIRS)
    exclude_globs = exclude_globs or []

    def is_excluded(p: Path) -> bool:
        name = p.name
        if p.is_dir():
            if name in exclude_dirs:
                return True
        for pat in exclude_globs:
            # match both relative and basename patterns
            rel = str(p.relative_to(root))
            if fnmatch.fnmatch(name, pat) or fnmatch.fnmatch(rel, pat):
                return True
        return False

    stack = [root]
    while stack:
        current = stack.pop()
        try:
            for entry in current.iterdir():
                try:
                    if not follow_symlinks and entry.is_symlink():
                        continue
                    if is_excluded(entry):
                        continue
                    if entry.is_dir():
                        stack.append(entry)
                    elif entry.is_file():
                        yield entry
                except OSError:
                    # unreadable entry -> skip
                    continue
        except OSError:
            # unreadable directory -> skip
            continue


def sha256_file(path: Path, *, chunk_size: int = 1024 * 1024) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            chunk = f.read(chunk_size)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def inspect_folder(
    root: str | Path,
    *,
    top_n: int = 10,
    ext_n: int = 12,
    include_duplicates: bool = False,
    follow_symlinks: bool = False,
    exclude_dirs: Optional[set[str]] = None,
    exclude_globs: Optional[List[str]] = None,
    max_hash_mb: int = 50,
) -> Report:
    root = Path(root).resolve()
    if not root.exists() or not root.is_dir():
        raise ValueError(f"Ruta inválida: {root}")

    total_files = 0
    total_bytes = 0
    by_ext: Dict[str, Dict[str, int]] = {}
    sizes: List[Tuple[int, Path]] = []

    # For duplicates
    size_buckets: Dict[int, List[Path]] = {}

    for fp in iter_files(
        root,
        follow_symlinks=follow_symlinks,
        exclude_dirs=exclude_dirs,
        exclude_globs=exclude_globs,
    ):
        try:
            st = fp.stat()
        except OSError:
            continue

        size = int(st.st_size)
        total_files += 1
        total_bytes += size
        sizes.append((size, fp))

        ext = fp.suffix.lower() if fp.suffix else "(sin_ext)"
        slot = by_ext.setdefault(ext, {"files": 0, "bytes": 0})
        slot["files"] += 1
        slot["bytes"] += size

        if include_duplicates and size > 0:
            size_buckets.setdefault(size, []).append(fp)

    sizes.sort(reverse=True, key=lambda x: x[0])
    largest = [FileInfo(path=str(p.relative_to(root)), size=s) for s, p in sizes[: max(0, top_n)]]

    # Extension ranking
    # (kept in dict, but caller can print top ext_n)
    # We'll keep full by_ext, printing can truncate.

    duplicates: List[List[FileInfo]] = []
    if include_duplicates:
        max_bytes = max_hash_mb * 1024 * 1024
        # Only sizes with >1 candidate
        candidates = [(sz, paths) for sz, paths in size_buckets.items() if len(paths) > 1]
        for sz, paths in sorted(candidates, key=lambda x: x[0], reverse=True):
            # skip huge files by default (configurable)
            if sz > max_bytes:
                continue
            hashes: Dict[str, List[Path]] = {}
            for p in paths:
                try:
                    h = sha256_file(p)
                except OSError:
                    continue
                hashes.setdefault(h, []).append(p)
            for _, group in hashes.items():
                if len(group) > 1:
                    duplicates.append([FileInfo(path=str(g.relative_to(root)), size=sz) for g in group])

    # Sort duplicates groups by total bytes desc
    duplicates.sort(key=lambda group: sum(fi.size for fi in group), reverse=True)

    return Report(
        root=str(root),
        total_files=total_files,
        total_bytes=total_bytes,
        by_extension=by_ext,
        largest_files=largest,
        duplicates=duplicates,
    )


def render_human(report: Report, *, top_ext: int = 12) -> str:
    lines: List[str] = []
    lines.append(f"📁 Root: {report.root}")
    lines.append(f"🧾 Archivos: {report.total_files}")
    lines.append(f"💾 Tamaño total: {format_bytes(report.total_bytes)}")
    lines.append("")

    # Extensions sorted by bytes desc
    ext_sorted = sorted(report.by_extension.items(), key=lambda kv: kv[1]["bytes"], reverse=True)
    lines.append(f"🧩 Top extensiones (por bytes) — mostrando {min(top_ext, len(ext_sorted))}:")
    for ext, stats in ext_sorted[:top_ext]:
        lines.append(f"  - {ext:10s}  {stats['files']:6d} files  {format_bytes(stats['bytes']):>10s}")
    lines.append("")

    lines.append("📦 Archivos más grandes:")
    if not report.largest_files:
        lines.append("  (no hay archivos)")
    else:
        for fi in report.largest_files:
            lines.append(f"  - {format_bytes(fi.size):>10s}  {fi.path}")
    lines.append("")

    if report.duplicates:
        lines.append(f"🧬 Duplicados detectados (grupos): {len(report.duplicates)}")
        for i, group in enumerate(report.duplicates[:20], start=1):
            lines.append(f"  Grupo {i} ({format_bytes(group[0].size)} c/u, {len(group)} archivos):")
            for fi in group:
                lines.append(f"    - {fi.path}")
        if len(report.duplicates) > 20:
            lines.append("  … (más grupos omitidos)")
    else:
        lines.append("🧬 Duplicados: (no se detectaron o no se solicitó cálculo)")

    return "\n".join(lines)
