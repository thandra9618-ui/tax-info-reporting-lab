"""Tax information reporting controls and audit pack (Excel, live formulas).

Data from the year-end run is written as values (blue). Every withholding test, deposit due date, reconciliation,
tie-out, return balance and control result is an Excel formula, so a reviewer can change a rate or a date and see
the effect. Inputs are blue, formulas black, cross-sheet links green.
"""
import json
from datetime import date

import pandas as pd
from openpyxl import Workbook
from openpyxl.formatting.rule import FormulaRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter as col
from openpyxl.workbook.defined_name import DefinedName
from openpyxl.worksheet.datavalidation import DataValidation
from pandas.tseries.holiday import USFederalHolidayCalendar

from tir.config import CFG, DATA, OUT, YEAR

F = "Arial"
BASE, BOLD = Font(name=F, size=10), Font(name=F, size=10, bold=True)
TITLE, SUB = Font(name=F, size=14, bold=True), Font(name=F, size=10, italic=True, color="666666")
BLUE, GREEN, HEAD = Font(name=F, size=10, color="0000FF"), Font(name=F, size=10, color="008000"), Font(name=F, size=10, bold=True, color="FFFFFF")
HFILL = PatternFill("solid", fgColor="1F3B4D")
THIN = Border(bottom=Side(style="thin", color="D9D9D9"))
RED, AMBER, OKF = (PatternFill("solid", fgColor=c) for c in ("F4C7C3", "FCE8B2", "D9EAD3"))
USD, USD2, NUM, PCT, DT = '$#,##0;($#,##0);"-"', '$#,##0.00;($#,##0.00);"-"', '#,##0;(#,##0);"-"', "0.0%", "dd-mmm-yy"


def dt(v):
    if v is None or (not isinstance(v, (str, date)) and pd.isna(v)) or v == "":
        return None
    return pd.Timestamp(v).to_pydatetime()


def header(ws, row, cols, widths=None):
    for i, h in enumerate(cols, 1):
        c = ws.cell(row, i, h)
        c.font, c.fill, c.alignment = HEAD, HFILL, Alignment(wrap_text=True, vertical="center")
    ws.row_dimensions[row].height = 32
    for i, w in enumerate(widths or [], 1):
        ws.column_dimensions[col(i)].width = w


def put(ws, r, c, v, fmt=None, font=None):
    cell = ws.cell(r, c, v)
    cell.font = font or (GREEN if isinstance(v, str) and v.startswith("=") and "!" in v else BASE)
    if fmt:
        cell.number_format = fmt
    cell.border = THIN
    return cell


def flag(ws, rng, first):
    for words, fill in [(("UNDER-WITHHELD", "FAIL", "LATE", "SHORT", "BREAK", "MISSING", "Open", "EXCEPTIONS", "CHECK"), RED),
                        (("OVER-WITHHELD", "In progress"), AMBER), (("OK", "PASS", "Closed", "TIES"), OKF)]:
        ws.conditional_formatting.add(rng, FormulaRule(formula=["OR(" + ",".join(f'{first}="{w}"' for w in words) + ")"], fill=fill))


def sheet(wb, name, title, sub):
    ws = wb.create_sheet(name)
    ws["A1"], ws["A1"].font = title, TITLE
    ws["A2"], ws["A2"].font = sub, SUB
    ws.sheet_view.showGridLines = False
    return ws


def build(path=OUT / "tax_reporting_pack.xlsx"):
    a = json.loads((OUT / "analysis.json").read_text())
    wb = Workbook()
    wb.remove(wb.active)
    names = {}

    def name(n, ref):
        wb.defined_names[n] = DefinedName(n, attr_text=ref)
        names[n] = ref

    # Cover
    ws = sheet(wb, "Cover", f"Tax information reporting: year-end controls pack, tax year {YEAR}",
               f"{CFG['institution']['name']} · run date {CFG['run_date']} · synthetic data")
    tabs = [("Inputs", "Rates, treaty table, deposit thresholds, US federal holidays"),
            ("Withholding_Check", "Rate supported by documentation vs rate booked, by account and income type"),
            ("Deposits", "Form 1042 quarter-monthly and Form 945 monthly deposit schedule, due dates and lateness"),
            ("Reconciliation", "Income ledger vs tax reporting feed, by income event"),
            ("Forms_1042S", "Form 1042-S records (box level) with tie-out to the withholding check"),
            ("Returns", "Form 1042 and Form 945: liability, deposits, refunds, reclassification, balance due"),
            ("Exceptions", "Exceptions register with owner, action and status"),
            ("Controls", "Control results, driven by the register"),
            ("Audit_Sample", "25-account sample test with reviewer sign-off"),
            ("Deadlines", "Filing and payment deadlines with days remaining")]
    header(ws, 4, ["Sheet", "Contents"], [20, 100])
    for i, (s, t) in enumerate(tabs, 5):
        c = put(ws, i, 1, s)
        c.hyperlink, c.font = f"#'{s}'!A1", Font(name=F, size=10, color="0563C1", underline="single")
        put(ws, i, 2, t)
    r = 6 + len(tabs)
    for txt, fnt in [("Blue: input / data", BLUE), ("Black: formula", BASE), ("Green: formula linking another sheet", GREEN),
                     ("Synthetic data and a fictional institution. 1042-S chapter 4 status codes and any 2026 reduced-rate codes must be mapped from the final IRS instructions.", SUB)]:
        ws.cell(r, 1, txt).font = fnt
        r += 1

    # Inputs
    ws = sheet(wb, "Inputs", "Inputs", "Change a blue cell and the pack recalculates")
    header(ws, 4, ["Input", "Value", "Note"], [46, 14, 70])
    rates = CFG["rates"]
    ins = [("BackupRate", "Backup withholding rate", rates["backup_withholding"], PCT, "IRC 3406"),
           ("NRARate", "Chapter 3 statutory rate", rates["nra_statutory"], PCT, "US-source FDAP income to foreign persons"),
           ("Ch4Rate", "Chapter 4 (FATCA) rate", rates["chapter4"], PCT, "Withholdable payments to undocumented entities / NPFFIs"),
           ("YearStart", "Tax year start", dt(f"{YEAR}-01-01"), DT, ""),
           ("RunDate", "Run date", dt(CFG["run_date"]), DT, ""),
           ("QMThreshold", "Quarter-monthly deposit threshold", 2000, USD, "Deposit within 3 business days if undeposited tax >= this"),
           ("MonthThreshold", "Monthly deposit threshold", 200, USD, "Deposit by the 15th of next month if >= this at month end"),
           ("Tol", "Tolerance per account-line", 1.00, USD2, "Rounding: payments are rounded to the cent individually"),
           ("Min1099", "Form 1099 reporting threshold", 10, USD, "Dividends / interest")]
    for i, (n, label, v, fmt, note) in enumerate(ins, 5):
        put(ws, i, 1, label)
        put(ws, i, 2, v, fmt, BLUE)
        put(ws, i, 3, note)
        name(n, f"Inputs!$B${i}")
    r = 5 + len(ins) + 1
    ws.cell(r, 1, "Treaty dividend rates (portfolio)").font = BOLD
    header(ws, r + 1, ["Country", "Rate"])
    t0 = r + 2
    for i, (c, v) in enumerate(sorted(CFG["treaty_dividend_rates"].items()), t0):
        put(ws, i, 1, c, None, BLUE)
        put(ws, i, 2, v, PCT, BLUE)
    t1 = t0 + len(CFG["treaty_dividend_rates"]) - 1
    name("Treaty", f"Inputs!$A${t0}:$B${t1}")
    r = t1 + 2
    ws.cell(r, 1, f"US federal holidays {YEAR}-{YEAR + 1}").font = BOLD
    hol = USFederalHolidayCalendar().holidays(f"{YEAR}-01-01", f"{YEAR + 1}-03-31")
    for i, h in enumerate(hol, r + 1):
        put(ws, i, 1, h.to_pydatetime(), DT, BLUE)
    name("Holidays", f"Inputs!$A${r + 1}:$A${r + len(hol)}")

    # Withholding check (account x income type x source)
    rv = pd.read_csv(OUT / "documentation_review.csv", keep_default_na=False)
    x = pd.read_csv(OUT / "withholding_by_payment.csv", keep_default_na=False)
    x["us_src"] = (x.issuer_country == "US").map({True: "Y", False: "N"})
    g = x.groupby(["account_id", "income_type", "us_src"]).agg(gross=("gross_usd", "sum"), booked=("booked_wht_usd", "sum")).reset_index()
    g = g.merge(rv[["account_id", "holder_type", "form", "res_country", "doc_status", "valid_until", "us_person", "exempt_recipient",
                    "backup_required", "uncured", "treaty_rate", "ch4_ok"]], on="account_id")
    ws = sheet(wb, "Withholding_Check", "Withholding check: documentation vs booked",
               "Documentation attributes from the review (blue). Status on the payment dates, required rate, required tax, difference and finding are formulas")
    cols = ["Account", "Type", "Form", "Residence", "Review status", "W-8 valid until", "US person", "Exempt", "Backup flag", "Uncured indicia",
            "Valid treaty claim", "GIIN ok", "Income", "US source", "Gross $", "Booked tax $", "Status in year", "Required rate", "Reporting",
            "Required tax $", "Difference $", "Finding"]
    header(ws, 4, cols, [11, 5, 9, 8, 22, 11, 6, 6, 6, 7, 7, 6, 6, 6, 12, 11, 22, 8, 8, 11, 11, 15])
    yn = lambda v: "Y" if str(v).lower() == "true" or v is True else "N"
    for i, r_ in enumerate(g.itertuples(), 5):
        vals = [r_.account_id, r_.holder_type, r_.form, r_.res_country, r_.doc_status, dt(r_.valid_until), yn(r_.us_person), yn(r_.exempt_recipient),
                yn(r_.backup_required), "Y" if r_.uncured else "N", "Y" if r_.treaty_rate not in ("", None) else "N", yn(r_.ch4_ok),
                r_.income_type, r_.us_src, round(r_.gross, 2), round(r_.booked, 2)]
        fm = [None] * 5 + [DT] + [None] * 8 + [USD2, USD2]
        for j, (v, f) in enumerate(zip(vals, fm, strict=True), 1):
            put(ws, i, j, v, f, BLUE)
        put(ws, i, 17, f'=IF(AND(LEFT(C{i},3)="W-8",F{i}<>"",F{i}<YearStart),"W-8 expired",E{i})')
        put(ws, i, 18, f'=IF(G{i}="Y",IF(H{i}="Y",0,IF(I{i}="Y",BackupRate,0)),IF(AND(B{i}="I",J{i}="Y",Q{i}<>"W-8 valid"),BackupRate,'
                       f'IF(N{i}="N",0,IF(Q{i}<>"W-8 valid",NRARate,IF(L{i}="N",Ch4Rate,IF(M{i}="DIV",IF(K{i}="Y",VLOOKUP(D{i},Treaty,2,FALSE),NRARate),0))))))', PCT)
        put(ws, i, 19, f'=IF(G{i}="Y",IF(H{i}="Y","none","1099"),IF(AND(B{i}="I",J{i}="Y",Q{i}<>"W-8 valid"),"1099",IF(N{i}="N","none","1042-S")))')
        put(ws, i, 20, f"=O{i}*R{i}", USD2)
        put(ws, i, 21, f"=P{i}-T{i}", USD2)
        put(ws, i, 22, f'=IF(U{i}<-Tol,"UNDER-WITHHELD",IF(U{i}>Tol,"OVER-WITHHELD","OK"))')
    wl = 4 + len(g)
    flag(ws, f"V5:V{wl}", "V5")
    ws.auto_filter.ref = f"A4:V{wl}"
    ws.freeze_panes = "B5"
    W = lambda c_: f"Withholding_Check!${c_}$5:${c_}${wl}"

    # Deposits
    led = x[x.booked_regime.isin(["ch3", "backup"])].copy()
    led["pay_date"] = pd.to_datetime(led.pay_date)
    dep = pd.read_csv(DATA / "tax_deposits.csv", dtype={"form": str})
    from tir.payments import qm_period_end
    ws = sheet(wb, "Deposits", "Deposits to the IRS", "Form 1042: quarter-monthly / monthly rule (Treas. Reg. 1.6302-2). Form 945: monthly depositor. Due dates and lateness are formulas")
    header(ws, 4, ["Form", "Period end", "Tax withheld in period $", "Undeposited $", "Deposit due $", "Due date", "Paid date", "Paid $", "Business days late",
                   "Short $", "Status"], [7, 11, 14, 13, 13, 11, 11, 13, 10, 10, 10])
    periods = sorted({qm_period_end(d) for d in pd.date_range(f"{YEAR}-01-01", f"{YEAR}-12-31")})
    liab = led[led.booked_regime == "ch3"].groupby(led.pay_date.map(qm_period_end)).booked_wht_usd.sum()
    dmap = {(d.form, str(d.period_end)): d for d in dep.itertuples()}
    row = 5
    for pe in periods:
        i = row
        put(ws, i, 1, "1042")
        put(ws, i, 2, pe.to_pydatetime(), DT, BLUE)
        put(ws, i, 3, round(float(liab.get(pe, 0.0)), 2), USD2, BLUE)
        put(ws, i, 4, f"=C{i}" if i == 5 else f"=IF(E{i - 1}>0,0,D{i - 1})+C{i}", USD2)
        put(ws, i, 5, f'=IF(D{i}>=QMThreshold,D{i},IF(AND(B{i}=EOMONTH(B{i},0),D{i}>=MonthThreshold),D{i},IF(AND(B{i}=DATE({YEAR},12,31),D{i}>0),D{i},0)))', USD2)
        put(ws, i, 6, f'=IF(E{i}=0,"",IF(D{i}>=QMThreshold,WORKDAY(B{i},3,Holidays),IF(MONTH(B{i})=12,DATE({YEAR + 1},3,15),DATE(YEAR(B{i}),MONTH(B{i})+1,15))))', DT)
        d = dmap.get(("1042", str(pe.date())))
        put(ws, i, 7, dt(d.paid_date) if d else None, DT, BLUE)
        put(ws, i, 8, d.amount_usd if d else None, USD2, BLUE)
        put(ws, i, 9, f'=IF(OR(E{i}=0,G{i}=""),0,MAX(0,NETWORKDAYS(F{i},G{i},Holidays)-1))', NUM)
        put(ws, i, 10, f"=IF(E{i}=0,0,MAX(0,E{i}-H{i}))", USD2)
        put(ws, i, 11, f'=IF(E{i}=0,"",IF(G{i}="","MISSING",IF(J{i}>0.01,"SHORT",IF(I{i}>0,"LATE","OK"))))')
        row += 1
        n1042 = row - 1
    bliab = led[led.booked_regime == "backup"].groupby(led.pay_date.dt.to_period("M")).booked_wht_usd.sum()
    for m, v in bliab.items():
        i = row
        pe = m.to_timestamp(how="end").normalize()
        put(ws, i, 1, "945")
        put(ws, i, 2, pe.to_pydatetime(), DT, BLUE)
        put(ws, i, 3, round(float(v), 2), USD2, BLUE)
        put(ws, i, 4, f"=C{i}", USD2)
        put(ws, i, 5, f"=D{i}", USD2)
        put(ws, i, 6, f"=DATE(YEAR(B{i}),MONTH(B{i})+1,15)", DT)
        d = dmap.get(("945", str(pe.date())))
        put(ws, i, 7, dt(d.paid_date) if d else None, DT, BLUE)
        put(ws, i, 8, d.amount_usd if d else None, USD2, BLUE)
        put(ws, i, 9, f'=IF(OR(E{i}=0,G{i}=""),0,MAX(0,NETWORKDAYS(F{i},G{i},Holidays)-1))', NUM)
        put(ws, i, 10, f"=IF(E{i}=0,0,MAX(0,E{i}-H{i}))", USD2)
        put(ws, i, 11, f'=IF(E{i}=0,"",IF(G{i}="","MISSING",IF(J{i}>0.01,"SHORT",IF(I{i}>0,"LATE","OK"))))')
        row += 1
    dl = row - 1
    flag(ws, f"K5:K{dl}", "K5")
    put(ws, dl + 2, 1, "Deposits late / short / missing", font=BOLD)
    put(ws, dl + 2, 5, f'=COUNTIF(K5:K{dl},"LATE")+COUNTIF(K5:K{dl},"SHORT")+COUNTIF(K5:K{dl},"MISSING")', NUM, BOLD)
    name("DepExceptions", f"Deposits!$E${dl + 2}")
    name("Dep1042", f"Deposits!$H$5:$H${n1042}")
    name("Dep945", f"Deposits!$H${n1042 + 1}:$H${dl}")
    ws.freeze_panes = "C5"

    # Reconciliation
    rec = pd.read_csv(OUT / "income_reconciliation.csv")
    ws = sheet(wb, "Reconciliation", "Income reconciliation: ledger vs tax reporting feed", "A break means income was paid but will not appear on any tax form")
    header(ws, 4, ["Event", "Pay date", "Ledger income $", "Feed income $", "Income break $", "Ledger tax $", "Feed tax $", "Tax break $", "Status"],
           [9, 11, 15, 15, 13, 13, 13, 12, 9])
    for i, r_ in enumerate(rec.itertuples(), 5):
        put(ws, i, 1, r_.event_id)
        put(ws, i, 2, dt(r_.pay_date), DT, BLUE)
        for j, v in zip((3, 4, 6, 7), (r_.gross_usd, r_.feed_gross, r_.us_wht_usd, r_.feed_wht), strict=True):
            put(ws, i, j, round(v, 2), USD2, BLUE)
        put(ws, i, 5, f"=C{i}-D{i}", USD2)
        put(ws, i, 8, f"=F{i}-G{i}", USD2)
        put(ws, i, 9, f'=IF(OR(ABS(E{i})>0.01,ABS(H{i})>0.01),"BREAK","OK")')
    rl = 4 + len(rec)
    flag(ws, f"I5:I{rl}", "I5")
    put(ws, rl + 2, 1, "Breaks", font=BOLD)
    put(ws, rl + 2, 3, f'=COUNTIF(I5:I{rl},"BREAK")', NUM, BOLD)
    put(ws, rl + 2, 5, f"=SUM(E5:E{rl})", USD2, BOLD)
    put(ws, rl + 3, 1, "Feed income ties to the withholding check")
    put(ws, rl + 3, 4, f"=SUM(D5:D{rl})", USD2)
    put(ws, rl + 3, 5, f'=IF(ABS(D{rl + 3}-SUM({W("O")}))<1,"TIES","CHECK")')
    name("RecBreaks", f"Reconciliation!$C${rl + 2}")
    name("RecBreakUSD", f"Reconciliation!$E${rl + 2}")
    flag(ws, f"E{rl + 3}", f"E{rl + 3}")

    # Forms 1042-S
    s = pd.read_csv(OUT / "form_1042s.csv", keep_default_na=False, dtype=str)
    ws = sheet(wb, "Forms_1042S", "Form 1042-S records", "One record per recipient, income code, chapter and rate. Tie-outs at the top are formulas")
    first = 9
    header(ws, first - 1, ["Form ID", "Account", "1 Income code", "2 Gross $", "3 Chapter", "3a Ch3 exemption", "3b Ch3 rate", "4a Ch4 exemption", "4b Ch4 rate",
                           "7a Withheld $", "11 Paid by agent $", "13a Name", "13b Country", "13j Ch3 status"], [14, 11, 8, 13, 7, 8, 7, 8, 7, 12, 12, 30, 7, 7])
    for i, r_ in enumerate(s.itertuples(), first):
        for j, (v, f) in enumerate([(r_.unique_form_id, None), (r_.account_id, None), (r_.income_code, None), (float(r_.box2_gross), USD2),
                                    (r_.box3_chapter, None), (r_.box3a_ch3_exemption, None), (r_.box3b_ch3_rate, None), (r_.box4a_ch4_exemption, None),
                                    (r_.box4b_ch4_rate, None), (float(r_.box7a_withheld), USD2), (float(r_.box11_paid_by_agent), USD2),
                                    (r_.box13a_name, None), (r_.box13b_country, None), (r_.box13j_ch3_status, None)], 1):
            put(ws, i, j, v, f, BLUE)
    sl = first - 1 + len(s)
    S = lambda c_: f"${c_}${first}:${c_}${sl}"
    ties = [("Gross on 1042-S", f"=SUM({S('D')})", f'=SUMIFS({W("O")},{W("S")},"1042-S")'),
            ("Tax (7a + 11) vs required tax", f"=SUM({S('J')})+SUM({S('K')})", f'=SUMIFS({W("T")},{W("S")},"1042-S")'),
            ("0% chapter 3 rate without exemption code", f'=COUNTIFS({S("E")},"3",{S("G")},"0.00",{S("F")},"")', "0")]
    header(ws, 3, ["Tie-out", "Forms", "Withholding check / expected", "Result"])
    for k, (label, f1, f2) in enumerate(ties, 4):
        put(ws, k, 1, label)
        put(ws, k, 2, f1, USD2 if k < 6 else NUM)
        put(ws, k, 3, f2 if f2 != "0" else 0, USD2 if k < 6 else NUM)
        put(ws, k, 4, f'=IF(ABS(B{k}-C{k})<=MAX(5,0.00001*ABS(C{k})),"TIES","CHECK")')
    flag(ws, "D4:D6", "D4")
    name("Gross1042S", "Forms_1042S!$B$4")
    ws.freeze_panes = f"C{first}"

    # Returns
    ret = a["returns"]
    ws = sheet(wb, "Returns", "Form 1042 and Form 945: liability and balance due",
               "Liability = tax correctly withheld + under-withholding the agent must pay. Over-withholding is refunded before filing")
    ws.column_dimensions["A"].width = 58
    ws.column_dimensions["B"].width = 16
    ws.column_dimensions["C"].width = 16
    header(ws, 4, ["", "Form 1042", "Form 945"])
    lines = [("Required tax (withholding check)", f'=SUMIFS({W("T")},{W("S")},"1042-S")', f'=SUMIFS({W("T")},{W("S")},"1099")', None),
             ("Deposits made", "=SUM(Dep1042)", "=SUM(Dep945)", None),
             ("Less: over-withholding refunded before filing", -ret["1042"]["refunds_before_filing_usd"], -ret["945"]["refunds_before_filing_usd"], "v"),
             ("Reclassified between returns (wrong regime)", -ret["1042"]["reclass_out_usd"] + ret["1042"]["reclass_in_usd"],
              -ret["945"]["reclass_out_usd"] + ret["945"]["reclass_in_usd"], "v"),
             ("Credit available", "=SUM(B6:B8)", "=SUM(C6:C8)", None),
             ("Balance due with the return", "=B5-B9", "=C5-C9", None)]
    for k, (label, b, c, kind) in enumerate(lines, 5):
        put(ws, k, 1, label, font=BOLD if k == 10 else None)
        put(ws, k, 2, b, USD2, BLUE if kind else (BOLD if k == 10 else None))
        put(ws, k, 3, c, USD2, BLUE if kind else (BOLD if k == 10 else None))
    name("Bal1042", "Returns!$B$10")
    name("Bal945", "Returns!$C$10")
    put(ws, 12, 1, "Python engine balance (cross-check)")
    put(ws, 12, 2, ret["1042"]["balance_due_usd"], USD2, BLUE)
    put(ws, 12, 3, ret["945"]["balance_due_usd"], USD2, BLUE)
    put(ws, 13, 1, "Difference (rounding across 24,529 payments)")
    put(ws, 13, 2, "=B10-B12", USD2)
    put(ws, 13, 3, "=C10-C12", USD2)

    # Exceptions
    reg = pd.read_csv(OUT / "exceptions_register.csv", keep_default_na=False)
    ws = sheet(wb, "Exceptions", "Exceptions register", "Status and comments are for the operations team (dropdown). Counts on the Controls sheet update")
    header(ws, 4, ["ID", "Control", "Control name", "Reference", "Issue", "Amount $", "Severity", "Owner", "Action", "Status", "Comment"],
           [8, 6, 34, 13, 60, 12, 8, 15, 48, 11, 24])
    for i, r_ in enumerate(reg.itertuples(), 5):
        for j, (v, f) in enumerate([(r_.exception_id, None), (r_.control_id, None), (r_.control, None), (r_.reference, None), (r_.issue, None),
                                    (r_.amount_usd, USD2), (r_.severity, None), (r_.owner, None), (r_.action, None), ("Open", None), ("", None)], 1):
            put(ws, i, j, v, f, BLUE if j >= 10 else BASE)
    el = 4 + len(reg)
    dv = DataValidation(type="list", formula1='"Open,In progress,Closed"')
    ws.add_data_validation(dv)
    dv.add(f"J5:J{el}")
    flag(ws, f"J5:J{el}", "J5")
    ws.auto_filter.ref = f"A4:K{el}"
    ws.freeze_panes = "E5"
    E = lambda c_: f"Exceptions!${c_}$5:${c_}${el}"

    # Controls
    ws = sheet(wb, "Controls", "Control results", "Counts and amounts from the exceptions register; result turns PASS when every exception is closed")
    header(ws, 4, ["Control", "Description", "Owner", "Exceptions", "Open", "Amount $", "Result"], [8, 56, 16, 11, 8, 14, 12])
    for i, c in enumerate(a["controls"], 5):
        put(ws, i, 1, c["control_id"])
        put(ws, i, 2, c["control"])
        put(ws, i, 3, c["owner"])
        put(ws, i, 4, f'=COUNTIF({E("B")},A{i})', NUM)
        put(ws, i, 5, f'=COUNTIFS({E("B")},A{i},{E("J")},"<>Closed")', NUM)
        put(ws, i, 6, f'=SUMIF({E("B")},A{i},{E("F")})', USD2)
        put(ws, i, 7, f'=IF(E{i}=0,"PASS","EXCEPTIONS")')
    cl = 4 + len(a["controls"])
    flag(ws, f"G5:G{cl}", "G5")
    put(ws, cl + 2, 1, "Key figures", font=BOLD)
    kf = [("Under-withheld tax $", f'=-SUMIFS({W("U")},{W("V")},"UNDER-WITHHELD")', USD2),
          ("Over-withheld tax $", f'=SUMIFS({W("U")},{W("V")},"OVER-WITHHELD")', USD2),
          ("Accounts with a withholding error", f'=SUMPRODUCT(({W("V")}<>"OK")/COUNTIFS({W("A")},{W("A")},{W("V")},{W("V")}))', NUM),
          ("Form 1042 balance due $", "=Bal1042", USD2), ("Form 945 balance due $", "=Bal945", USD2),
          ("Income reconciliation breaks", "=RecBreaks", NUM), ("Deposit exceptions", "=DepExceptions", NUM)]
    for k, (label, f, fmt) in enumerate(kf, cl + 3):
        put(ws, k, 2, label)
        put(ws, k, 4, f, fmt)
        if label.startswith("Under"):
            name("UnderWHT", f"Controls!$D${k}")
        if label.startswith("Over"):
            name("OverWHT", f"Controls!$D${k}")

    # Audit sample
    smp = pd.read_csv(OUT / "audit_sample.csv", keep_default_na=False)
    ws = sheet(wb, "Audit_Sample", "Audit sample: re-performance of withholding", "20 random accounts + 5 high-risk. Result is a formula; reviewer fields are inputs")
    header(ws, 4, ["Account", "Stratum", "Form", "Documentation status", "Issues", "Payments", "Gross $", "Booked tax $", "Supported tax $",
                   "Payments failed", "Difference $", "Result", "Tested by", "Reviewed by", "Date"], [11, 9, 9, 22, 36, 8, 12, 11, 11, 8, 11, 8, 10, 10, 10])
    for i, r_ in enumerate(smp.itertuples(), 5):
        for j, (v, f) in enumerate([(r_.account_id, None), (r_.stratum, None), (r_.form, None), (r_.doc_status, None), (r_.issues, None),
                                    (r_.payments_tested, NUM), (r_.gross_usd, USD2), (r_.booked_wht_usd, USD2), (r_.supported_wht_usd, USD2),
                                    (r_.payments_failed, NUM)], 1):
            put(ws, i, j, v, f, BLUE)
        put(ws, i, 11, f"=H{i}-I{i}", USD2)
        put(ws, i, 12, f'=IF(J{i}>0,"FAIL","PASS")')
        for j in (13, 14, 15):
            put(ws, i, j, None, DT if j == 15 else None, BLUE)
    al = 4 + len(smp)
    flag(ws, f"L5:L{al}", "L5")
    put(ws, al + 2, 1, "Failures", font=BOLD)
    put(ws, al + 2, 12, f'=COUNTIF(L5:L{al},"FAIL")', NUM, BOLD)

    # Deadlines
    ws = sheet(wb, "Deadlines", f"Filing and payment deadlines: tax year {YEAR}", "Days remaining from the run date")
    header(ws, 4, ["Deliverable", "Due", "Days remaining", "Business days"], [40, 12, 14, 14])
    for i, (k, v) in enumerate(CFG["deadlines"].items(), 5):
        put(ws, i, 1, k)
        put(ws, i, 2, dt(v), DT, BLUE)
        put(ws, i, 3, f"=B{i}-RunDate", NUM)
        put(ws, i, 4, f"=NETWORKDAYS(RunDate,B{i},Holidays)-1", NUM)

    for s_ in wb.worksheets:
        s_.sheet_properties.tabColor = {"Controls": "C62828", "Inputs": "0000FF", "Cover": "1F3B4D"}.get(s_.title)
    wb.active = wb.sheetnames.index("Controls")
    wb.calculation.fullCalcOnLoad = True
    wb.save(path)
    return path


if __name__ == "__main__":
    print(build())
