"""One-command SOFC archive processing. Keep supplementary files local."""

from hashlib import sha256
import json
from pathlib import Path, PurePosixPath
from zipfile import ZipFile

from evidence_audit import write_atomic



def file_hash(path):
    with path.open("rb") as fh:
        h = sha256()
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
        return h.hexdigest()


def role_for(path, selection):
    import re
    if path.suffix.lower() != ".pdf":
        return "supplement"
    if selection is not None:
        return "paper" if path.as_posix() in selection else "skip"
    si = re.search(r"(?i)(?:^|[._ -])(?:si|esi|supp|supplementary|supplement|supporting|mmc\d+|suppl)(?:[._ -]|$)|补充|附录|_s\d+$|supplmat|_suppl", path.stem)
    return "supplement" if si or len(path.parts) != 1 else "paper"


def stage(archive, root, selection=None, *, sort_members=False):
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
        members = list(z.infolist())
        if sort_members:
            members.sort(key=lambda e: e.filename.replace(chr(92), "/"))
        for m in members:
            if m.is_dir():
                continue
            path = PurePosixPath(m.filename.replace("\\", "/"))
            if path.is_absolute() or ".." in path.parts or ":" in str(path):
                raise ValueError("Invalid archive path.")
            suffix = path.suffix.lower()
            role = role_for(path, selection)
            if role == "skip":
                continue
            item = dict(member=m.filename, size=m.file_size, role=role)
            entries.append(item)
            if suffix not in (".pdf", ".xlsx", ".docx"):
                item["status"] = "inventory_only"
                continue
            if m.file_size > 256 * 1024**2:
                raise ValueError("Oversize input member.")
            data = z.read(m)
            key = sha256(data).hexdigest()
            name = ("papers/" if role == "paper" else "tables/") + key + suffix
            if suffix == ".pdf" and role != "paper":
                name += ".bin"  # Local SI scan only. Never send these to the PDF reader.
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
        raise ValueError("Place papers at the input root or use --pdf-source-list for nested papers.")
    write_atomic(previous, dict(sha256=digest, entries=entries))
    write_atomic(root / "papers.json", selected)
    return len(selected)


def main():
    from run_incremental_distillation import main as run
    run()


if __name__ == "__main__":
    main()
