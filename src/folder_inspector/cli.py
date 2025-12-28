from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .inspector import DEFAULT_EXCLUDE_DIRS, inspect_folder, render_human


def parse_csv_set(value: str) -> set[str]:
    parts = [p.strip() for p in value.split(",")]
    return {p for p in parts if p}


def parse_csv_list(value: str) -> list[str]:
    parts = [p.strip() for p in value.split(",")]
    return [p for p in parts if p]


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="folder-inspector",
        description="Inspecciona una carpeta y genera un reporte (tamaño, extensiones, top archivos, duplicados).",
    )
    p.add_argument("path", type=str, help="Ruta a inspeccionar")
    p.add_argument("--top", type=int, default=10, help="Cantidad de archivos más grandes a mostrar (default: 10)")
    p.add_argument("--ext", type=int, default=12, help="Cantidad de extensiones a mostrar (default: 12)")
    p.add_argument("--duplicates", action="store_true", help="Detectar duplicados por hash (puede tardar)")
    p.add_argument("--max-hash-mb", type=int, default=50, help="Máx tamaño (MB) para hashear archivos (default: 50)")
    p.add_argument("--follow-symlinks", action="store_true", help="Seguir symlinks (default: no)")
    p.add_argument(
        "--exclude-dirs",
        type=str,
        default=",".join(sorted(DEFAULT_EXCLUDE_DIRS)),
        help="Carpetas a excluir (CSV).",
    )
    p.add_argument(
        "--exclude",
        type=str,
        default="",
        help='Patrones glob a excluir (CSV). Ej: "*.log,dist/*,build/*"',
    )
    p.add_argument("--json", action="store_true", help="Salida en JSON")
    return p


def main(argv: list[str] | None = None) -> int:
    argv = argv if argv is not None else sys.argv[1:]
    args = build_parser().parse_args(argv)

    root = Path(args.path)

    try:
        report = inspect_folder(
            root,
            top_n=max(0, args.top),
            ext_n=max(0, args.ext),
            include_duplicates=bool(args.duplicates),
            follow_symlinks=bool(args.follow_symlinks),
            exclude_dirs=parse_csv_set(args.exclude_dirs),
            exclude_globs=parse_csv_list(args.exclude) if args.exclude else [],
            max_hash_mb=max(1, int(args.max_hash_mb)),
        )
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        return 2

    if args.json:
        print(report.to_json())
    else:
        print(render_human(report, top_ext=max(0, args.ext)))

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
