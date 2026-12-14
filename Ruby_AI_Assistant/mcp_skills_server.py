"""
Ruby AI - Skills MCP Server
===========================
Skill 1 (File Organizer) + Skill 2 (Financial CSV/Excel summary) -ah
OpenCode tools-a expose pannum. Ippo Ruby AI yeppovum ithu use pannalam.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ruby_mcp_core import RubyMCPServer  # noqa: E402
from ruby_skills import (  # noqa: E402
    finance_summary,
    format_finance_report,
    format_organize_report,
    organize_folder,
)

server = RubyMCPServer("ruby-skills", "1.0.0")


@server.tool()
def organize_files(folder: str = "", dry_run: bool = True) -> str:
    """Skill 1: Folder-la irukkura files-ah category-wise sort pannu. dry_run=True na plan mattum. Real move-ku Rubash YES thevai."""
    result = organize_folder(folder or None, dry_run=dry_run)
    return format_organize_report(result)


@server.tool()
def financial_summary(file_path: str) -> str:
    """Skill 2: CSV/Excel expense sheet illa trading log summary (total, win rate, top category/symbol)."""
    summary = finance_summary(file_path)
    return format_finance_report(summary)


@server.tool()
def list_data_files(folder: str = "") -> str:
    """CSV / Excel files-ah list pannu (finance summary panna use aagum)."""
    target = Path(folder).expanduser() if folder else Path.home() / "Downloads"
    if not target.exists():
        return f"Folder kidaikkala: {target}"
    files = [
        p for p in sorted(target.glob("*"))
        if p.is_file() and p.suffix.lower() in (".csv", ".tsv", ".xlsx", ".xls")
    ]
    if not files:
        return f"{target} la csv/xlsx file illa."
    return "\n".join(f"{p.stat().st_size / 1024:9.1f} KB | {p}" for p in files[:100])


if __name__ == "__main__":
    server.run()
