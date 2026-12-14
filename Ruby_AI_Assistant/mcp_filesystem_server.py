"""
Ruby AI - Filesystem MCP Server (pure Python, Node.js thevai illa)
==================================================================
Safe file tools for OpenCode.

SECURITY:
- Only folders in ALLOWED_FOLDERS (+ SAFE_FOLDERS env) can be read.
- Writing allowed only inside Ruby_AI_Assistant workspace.
- delete_file always needs confirm=True (Ruby AI must ask Rubash YES/NO first).
"""

from __future__ import annotations

import os
import shutil
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ruby_mcp_core import RubyMCPServer  # noqa: E402

WORKSPACE = Path(__file__).resolve().parent

ALLOWED_FOLDERS = [
    WORKSPACE,
    Path.home() / "Downloads",
    Path.home() / "Documents",
    Path.home() / "Desktop",
]

MAX_READ_BYTES = 300_000
MAX_LIST_ITEMS = 500

server = RubyMCPServer("ruby-filesystem", "1.0.0")


def _allowed_roots() -> list[Path]:
    roots: list[Path] = []
    for folder in ALLOWED_FOLDERS:
        try:
            roots.append(folder.resolve())
        except OSError:
            continue
    for chunk in os.getenv("SAFE_FOLDERS", "").split(";"):
        chunk = chunk.strip()
        if chunk:
            try:
                roots.append(Path(chunk).expanduser().resolve())
            except OSError:
                pass
    return roots


def _resolve_safe(raw_path: str, must_exist: bool = False) -> Path:
    path = Path(raw_path).expanduser()
    if not path.is_absolute():
        path = WORKSPACE / path
    path = path.resolve()

    for root in _allowed_roots():
        if path == root or root in path.parents:
            if must_exist and not path.exists():
                raise FileNotFoundError(f"Ithu kidaikkala: {path}")
            return path

    allowed = "\n".join(f"  - {root}" for root in _allowed_roots())
    raise PermissionError(
        f"Security block: {path} allowed folder-la illa.\nAllowed folders:\n{allowed}"
    )


@server.tool()
def list_allowed_folders() -> str:
    """Ella allowed folders-um kaattu (Ruby AI enge ellam access panna mudiyum)."""
    return "\n".join(f"- {root}" for root in _allowed_roots())


@server.tool()
def list_files(folder: str = "", recursive: bool = False, limit: int = 100) -> str:
    """Oru folder-la irukkura files-ah list pannu (size + modified time-oda)."""
    target = _resolve_safe(folder, must_exist=True)
    if not target.is_dir():
        raise NotADirectoryError(f"Idhu folder illa: {target}")

    limit = max(1, min(limit, MAX_LIST_ITEMS))
    pattern = "**/*" if recursive else "*"

    rows: list[str] = []
    for item in sorted(target.glob(pattern)):
        try:
            stat = item.stat()
        except OSError:
            continue
        kind = "DIR " if item.is_dir() else "FILE"
        rows.append(
            f"{kind} | {stat.st_size / 1024:10.1f} KB | "
            f"{datetime.fromtimestamp(stat.st_mtime):%Y-%m-%d %H:%M} | {item}"
        )
        if len(rows) >= limit:
            rows.append(f"... (limit {limit} reached)")
            break

    if not rows:
        return f"Empty folder: {target}"
    return f"{target}\n" + "\n".join(rows)


@server.tool()
def read_text_file(path: str, max_bytes: int = 50000) -> str:
    """Oru text/csv/json/md file-ah padichu kaattu (max 300KB)."""
    file_path = _resolve_safe(path, must_exist=True)
    if not file_path.is_file():
        raise IsADirectoryError(f"Idhu file illa: {file_path}")

    max_bytes = max(1, min(max_bytes, MAX_READ_BYTES))
    with open(file_path, "rb") as fh:
        raw = fh.read(max_bytes)

    text = raw.decode("utf-8", errors="replace")
    suffix = ""
    if file_path.stat().st_size > max_bytes:
        suffix = f"\n\n... (periya file, first {max_bytes} bytes mattum)"
    return f"File: {file_path}\n---\n{text}{suffix}"


@server.tool()
def search_files(folder: str, keyword: str, limit: int = 50) -> str:
    """Folder-la keyword match aagura file names search pannu."""
    target = _resolve_safe(folder, must_exist=True)
    needle = keyword.lower().strip()
    if not needle:
        raise ValueError("Keyword empty-a irukka koodadhu.")

    limit = max(1, min(limit, MAX_LIST_ITEMS))
    hits: list[str] = []
    for item in target.rglob("*"):
        if needle in item.name.lower():
            try:
                size_kb = item.stat().st_size / 1024
            except OSError:
                size_kb = 0
            hits.append(f"{size_kb:10.1f} KB | {item}")
            if len(hits) >= limit:
                break

    if not hits:
        return f"'{keyword}' match aagura file illa: {target}"
    return "\n".join(hits)


@server.tool()
def read_file_info(path: str) -> str:
    """Oru file/folder patha pathi details kaattu."""
    target = _resolve_safe(path, must_exist=True)
    stat = target.stat()
    kind = "Folder" if target.is_dir() else "File"
    size_mb = stat.st_size / (1024 * 1024) if target.is_file() else 0.0
    return (
        f"Type: {kind}\n"
        f"Path: {target}\n"
        f"Size: {size_mb:.3f} MB\n"
        f"Created: {datetime.fromtimestamp(stat.st_ctime):%Y-%m-%d %H:%M}\n"
        f"Modified: {datetime.fromtimestamp(stat.st_mtime):%Y-%m-%d %H:%M}"
    )


@server.tool()
def write_text_file(path: str, content: str) -> str:
    """Ruby workspace-la mattum puthu text file create/edit pannu."""
    target = _resolve_safe(path)
    workspace = WORKSPACE.resolve()
    if target != workspace and workspace not in target.parents:
        raise PermissionError(
            f"Write ellam Ruby_AI_Assistant folder-la mattum: {workspace}\n"
            f"Neenga kettadhu: {target}"
        )
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return f"Write pannitten: {target} ({len(content)} chars)"


@server.tool()
def organize_folder(folder: str, dry_run: bool = True) -> str:
    """Files-ah category folders-la sort pannu (Images, Documents, Spreadsheets, Financial, Code, Archives, Media, Others). dry_run=True na plan mattum kaattum."""
    target = _resolve_safe(folder, must_exist=True)
    if not target.is_dir():
        raise NotADirectoryError(f"Idhu folder illa: {target}")

    buckets = {
        "Images": {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".svg", ".heic"},
        "Documents": {".pdf", ".doc", ".docx", ".txt", ".md", ".rtf", ".pptx"},
        "Spreadsheets": {".xlsx", ".xls", ".xlsm", ".ods"},
        "Financial": {".csv", ".tsv", ".json"},
        "Code": {".py", ".js", ".ts", ".html", ".css", ".bat", ".ps1", ".ipynb"},
        "Archives": {".zip", ".rar", ".7z", ".tar", ".gz"},
        "Media": {".mp3", ".mp4", ".wav", ".mkv", ".mov", ".webm"},
    }

    plan: dict[str, list[Path]] = {}
    for item in target.iterdir():
        if not item.is_file():
            continue
        bucket = "Others"
        for name, exts in buckets.items():
            if item.suffix.lower() in exts:
                bucket = name
                break
        plan.setdefault(bucket, []).append(item)

    if not plan:
        return f"Sort panna files edhuvum illa: {target}"

    lines = [f"Folder: {target}",
             f"Mode: {'DRY RUN (plan only)' if dry_run else 'REAL MOVE'}",
             ""]
    moved = 0
    for bucket, items in sorted(plan.items()):
        lines.append(f"[{bucket}] -> {len(items)} file(s)")
        for file in items:
            lines.append(f"   - {file.name}")
            if not dry_run:
                dest_dir = target / bucket
                dest_dir.mkdir(exist_ok=True)
                dest = dest_dir / file.name
                if dest.exists():
                    dest = dest_dir / f"{file.stem}_{datetime.now():%Y%m%d_%H%M%S}{file.suffix}"
                shutil.move(str(file), str(dest))
                moved += 1

    lines.append("")
    if dry_run:
        lines.append("Ithu verum plan. Rubash YES sonna appuram dry_run=False-la run pannalam.")
    else:
        lines.append(f"Total {moved} file(s) move pannitten.")
    return "\n".join(lines)


@server.tool()
def delete_file(path: str, confirm: bool = False) -> str:
    """File delete pannu. confirm=True illa na delete pannaadhu. Ithu Rubash YES/NO approval kudutha appuram mattum use pannanum."""
    target = _resolve_safe(path, must_exist=True)
    if not target.is_file():
        raise IsADirectoryError(f"File mattum delete panna mudiyum: {target}")

    if not confirm:
        size_kb = target.stat().st_size / 1024
        return (
            "ABORTED (safety). Confirm illa.\n"
            f"Rubash, indha file delete panna porom: {target} ({size_kb:.1f} KB)\n"
            "Permission thareengala? (YES / NO)"
        )

    target.unlink()
    return f"Delete pannitten: {target}"


if __name__ == "__main__":
    server.run()
