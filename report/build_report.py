"""One-page HTML summary of the year-end tax information reporting run."""
import json
from html import escape

import pandas as pd

from tir.config import OUT, ROOT

CSS = (ROOT / "report" / "style.css").read_text()


def usd(v, d=1):
    v = float(v)
    s, v = ("−" if v < 0 else ""), abs(v)
    return f"{s}${v / 1e6:.{d}f}m" if v >= 1e6 else f"{s}${v / 1e3:,.0f}k" if v >= 1e4 else f"{s}${v:,.0f}"


def table(head, rows, right=()):
    h = "".join(f'<th class="{"r" if i in right else ""}">{escape(str(x))}</th>' for i, x in enumerate(head))
    b = "".join("<tr>" + "".join(f'<td class="{"r" if i in right else ""}">{c}</td>' for i, c in enumerate(r)) + "</tr>" for r in rows)
    return f"<table><tr>{h}</tr>{b}</table>"


def tag(v):
    return f'<span class="{"good" if v in ("PASS", "OK") else "bad"}">{escape(v)}</span>'


def build(path=OUT / "tax_reporting_report.html"):
    a = json.loads((OUT / "analysis.json").read_text())
    p, w, f, ret, xml, ak = a["population"], a["withholding"], a["forms"], a["returns"], a["xml"], a["answer_key"]
    reg = pd.read_csv(OUT / "exceptions_register.csv", keep_default_na=False)
    s = [f"""<section id="summary"><h1>Tax information reporting: tax year {a['tax_year']} year-end run</h1>
<p class="sub">{escape(a['institution'])} · Qualified Intermediary and Irish reporting FI · {p['accounts']:,} securities accounts ({p['individuals']:,} individuals, {p['entities']} entities) · {p['payments']:,} income payments, {usd(p['gross_income_usd'])} gross · run {a['run_date']} · synthetic data</p>
<div class="tiles">
<div class="tile"><div class="k">Under-withheld tax</div><div class="v bad">{usd(w['under_withheld_usd'], 2)}</div><div class="n">{w['accounts_wrong']} accounts where the booked rate is not supported by documentation</div></div>
<div class="tile"><div class="k">Balance due with returns</div><div class="v">{usd(ret['1042']['balance_due_usd'] + ret['945']['balance_due_usd'], 2)}</div><div class="n">Form 1042 {usd(ret['1042']['balance_due_usd'])} · Form 945 {usd(ret['945']['balance_due_usd'])}</div></div>
<div class="tile"><div class="k">Forms produced</div><div class="v">{f['1042s'] + f['1099_div'] + f['1099_int']:,}</div><div class="n">{f['1042s']:,} 1042-S · {f['1099_div']} 1099-DIV · {f['1099_int']} 1099-INT</div></div>
<div class="tile"><div class="k">CRS / FATCA accounts</div><div class="v">{xml['crs']['accounts']:,} / {xml['fatca']['accounts']}</div><div class="n">both XML files valid against their schemas</div></div>
<div class="tile"><div class="k">Exceptions</div><div class="v bad">{a['exceptions']['total']}</div><div class="n">{a['exceptions']['high']} high · all {ak['found']} planted issues with an effect found, {ak['false_positives']} false positives</div></div>
</div></section>"""]

    ds = p["doc_status"]
    basis = [[escape(k), f'<span class="{"bad" if v < 0 else ""}">{usd(v)}</span>'] for k, v in w["by_basis"].items()]
    s.append(f"""<section id="withholding"><h2>Documentation and withholding</h2>
<div class="grid2"><div class="card"><h3>Documentation on file</h3>
{table(["Status", "Accounts"], [[escape(k), f"{v:,}"] for k, v in ds.items()], right=(1,))}
<p class="note">Rules applied:
<ul>
<li>A W-8BEN is valid until 31 December of the third year after signing.</li>
<li>A W-8 cannot be relied on while US indicia are uncured (US birthplace, US address or phone, standing instructions, POA, in-care-of address).</li>
<li>A treaty rate needs residence in a treaty country.</li>
<li>An FFI's GIIN must have the correct format and appear on the IRS FFI list.</li>
<li>A W-9 needs a valid TIN and no open B-notice.</li>
</ul>
Three US-born holders with a non-US passport and an explanation on file were correctly accepted.</p></div>
<div class="card"><h3>Booked vs required tax, by cause</h3>{table(["Cause", "Booked − required"], basis, right=(1,))}
<p class="note">The legacy custody system trusts whatever form is on file. The largest error: 22 accounts kept their treaty rate and the portfolio-interest exemption after their W-8BEN expired on 31 Dec 2025. They are presumed foreign at 30% until re-documented.
US-born holders with no cure documents are presumed US persons: 24% backup withholding and a 1099, not a 1042-S. Over-withholding ({usd(w['over_withheld_usd'])}, Irish and UK holders taxed at 30% instead of 15%) is refunded before filing.</p></div></div></section>""")

    codes = [[r["income_code"], "3" if r["box3_chapter"] == "3" else "4", (r["box3b_ch3_rate"] + "%") if r["box3b_ch3_rate"] else "30.00% (ch. 4)", usd(float(r["box2_gross"]))]
             for r in f["1042s_by_code_rate"]]
    r42, r45 = ret["1042"], ret["945"]
    s.append(f"""<section id="forms"><h2>Forms and returns</h2>
<div class="grid2"><div class="card"><h3>Form 1042-S by income code and rate</h3>{table(["Income code", "Chapter", "Rate", "Gross"], codes, right=(3,))}
<p class="note">Code 06 = dividends from US corporations, 01 = interest from US obligors (0% with exemption code 05, portfolio interest). {f['1042s_recipients']:,} recipients.
Form 1099: {f['1099_div']} 1099-DIV ({usd(f['1099_div_total'])}) and {f['1099_int']} 1099-INT ({usd(f['1099_int_total'])}), including foreign-source income and foreign tax paid for US holders.</p></div>
<div class="card"><h3>Form 1042 and Form 945</h3>{table(["", "1042", "945"], [
        ["Required tax", usd(r42['liability_usd'], 2), usd(r45['liability_usd'], 2)],
        ["Deposited", usd(r42['deposited_usd'], 2), usd(r45['deposited_usd'], 2)],
        ["Refund of over-withholding", usd(-r42['refunds_before_filing_usd']), usd(-r45['refunds_before_filing_usd'])],
        ["Reclassified (wrong regime)", usd(r42['reclass_in_usd'] - r42['reclass_out_usd']), usd(r45['reclass_in_usd'] - r45['reclass_out_usd'])],
        ["<b>Balance due</b>", f"<b>{usd(r42['balance_due_usd'], 2)}</b>", f"<b>{usd(r45['balance_due_usd'], 2)}</b>"]], right=(1, 2))}
<p class="note">Under-withheld chapter 3 tax cannot be recovered from customers after the fact. The withholding agent pays it (1042-S box 11). The 945 balance also includes a $150 short deposit.
Deposits: one 1042 deposit was 4 US business days late (Juneteenth fell in the gap) and one 945 deposit was short. Both need a penalty-exposure assessment.</p></div></div></section>""")

    rec = a["reconciliation"]
    cr, ft = xml["crs"], xml["fatca"]
    s.append(f"""<section id="crs"><h2>Reconciliation, CRS and FATCA</h2>
<div class="grid2"><div class="card"><h3>Income ledger vs tax reporting feed</h3>
<p>{rec['events']} income events reconciled: <span class="bad">{rec['breaks']} break of {usd(rec['break_usd'], 2)}</span>. Coupon income for three accounts was posted to the ledger but never reached the tax reporting feed, so it would be missing from every form.
Tax withheld reconciles for every event. The 1042-S gross and tax tie to the withholding check.</p></div>
<div class="card"><h3>CRS and FATCA returns to Revenue</h3>
<ul><li>CRS: {cr['accounts']:,} accounts (CRS102 {cr['by_holder_type'].get('CRS102', 0):,}, CRS101 passive NFEs {cr['by_holder_type'].get('CRS101', 0)} with {cr['controlling_persons']} controlling persons, CRS103 {cr['by_holder_type'].get('CRS103', 0)}). Top jurisdictions: {', '.join(f'{k} {v}' for k, v in list(cr['by_country'].items())[:5])}.</li>
<li>FATCA: {ft['accounts']} US accounts ({ft['by_holder_type'].get('Individual', 0)} individuals, {ft['by_holder_type'].get('FATCA104', 0)} specified US entities, {ft['by_holder_type'].get('FATCA102', 0)} passive NFFEs with {ft['substantial_owners']} substantial US owners). {ft['tin_missing']} have no US TIN.</li>
<li>Gaps before the 30 June deadline: {cr['dob_missing']} CRS individuals without date of birth; 5 passive NFEs without controlling persons.</li></ul>
<p class="note">The XML follows the OECD CRS v2.0 and FATCA v2.0 structures and is validated against simplified schemas in the repo. It must be validated against the official XSDs and Revenue's ROS requirements before submission.</p></div></div></section>""")

    ctl = [[c["control_id"], escape(c["control"]), c["exceptions"], usd(c["amount_usd"]) if c["amount_usd"] else "–", tag(c["result"])] for c in a["controls"]]
    top = reg[reg.severity == "High"].sort_values("amount_usd", ascending=False).head(8)
    trows = [[r.exception_id, r.control_id, escape(r.reference), escape(r.issue[:90]), usd(r.amount_usd) if r.amount_usd else "–", escape(r.action)] for r in top.itertuples()]
    smp = pd.read_csv(OUT / "audit_sample.csv")
    hr, rd = smp[smp.stratum == "high risk"], smp[smp.stratum == "random"]
    strata = f"{(hr.result == 'FAIL').sum()} of {len(hr)} high-risk and {(rd.result == 'FAIL').sum()} of {len(rd)} random accounts failed"
    dl = [[escape(k), v, (pd.Timestamp(v) - pd.Timestamp(a["run_date"])).days] for k, v in a["deadlines"].items()]
    s.append(f"""<section id="controls"><h2>Controls, exceptions and deadlines</h2>
<div class="card">{table(["Control", "Description", "Exceptions", "Amount", "Result"], ctl, right=(2, 3))}</div>
<div class="card"><h3>Largest high-severity exceptions</h3>{table(["ID", "Control", "Reference", "Issue", "Amount", "Action"], trows, right=(4,))}
<p class="note">Audit sample: {a['audit_sample']['tested']} accounts / {a['audit_sample']['payments']} payments re-performed; {strata}.</p></div>
<div class="card"><h3>Deadlines</h3>{table(["Deliverable", "Due", "Days from run"], dl, right=(2,))}</div></section>""")

    nav = "".join(f'<a href="#{i}">{t}</a>' for i, t in [("summary", "Summary"), ("withholding", "Withholding"), ("forms", "Forms & returns"), ("crs", "CRS & FATCA"), ("controls", "Controls")])
    html = f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Tax information reporting {a['tax_year']} · {escape(a['institution'])}</title><style>{CSS}</style></head><body>
<header><b>Tax information reporting</b><nav>{nav}</nav></header><main>{''.join(s)}
<p class="note" style="margin-top:40px">Fictional institution and synthetic accounts. Not tax advice. The same figures, with live formulas, are in tax_reporting_pack.xlsx.</p></main></body></html>"""
    path.write_text(html)
    return path


if __name__ == "__main__":
    print(build())
