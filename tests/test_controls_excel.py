import json
import shutil
import subprocess
import sys

import openpyxl
import pandas as pd
import pytest

from tir.config import DATA, OUT, ROOT


def test_uat10_reconciliation_break_equals_missing_income(analysis):
    rec = pd.read_csv(OUT / "income_reconciliation.csv")
    brk = rec[rec.gross_break.abs() > 0.01]
    assert len(brk) == 1
    key = pd.read_csv(DATA / "_answer_key.csv")
    victims = key.loc[key.issue == "ledger_break", "account_id"]
    hold = pd.read_csv(DATA / "holdings.csv")
    ev = pd.read_csv(DATA / "income_events.csv").set_index("event_id").loc[brk.event_id.iloc[0]]
    missing = hold[hold.account_id.isin(victims) & (hold["isin"] == ev["isin"])].quantity.sum() * ev.per_unit
    assert brk.gross_break.iloc[0] == pytest.approx(missing, abs=0.05)


def test_deposit_exceptions(analysis):
    d = pd.read_csv(OUT / "deposit_check.csv")
    assert sorted(d.loc[d.status != "OK", "status"]) == ["LATE", "SHORT"]
    assert d.loc[d.status == "LATE", "days_late"].iloc[0] == 4  # Juneteenth is not a business day


def test_audit_sample(analysis):
    s = pd.read_csv(OUT / "audit_sample.csv")
    assert len(s) == 25 and (s.stratum == "high risk").sum() == 5


def test_workbook(analysis):
    from excel.build_workbook import build

    path = build(OUT / "test_pack.xlsx")
    wb = openpyxl.load_workbook(path)
    n = sum(1 for ws in wb for row in ws.iter_rows() for c in row if isinstance(c.value, str) and c.value.startswith("="))
    assert n > 20000
    for name in ["UnderWHT", "Bal1042", "Bal945", "Treaty", "Holidays", "RecBreaks"]:
        assert name in wb.defined_names


@pytest.mark.skipif(not (shutil.which("soffice") or shutil.which("libreoffice")), reason="LibreOffice not installed")
def test_workbook_recalculates_to_engine_numbers(analysis):
    from excel.build_workbook import build

    path = build(OUT / "test_pack.xlsx")
    out = json.loads(subprocess.run([sys.executable, str(ROOT / "excel" / "recalc.py"), str(path), "300"], capture_output=True, text=True, check=True).stdout)
    assert out["status"] == "success" and out["total_errors"] == 0
    vals = openpyxl.load_workbook(out["values_file"], data_only=True)
    names = openpyxl.load_workbook(path).defined_names

    def nm(n):
        sh, ref = next(iter(names[n].destinations))
        return vals[sh][ref.replace("$", "")].value

    assert nm("UnderWHT") == pytest.approx(analysis["withholding"]["under_withheld_usd"], abs=1)
    assert nm("Bal1042") == pytest.approx(analysis["returns"]["1042"]["balance_due_usd"], abs=5)
    assert nm("Bal945") == pytest.approx(analysis["returns"]["945"]["balance_due_usd"], abs=5)
    assert nm("RecBreaks") == 1 and nm("DepExceptions") == 2


def test_report(analysis):
    from report.build_report import build

    html = build(OUT / "test_report.html").read_text()
    assert "Form 1042" in html and "CRS" in html
