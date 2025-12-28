import tempfile
from pathlib import Path

from folder_inspector.inspector import inspect_folder


def write(p: Path, content: bytes):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(content)


def test_basic_report_counts():
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        write(root / "a.txt", b"hello")
        write(root / "b.md", b"markdown")
        write(root / "sub" / "c.txt", b"world")

        r = inspect_folder(root, top_n=5, include_duplicates=False)

        assert r.total_files == 3
        assert r.total_bytes == len(b"hello") + len(b"markdown") + len(b"world")
        assert ".txt" in r.by_extension
        assert ".md" in r.by_extension
        assert r.by_extension[".txt"]["files"] == 2


def test_duplicates_detection():
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        payload = b"same-content"
        write(root / "x.bin", payload)
        write(root / "y.bin", payload)
        write(root / "z.bin", b"other")

        r = inspect_folder(root, include_duplicates=True, max_hash_mb=1)

        # Expect at least one duplicate group with 2 files
        assert any(len(group) == 2 for group in r.duplicates)
