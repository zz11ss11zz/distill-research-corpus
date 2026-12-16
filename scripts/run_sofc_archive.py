"""One-command SOFC archive processing. Keep supplementary files local."""

import argparse
from hashlib import sha256
import json
from pathlib import Path, PurePosixPath
import subprocess
import sys
from zipfile import ZipFile

from evidence_audit import write_atomic

SCRIPTS = Path(__file__).resolve().parent


def file_hash(path):
    with path.open("rb") as fh:
        h = sha256()
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
        return h.hexdigest()


def stage(archive, root):
    """Never extract a member-supplied path. Keep aliases in the manifest."""
    entries, selected, seen = [], [], set()
    root = root.resolve()
    root.mkdir(parents=True, exist_ok=True)
    digest = file_hash(archive)
    previous = root / "archive.json"
    if previous.exists():
        if json.loads(previous.read_text(encoding="utf-8"))["sha256"] != digest:
            raise ValueError("Use a separate output directory for a different archive.")
    elif any(root.iterdir()):
        raise ValueError("Select an empty output directory.")
    with ZipFile(archive) as z:
        if len(z.infolist()) > 10000 or sum(i.file_size for i in z.infolist()) > 2**32:
            raise ValueError("Split this archive into smaller batches.")
        for m in z.infolist():
            if m.is_dir():
                continue
            path = PurePosixPath(m.filename.replace("\\", "/"))
            if path.is_absolute() or ".." in path.parts or ":" in str(path):
                raise ValueError("Invalid archive path.")
            suffix = path.suffix.lower()
            role = "paper" if len(path.parts) == 1 and suffix == ".pdf" else "supplement"
            item = dict(member=m.filename, size=m.file_size, role=role)
            entries.append(item)
            if suffix not in (".pdf", ".xlsx", ".docx") or (suffix == ".pdf" and role != "paper"):
                item["status"] = "inventory_only"
                continue
            if m.file_size > 256 * 1024**2:
                raise ValueError("Oversize input member.")
            data = z.read(m)
            key = sha256(data).hexdigest()
            name = ("papers/" if role == "paper" else "tables/") + key + suffix
            item.update(path=name, sha256=key)
            dst = root / name
            if not dst.resolve().is_relative_to(root) or dst.is_symlink():
                raise ValueError("Unsafe output path.")
            if name in seen:
                item["status"] = "alias"
                continue
            seen.add(name)
            dst.parent.mkdir(exist_ok=True)
            if dst.exists():
                if file_hash(dst) != key:
                    raise ValueError("Changed staged input.")
            else:
                with dst.open("xb") as fh:
                    fh.write(data)
            if role == "paper":
                selected.append(name)
            item["status"] = "staged"
    if not selected:
        raise ValueError("Place primary PDFs at the root of the ZIP.")
    write_atomic(previous, dict(sha256=digest, entries=entries))
    write_atomic(root / "papers.json", selected)
    return len(selected)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--archive",
        required=True,
        type=Path,
        help="ZIP with primary PDFs at root and local author XLSX files",
    )
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument(
        "--local-only",
        action="store_true",
        help="Rebuild points from an existing complete strict run, without a reader call",
    )
    args = parser.parse_args()
    root = args.output.resolve()
    count = stage(args.archive, root)
    print(f"{count} distinct primary PDFs. Supplements stay offline.", flush=True)
    if not args.local_only:
        subprocess.run(
            [
                sys.executable,
                "-B",
                str(SCRIPTS / "run_incremental_distillation.py"),
                "--pdf-dir",
                str(root),
                "--preset",
                "sofc",
                "--pdf-source-list",
                "papers.json",
                "--output",
                "results",
                "--verification",
                "strict",
                "--workers",
                "auto",
            ],
            check=True,
        )
    subprocess.run(
        [sys.executable, "-B", str(SCRIPTS / "discover_asr.py"), "--root", str(root)], check=True
    )


if __name__ == "__main__":
    main()
