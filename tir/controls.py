"""Controls, reconciliations and the exceptions register; audit sample testing."""

import numpy as np
import pandas as pd

from tir.config import CFG, DATA
from tir.payments import check_deposits, schedule

CONTROLS = {
    "C01": ("Documentation validity and expiry", "Tax Operations"),
    "C02": ("US indicia and cures", "Tax Operations"),
    "C03": ("TIN validation (missing, format, duplicate, B-notice)", "Tax Operations"),
    "C04": ("Treaty eligibility", "Tax Technical"),
    "C05": ("GIIN verification against the IRS FFI list", "Tax Operations"),
    "C06": ("Withholding rate applied vs documentation", "Tax Operations"),
    "C07": ("Income reconciliation: ledger vs tax reporting feed", "Tax Reporting"),
    "C08": ("Tax withheld reconciliation: ledger vs feed vs forms", "Tax Reporting"),
    "C09": ("Deposits to the IRS: on time and in full", "Tax Payments"),
    "C10": ("CRS data completeness", "Tax Reporting"),
    "C11": ("Form 1042-S integrity", "Tax Reporting"),
    "C12": ("FATCA reportable accounts without a US TIN", "Tax Operations"),
}


def _row(cid, ref, issue, amount=0.0, severity="Medium", action=""):
    return {
        "control_id": cid,
        "control": CONTROLS[cid][0],
        "reference": ref,
        "issue": issue,
        "amount_usd": round(float(amount), 2),
        "severity": severity,
        "owner": CONTROLS[cid][1],
        "action": action,
    }


def run(rv, x, s1042, deposits, crs_pop, fatca_pop) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    ex = []
    paid_after = x.groupby("account_id").pay_date.max()
    # C01 expiry / validity
    exp = rv[rv.valid_until.notna()]
    for r in exp.itertuples():
        if pd.Timestamp(r.valid_until) < paid_after.get(r.account_id, pd.Timestamp("1900-01-01")):
            amt = x[(x.account_id == r.account_id)].query("finding == 'UNDER-WITHHELD'").diff_usd.sum()
            ex.append(
                _row(
                    "C01",
                    r.account_id,
                    f"W-8 expired {r.valid_until}; payments made after expiry",
                    -amt,
                    "High",
                    "Request new W-8BEN; treat as undocumented until received",
                )
            )
    for r in rv[rv.doc_status == "W-8 invalid"].itertuples():
        ex.append(_row("C01", r.account_id, f"W-8 invalid: {r.issues}", 0, "High", "Request corrected form"))
    # C02 indicia
    for r in rv[rv.uncured.fillna("") != ""].itertuples():
        ex.append(
            _row(
                "C02",
                r.account_id,
                f"Uncured US indicia: {r.uncured}; needs {r.cures_needed}",
                0,
                "High",
                "Obtain cure documents or a W-9; treat as US person meanwhile",
            )
        )
    # C03 TINs (an open B-notice where backup withholding is already applied is monitored, not an exception)
    under_accts = set(x.loc[x.finding == "UNDER-WITHHELD", "account_id"])
    for r in rv[rv.form == "W-9"].itertuples():
        for issue in ("missing TIN", "TIN format", "duplicate TIN", "B-notice"):
            if issue == "B-notice" and r.account_id not in under_accts:
                continue
            if issue in str(r.issues):
                ex.append(
                    _row(
                        "C03",
                        r.account_id,
                        issue,
                        0,
                        "High" if issue != "duplicate TIN" else "Medium",
                        {
                            "missing TIN": "Solicit TIN; apply backup withholding",
                            "TIN format": "Solicit corrected W-9; apply backup withholding",
                            "duplicate TIN": "Confirm identity of both holders",
                            "B-notice": "Send B-notice to payee; backup withhold until corrected",
                        }[issue],
                    )
                )
    # C04 treaty / C05 GIIN
    for r in rv.itertuples():
        if "no US treaty" in str(r.issues):
            ex.append(_row("C04", r.account_id, f"Treaty rate claimed for {r.res_country}, which has no US income tax treaty", 0, "High", "Withhold at 30%"))
        if "GIIN" in str(r.issues):
            ex.append(_row("C05", r.account_id, r.issues, 0, "High", "Verify GIIN; chapter 4 withholding until verified"))
    # C06 rates
    g = x[x.finding != "OK"].groupby(["account_id", "finding"]).agg(diff=("diff_usd", "sum"), basis=("basis", "first"), n=("event_id", "size")).reset_index()
    for r in g.itertuples():
        under = r.finding == "UNDER-WITHHELD"
        ex.append(
            _row(
                "C06",
                r.account_id,
                f"{r.finding.lower()} on {r.n} payments: {r.basis}",
                abs(r.diff),
                "High" if under else "Medium",
                "Withholding agent pays the under-withheld tax; fix static data" if under else "Refund via reimbursement / set-off before filing",
            )
        )
    for a in x[x.regime_mismatch].account_id.unique():
        ex.append(
            _row(
                "C06",
                a,
                "Tax booked under the wrong regime (NRA vs backup)",
                x[(x.account_id == a) & x.regime_mismatch].booked_wht_usd.sum(),
                "Medium",
                "Reclassify between Form 1042 and Form 945",
            )
        )
    # C07 / C08 reconciliations by event
    led = pd.read_csv(DATA / "income_ledger.csv")
    feed = x.groupby("event_id").agg(feed_gross=("gross_usd", "sum"), feed_wht=("booked_wht_usd", "sum")).reset_index()
    rec = led.merge(feed, on="event_id", how="outer").fillna(0)
    rec["gross_break"] = (rec.gross_usd - rec.feed_gross).round(2)
    rec["wht_break"] = (rec.us_wht_usd - rec.feed_wht).round(2)
    for r in rec[rec.gross_break.abs() > 0.01].itertuples():
        ex.append(
            _row(
                "C07",
                r.event_id,
                f"Ledger income {r.gross_usd:,.2f} vs reporting feed {r.feed_gross:,.2f}",
                r.gross_break,
                "High",
                "Find the missing entitlements and add them to the reporting feed",
            )
        )
    for r in rec[rec.wht_break.abs() > 0.01].itertuples():
        ex.append(
            _row("C08", r.event_id, f"Ledger tax {r.us_wht_usd:,.2f} vs feed {r.feed_wht:,.2f}", r.wht_break, "High", "Investigate with the income ledger")
        )
    # C09 deposits
    dep_checks = []
    for form, regime in [("1042", "ch3"), ("945", "backup")]:
        sched = schedule(x[x.booked_regime == regime].groupby("pay_date").booked_wht_usd.sum(), form)
        chk = check_deposits(sched, deposits, form)
        dep_checks.append(chk)
        for r in chk[chk.status != "OK"].itertuples():
            ex.append(
                _row(
                    "C09",
                    f"{form} {r.period_end}",
                    f"Deposit {r.status.lower()}: due {r.due_date}, paid {r.paid_date}"
                    + (f", {r.days_late} business days late" if r.days_late else "")
                    + (f", short ${r.shortfall_usd:,.2f}" if r.shortfall_usd > 0.01 else ""),
                    r.shortfall_usd if r.shortfall_usd > 0.01 else r.amount_due,
                    "High",
                    "Pay the balance; assess failure-to-deposit penalty exposure",
                )
            )
    dep_checks = pd.concat(dep_checks, ignore_index=True)
    # C10 CRS
    for r in crs_pop.itertuples():
        if r.holder_type == "I" and not r.dob:
            ex.append(
                _row("C10", r.account_id, f"CRS-reportable individual ({r.res_country}) without date of birth", 0, "Medium", "Obtain DOB (self-certification)")
            )
    for r in rv[rv.issues.str.contains("passive NFE without controlling persons", na=False)].itertuples():
        ex.append(_row("C10", r.account_id, "Passive NFE with no controlling persons on file", 0, "High", "Obtain controlling person self-certifications"))
    # C11 1042-S integrity
    bad = s1042[(s1042.box3_chapter == "3") & (s1042.box3b_ch3_rate == "0.00") & (s1042.box3a_ch3_exemption == "")]
    for r in bad.itertuples():
        ex.append(_row("C11", r.unique_form_id, "0% rate without an exemption code", 0, "High", "Add exemption code"))
    # C12 FATCA TINs
    for r in fatca_pop[fatca_pop.us_tin == ""].itertuples():
        ex.append(_row("C12", r.account_id, "FATCA-reportable account without US TIN", 0, "Medium", "Solicit TIN annually; report DOB meanwhile"))
    reg = pd.DataFrame(ex)
    reg.insert(0, "exception_id", [f"EX{i:04d}" for i in range(1, len(reg) + 1)])
    summary = pd.DataFrame(
        [
            {
                "control_id": k,
                "control": v[0],
                "owner": v[1],
                "exceptions": int((reg.control_id == k).sum()),
                "amount_usd": float(reg.loc[reg.control_id == k, "amount_usd"].sum()),
                "result": "EXCEPTIONS" if (reg.control_id == k).any() else "PASS",
            }
            for k, v in CONTROLS.items()
        ]
    )
    return reg, summary, {"reconciliation": rec, "deposits": dep_checks}


def audit_sample(x: pd.DataFrame, rv: pd.DataFrame, n: int = 25) -> pd.DataFrame:
    """Sample test: 20 accounts at random plus 5 from the highest-risk stratum (undocumented or treaty claims), re-performed
    payment by payment. Evidence: form, key attributes, rate supported by documentation vs rate booked."""
    rng = np.random.default_rng(CFG["seed"])
    risky = rv[(rv.doc_status != "W-8 valid") & (rv.doc_status != "W-9 valid")].account_id
    base = rng.choice(sorted(set(rv.account_id) - set(risky)), n - 5, replace=False)
    pick = list(base) + list(rng.choice(sorted(risky), 5, replace=False))
    rows = []
    for a in pick:
        r = rv.set_index("account_id").loc[a]
        p = x[x.account_id == a]
        fails = p[p.finding != "OK"]
        rows.append(
            {
                "account_id": a,
                "stratum": "high risk" if a in set(risky) else "random",
                "form": r.form,
                "doc_status": r.doc_status,
                "issues": r.issues,
                "payments_tested": len(p),
                "gross_usd": p.gross_usd.sum(),
                "booked_wht_usd": p.booked_wht_usd.sum(),
                "supported_wht_usd": p.req_wht_usd.sum(),
                "payments_failed": len(fails),
                "result": "FAIL" if len(fails) else "PASS",
            }
        )
    return pd.DataFrame(rows)
