"""
Ruby AI Skills - Starter automation skills
==========================================
Skill 1: Personal File Organizer
Skill 2: Financial CSV/Excel (expense + trading) summary

Ella output-um Tanglish-la. Dangerous action (move/delete) appadiye pannaadhu -
plan kaatti, Rubash YES sonna appuram mattum real-a move pannum.

Note: pandas thevai illa. csv + openpyxl mattum use pannrom, so edhuvum break aagadhu.
"""

from __future__ import annotations

import csv
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any

WORKSPACE = Path(__file__).resolve().parent
HOME = Path.home()

# ---------------------------------------------------------------- Skill 1 ---
BUCKETS = {
    "Images": {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".svg", ".heic"},
    "Documents": {".pdf", ".doc", ".docx", ".txt", ".md", ".rtf", ".pptx"},
    "Spreadsheets": {".xlsx", ".xls", ".xlsm", ".ods"},
    "Financial": {".csv", ".tsv", ".json"},
    "Code": {".py", ".js", ".ts", ".html", ".css", ".bat", ".ps1", ".ipynb"},
    "Archives": {".zip", ".rar", ".7z", ".tar", ".gz"},
    "Media": {".mp3", ".mp4", ".wav", ".mkv", ".mov", ".webm"},
}


def _bucket_for(suffix: str) -> str:
    suffix = suffix.lower()
    for name, exts in BUCKETS.items():
        if suffix in exts:
            return name
    return "Others"


def organize_folder(folder: str | Path | None = None, dry_run: bool = True) -> dict:
    """Skill 1: Folder-la irukkura files-ah category-wise sort pannu."""
    target = Path(folder).expanduser() if folder else HOME / "Downloads"
    if not target.exists():
        raise FileNotFoundError(f"Folder kidaikkala: {target}")
    if not target.is_dir():
        raise NotADirectoryError(f"Idhu folder illa: {target}")

    plan: dict[str, list[Path]] = {}
    for item in target.iterdir():
        if item.is_file():
            plan.setdefault(_bucket_for(item.suffix), []).append(item)

    moved = 0
    for bucket, files in plan.items():
        if dry_run:
            continue
        dest_dir = target / bucket
        dest_dir.mkdir(exist_ok=True)
        for file in files:
            dest = dest_dir / file.name
            if dest.exists():
                dest = dest_dir / f"{file.stem}_{datetime.now():%Y%m%d_%H%M%S}{file.suffix}"
            shutil.move(str(file), str(dest))
            moved += 1

    return {
        "folder": str(target),
        "dry_run": dry_run,
        "plan": {bucket: [f.name for f in files] for bucket, files in plan.items()},
        "total_files": sum(len(v) for v in plan.values()),
        "moved": moved,
    }


def format_organize_report(result: dict) -> str:
    """Organize result-ah Tanglish report-a maathu."""
    lines = [f"Folder: {result['folder']}",
             f"Mode : {'PLAN ONLY (dry run)' if result['dry_run'] else 'REAL MOVE'}",
             f"Total files: {result['total_files']}", ""]
    if not result["plan"]:
        lines.append("Sort panna files edhuvum illa bro.")
        return "\n".join(lines)

    for bucket, files in sorted(result["plan"].items()):
        lines.append(f"[{bucket}] {len(files)} file(s)")
        for name in files[:8]:
            lines.append(f"   - {name}")
        if len(files) > 8:
            lines.append(f"   ... innum {len(files) - 8} file")

    lines.append("")
    if result["dry_run"]:
        lines.append("Ithu verum plan thaan. 'YES organize pannu' sonna naan real-a move pannuven.")
    else:
        lines.append(f"{result['moved']} file(s) move pannitten. Ellame safe-a irukku.")
    return "\n".join(lines)


# ---------------------------------------------------------------- Helpers ---
MISSING = {"", "nan", "none", "null", "na", "n/a", "-"}


def _to_float(value: Any) -> float | None:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip().replace(",", "").replace("₹", "").replace("Rs.", "").strip()
    if text.lower() in MISSING:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def load_table(file_path: str | Path) -> tuple[list[str], list[dict[str, str]]]:
    """CSV/TSV/Excel file-ah (headers, rows) a maathu. Pandas thevai illa."""
    path = Path(file_path).expanduser()
    if not path.exists():
        raise FileNotFoundError(f"File kidaikkala: {path}")

    suffix = path.suffix.lower()
    if suffix in (".csv", ".txt", ".tsv"):
        sep = "\t" if suffix == ".tsv" else ","
        with open(path, newline="", encoding="utf-8-sig", errors="replace") as fh:
            reader = csv.DictReader(fh, delimiter=sep)
            headers = [h.strip() for h in (reader.fieldnames or [])]
            rows = [{(k or "").strip(): v for k, v in row.items()} for row in reader]
        return headers, rows

    if suffix in (".xlsx", ".xlsm", ".xls"):
        try:
            from openpyxl import load_workbook
        except ImportError as exc:
            raise RuntimeError("Excel padikka openpyxl venum: pip install openpyxl") from exc

        wb = load_workbook(path, read_only=True, data_only=True)
        sheet = wb.active
        iterator = sheet.iter_rows(values_only=True)
        try:
            header_row = next(iterator)
        except StopIteration:
            return [], []
        headers = [str(h).strip() if h is not None else f"col{i}" for i, h in enumerate(header_row)]
        rows = []
        for raw in iterator:
            if raw is None or all(cell is None for cell in raw):
                continue
            rows.append({headers[i]: raw[i] for i in range(min(len(headers), len(raw)))})
        wb.close()
        return headers, rows

    raise ValueError(f"Ithu supported file illa: {suffix} (csv / xlsx mattum)")


def _find_col(headers: list[str], candidates: list[str]) -> str | None:
    lowered = {h.lower(): h for h in headers}
    for name in candidates:
        if name in lowered:
            return lowered[name]
    return None


def _parse_dates(values: list[Any]) -> list[datetime]:
    parsed: list[datetime] = []
    for value in values:
        if isinstance(value, datetime):
            parsed.append(value)
            continue
        text = str(value or "").strip()
        if not text or text.lower() in MISSING:
            continue
        for fmt in ("%Y-%m-%d %H:%M:%S%z", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d",
                    "%d-%m-%Y", "%d/%m/%Y", "%m/%d/%Y", "%d-%b-%Y"):
            try:
                parsed.append(datetime.strptime(text[:len(text)], fmt))
                break
            except ValueError:
                continue
        else:
            try:
                parsed.append(datetime.fromisoformat(text))
            except ValueError:
                continue
    return parsed


# ---------------------------------------------------------------- Skill 2 ---
def finance_summary(file_path: str | Path) -> dict:
    """
    Skill 2: Expense sheet OR trading log summary.
    Columns pathu auto detect pannum.
    """
    headers, rows = load_table(file_path)
    summary: dict[str, Any] = {
        "file": str(file_path),
        "rows": len(rows),
        "columns": headers,
        "type": "unknown",
    }
    if not rows:
        summary["type"] = "empty"
        return summary

    date_col = _find_col(headers, ["date", "trade_date", "entry_time", "time", "datetime"])
    pnl_col = _find_col(headers, ["pnl", "p&l", "profit", "profit_loss", "realized_pnl"])
    amount_col = _find_col(headers, ["amount", "value", "total", "price", "entry", "debit", "credit"])
    category_col = _find_col(headers, ["category", "type", "head", "expense_type", "strategy"])
    symbol_col = _find_col(headers, ["symbol", "ticker", "stock", "instrument", "name"])

    # date range
    if date_col:
        dates = _parse_dates([row.get(date_col) for row in rows])
        if dates:
            summary["date_range"] = f"{min(dates):%d-%b-%Y} to {max(dates):%d-%b-%Y}"

    # --- trading log ---
    if pnl_col:
        pnls = [p for p in (_to_float(row.get(pnl_col)) for row in rows) if p is not None]
        summary["type"] = "trading"
        summary["total_pnl"] = round(sum(pnls), 2)
        summary["wins"] = sum(1 for p in pnls if p > 0)
        summary["losses"] = sum(1 for p in pnls if p < 0)
        summary["win_rate"] = round(100 * summary["wins"] / len(pnls), 1) if pnls else 0.0
        summary["best_trade"] = round(max(pnls), 2) if pnls else 0.0
        summary["worst_trade"] = round(min(pnls), 2) if pnls else 0.0

        if symbol_col:
            per_symbol: dict[str, float] = {}
            for row in rows:
                value = _to_float(row.get(pnl_col))
                if value is None:
                    continue
                key = str(row.get(symbol_col) or "UNKNOWN").strip()
                per_symbol[key] = per_symbol.get(key, 0.0) + value
            top = sorted(per_symbol.items(), key=lambda kv: kv[1], reverse=True)[:5]
            summary["top_symbols"] = [
                {"symbol": sym, "pnl": round(val, 2)} for sym, val in top
            ]
        return summary

    # --- expense sheet ---
    if amount_col:
        amounts = [a for a in (_to_float(row.get(amount_col)) for row in rows) if a is not None]
        summary["type"] = "expense"
        summary["total_spend"] = round(sum(amounts), 2)
        summary["average"] = round(sum(amounts) / len(amounts), 2) if amounts else 0.0
        summary["biggest"] = round(max(amounts), 2) if amounts else 0.0
        summary["entries"] = len(amounts)
        summary["total_income"] = 0.0

        if category_col:
            per_cat: dict[str, float] = {}
            for row in rows:
                value = _to_float(row.get(amount_col))
                if value is None:
                    continue
                key = str(row.get(category_col) or "UNKNOWN").strip() or "UNKNOWN"
                per_cat[key] = per_cat.get(key, 0.0) + value
            top = sorted(per_cat.items(), key=lambda kv: kv[1], reverse=True)[:6]
            summary["top_categories"] = [
                {"category": cat, "amount": round(val, 2)} for cat, val in top
            ]
        return summary

    summary["note"] = ("Amount/PnL column kandupidikka mudiyala. Columns: "
                       + ", ".join(headers))
    return summary


def format_finance_report(summary: dict) -> str:
    """Finance summary-ah Tanglish report-a maathu."""
    lines = [f"File: {Path(summary['file']).name}",
             f"Rows: {summary['rows']}",
             f"Type: {summary['type'].upper()}"]
    if summary.get("date_range"):
        lines.append(f"Range: {summary['date_range']}")
    lines.append("")

    if summary["type"] == "trading":
        pnl = summary["total_pnl"]
        mood = "profit da, super!" if pnl >= 0 else "loss aayiduchu, next trade paakalam bro."
        lines += [
            f"Total P&L      : Rs.{pnl:,.2f}  ({mood})",
            f"Winning trades : {summary['wins']}",
            f"Losing trades  : {summary['losses']}",
            f"Win rate       : {summary['win_rate']}%",
            f"Best trade     : Rs.{summary['best_trade']:,.2f}",
            f"Worst trade    : Rs.{summary['worst_trade']:,.2f}",
        ]
        if summary.get("top_symbols"):
            lines.append("")
            lines.append("Top symbols:")
            for row in summary["top_symbols"]:
                lines.append(f"  - {row['symbol']}: Rs.{row['pnl']:,.2f}")
    elif summary["type"] == "expense":
        lines += [
            f"Total spend  : Rs.{summary['total_spend']:,.2f}",
            f"Average entry: Rs.{summary['average']:,.2f}",
            f"Biggest one  : Rs.{summary['biggest']:,.2f}",
            f"Entries      : {summary['entries']}",
        ]
        if summary.get("top_categories"):
            lines.append("")
            lines.append("Top categories:")
            for row in summary["top_categories"]:
                lines.append(f"  - {row['category']}: Rs.{row['amount']:,.2f}")
    elif summary["type"] == "empty":
        lines.append("File empty-a irukku bro.")
    else:
        lines.append(summary.get("note", "Data puriyala bro, columns check pannunga."))

    lines.append("")
    lines.append("Note: Ithu verum analysis. Order place / money transfer edhuvum pannala "
                 "- adhukku unga YES thevai.")
    return "\n".join(lines)


if __name__ == "__main__":
    demo = organize_folder(None, dry_run=True)
    print(format_organize_report(demo))
