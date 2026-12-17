"""Recalculate the pack with headless LibreOffice and report formula errors (used in CI and tests).

    python excel/recalc.py outputs/ppa_portfolio_pack.xlsx [timeout_seconds]

LibreOffice opens the workbook (which is flagged for a full recalculation on load), recalculates every formula and saves
a copy with cached values next to it (*.recalc.xlsx). The script prints JSON: status, formula count, errors by type.
"""
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import openpyxl

ERRORS = ("#REF!", "#DIV/0!", "#VALUE!", "#NAME?", "#N/A", "#NUM!", "#NULL!")


def recalc(path: Path, timeout: int = 120) -> dict:
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        return {"error": "LibreOffice not found"}
    out = path.with_suffix(".recalc.xlsx")
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run([soffice, f"-env:UserInstallation=file://{tmp}/profile", "--headless", "--calc", "--convert-to", "xlsx",
                        "--outdir", tmp, str(path)], check=True, timeout=timeout, capture_output=True)
        shutil.move(Path(tmp) / path.name, out)
    formulas = openpyxl.load_workbook(path)
    values = openpyxl.load_workbook(out, data_only=True)
    n, errs = 0, {}
    for ws in formulas:
        for row in ws.iter_rows():
            for c in row:
                if isinstance(c.value, str) and c.value.startswith("="):
                    n += 1
                    v = values[ws.title][c.coordinate].value
                    if isinstance(v, str) and v in ERRORS:
                        errs.setdefault(v, []).append(f"{ws.title}!{c.coordinate}")
    return {"status": "errors_found" if errs else "success", "total_formulas": n,
            "total_errors": sum(map(len, errs.values())), "error_summary": errs, "values_file": str(out)}


if __name__ == "__main__":
    print(json.dumps(recalc(Path(sys.argv[1]), int(sys.argv[2]) if len(sys.argv) > 2 else 120), indent=2))
