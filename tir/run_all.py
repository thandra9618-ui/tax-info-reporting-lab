"""Year-end run: documentation review -> withholding -> forms -> returns -> CRS/FATCA XML -> controls -> outputs/."""

import json

import pandas as pd

from tir import controls, documentation, forms, generate, withholding, xml_reports
from tir.config import CFG, DATA, OUT


def run(regenerate: bool = True) -> dict:
    if regenerate or not (DATA / "accounts.csv").exists():
        generate.main()
    OUT.mkdir(exist_ok=True)
    rv = documentation.review()
    x = forms.filing_amounts(withholding.required(withholding.load_feed(), rv))
    div, intr = forms.form_1099(x)
    s1042 = forms.form_1042s(x)
    dep = pd.read_csv(DATA / "tax_deposits.csv", dtype={"form": str})
    returns = forms.returns_summary(x, dep)
    xmls = xml_reports.write_all(rv, x)
    crs_pop, _ = xml_reports.crs_population(rv)
    fat_pop, _ = xml_reports.fatca_population(rv)
    reg, summary, extra = controls.run(rv, x, s1042, dep, crs_pop, fat_pop)
    sample = controls.audit_sample(x, rv)

    for name, df in {
        "documentation_review": rv,
        "withholding_by_payment": x,
        "form_1099_div": div,
        "form_1099_int": intr,
        "form_1042s": s1042,
        "exceptions_register": reg,
        "controls_summary": summary,
        "income_reconciliation": extra["reconciliation"],
        "deposit_check": extra["deposits"],
        "audit_sample": sample,
    }.items():
        df.to_csv(OUT / f"{name}.csv", index=False)

    key = pd.read_csv(DATA / "_answer_key.csv")
    flagged = set(reg.reference)
    us_div = set(x[(x.issuer_country == "US") & (x.income_type == "DIV")].account_id)
    found = key.assign(
        found=key.account_id.isin(flagged) | key.issue.eq("ledger_break") & (extra["reconciliation"].gross_break.abs() > 0.01).any(),
        no_effect=key.issue.isin(["over_withholding", "non_treaty_claim"]) & ~key.account_id.isin(us_div),
    )
    a = {
        "institution": CFG["institution"]["name"],
        "tax_year": CFG["tax_year"],
        "run_date": CFG["run_date"],
        "population": {
            "accounts": len(rv),
            "individuals": int((rv.holder_type == "I").sum()),
            "entities": int((rv.holder_type == "E").sum()),
            "payments": len(x),
            "gross_income_usd": float(x.gross_usd.sum()),
            "us_source_usd": float(x[x.issuer_country == "US"].gross_usd.sum()),
            "doc_status": rv.doc_status.value_counts().to_dict(),
            "forms": rv.form.value_counts().to_dict(),
        },
        "withholding": {
            "by_finding": x.groupby("finding").agg(n=("event_id", "size"), usd=("diff_usd", "sum")).round(2).to_dict("index"),
            "under_withheld_usd": float(-x.loc[x.finding == "UNDER-WITHHELD", "diff_usd"].sum()),
            "over_withheld_usd": float(x.loc[x.finding == "OVER-WITHHELD", "diff_usd"].sum()),
            "accounts_wrong": int(x.loc[x.finding != "OK", "account_id"].nunique()),
            "by_basis": x[x.finding != "OK"].groupby("basis").diff_usd.sum().round(2).sort_values().head(12).to_dict(),
            "regime_mismatch_accounts": int(x.loc[x.regime_mismatch, "account_id"].nunique()),
        },
        "forms": {
            "1099_div": len(div),
            "1099_int": len(intr),
            "1042s": len(s1042),
            "1042s_recipients": int(s1042.account_id.nunique()),
            "1099_div_total": float(div.box1a_ordinary.sum()),
            "1099_int_total": float(intr.box1_interest.sum() + intr.box3_us_treasury.sum()),
            "1099_backup_reported": float(div.box4_fed_withheld.sum() + intr.box4_fed_withheld.sum()),
            "1042s_gross": float(s1042.box2_gross.sum()),
            "1042s_by_code_rate": s1042.groupby(["income_code", "box3_chapter", "box3b_ch3_rate"])
            .box2_gross.sum()
            .round(2)
            .reset_index()
            .astype(str)
            .to_dict("records"),
        },
        "returns": returns,
        "xml": xmls,
        "controls": summary.to_dict("records"),
        "exceptions": {"total": len(reg), "high": int((reg.severity == "High").sum()), "by_control": reg.control_id.value_counts().sort_index().to_dict()},
        "deposits": extra["deposits"].status.value_counts().to_dict(),
        "reconciliation": {
            "events": len(extra["reconciliation"]),
            "breaks": int((extra["reconciliation"].gross_break.abs() > 0.01).sum()),
            "break_usd": float(extra["reconciliation"].gross_break.sum()),
        },
        "audit_sample": {"tested": len(sample), "fail": int((sample.result == "FAIL").sum()), "payments": int(sample.payments_tested.sum())},
        "answer_key": {
            "planted": len(found),
            "with_effect": int((~found.no_effect).sum()),
            "found": int((found.found & ~found.no_effect).sum()),
            "false_positives": int((~reg[reg.control_id.isin(["C01", "C02", "C03", "C04", "C05", "C06"])].reference.isin(key.account_id)).sum()),
        },
        "deadlines": CFG["deadlines"],
    }
    (OUT / "analysis.json").write_text(json.dumps(a, indent=1, default=str))
    return a


if __name__ == "__main__":
    a = run()
    print(
        json.dumps(
            {k: a[k] for k in ["population", "withholding", "returns", "exceptions", "deposits", "reconciliation", "answer_key", "audit_sample"]},
            indent=1,
            default=str,
        )
    )
