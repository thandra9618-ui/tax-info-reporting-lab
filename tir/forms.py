"""Form 1099-DIV, 1099-INT and 1042-S records, and the Form 1042 annual summary.

Filing basis after year-end corrections:
- Over-withholding is repaid to the customer (reimbursement / set-off) before filing, so the form shows the correct tax.
- Under-withholding cannot be recovered from the customer after the fact. Under chapter 3 the withholding agent pays it,
  and it is shown in 1042-S box 11. For backup withholding it is the payer's Form 945 liability (not on the 1099).
"""

import pandas as pd

from tir.config import CFG, DATA

F = CFG["form_1042s"]
THRESHOLD = 10.0


def filing_amounts(x: pd.DataFrame) -> pd.DataFrame:
    x = x.copy()
    under, over = x.finding == "UNDER-WITHHELD", x.finding == "OVER-WITHHELD"  # 1-cent rounding differences are ignored
    x["reported_wht_usd"] = x.booked_wht_usd.where(~over, x.req_wht_usd)
    x["agent_paid_usd"] = (x.req_wht_usd - x.booked_wht_usd).where(under, 0.0).round(2)
    x["refund_due_usd"] = (x.booked_wht_usd - x.req_wht_usd).where(over, 0.0).round(2)
    return x


def _accounts():
    a = pd.read_csv(DATA / "accounts.csv", keep_default_na=False)
    f = pd.read_csv(DATA / "tax_forms.csv", keep_default_na=False, dtype={"us_tin": str, "ftin": str})
    return a.merge(f[["account_id", "us_tin", "ftin", "form"]], on="account_id")


def form_1099(x: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    acc = _accounts().set_index("account_id")
    r = x[x.reporting == "1099"]
    div = (
        r[r.income_type == "DIV"]
        .groupby("account_id")
        .agg(
            box1a_ordinary=("gross_usd", "sum"),
            box1b_qualified=("gross_usd", lambda s: s[r.loc[s.index, "qualified"]].sum()),
            box4_fed_withheld=("reported_wht_usd", "sum"),
            box7_foreign_tax=("foreign_tax_usd", "sum"),
            foreign_countries=("issuer_country", lambda s: ",".join(sorted(set(s) - {"US"}))),
            payer_liability_945=("agent_paid_usd", "sum"),
        )
        .reset_index()
    )
    div["box8_foreign_country"] = [("VARIOUS" if "," in c else c) if t > 0 else "" for c, t in zip(div.foreign_countries, div.box7_foreign_tax, strict=True)]
    div = div.drop(columns="foreign_countries")
    div = div[(div.box1a_ordinary >= THRESHOLD) | (div.box4_fed_withheld > 0)]
    intr = r[r.income_type == "INT"].assign(treas=lambda d: d.asset == "treasury")
    it = (
        intr.groupby("account_id")
        .agg(
            box1_interest=("gross_usd", lambda s: s[~intr.loc[s.index, "treas"]].sum()),
            box3_us_treasury=("gross_usd", lambda s: s[intr.loc[s.index, "treas"]].sum()),
            box4_fed_withheld=("reported_wht_usd", "sum"),
            payer_liability_945=("agent_paid_usd", "sum"),
        )
        .reset_index()
    )
    it = it[(it.box1_interest + it.box3_us_treasury >= THRESHOLD) | (it.box4_fed_withheld > 0)]
    for df in (div, it):
        df.insert(1, "recipient", df.account_id.map(acc["name"]))
        df.insert(2, "recipient_tin", df.account_id.map(acc.us_tin).fillna(""))
        df.insert(3, "basis", df.account_id.map(lambda a: "W-9" if acc.loc[a, "form"] == "W-9" else "presumed US (indicia)"))
    return div.round(2), it.round(2)


def form_1042s(x: pd.DataFrame) -> pd.DataFrame:
    acc = _accounts().set_index("account_id")
    r = x[x.reporting == "1042-S"].copy()
    r["income_code"] = r.income_type.map({"DIV": F["income_codes"]["US_DIVIDEND"], "INT": F["income_codes"]["US_INTEREST"]})
    g = (
        r.groupby(["account_id", "income_code", "chapter", "req_rate", "ch3_exemption"], dropna=False)
        .agg(
            box2_gross=("gross_usd", "sum"),
            box7a_withheld=("reported_wht_usd", "sum"),
            box11_paid_by_agent=("agent_paid_usd", "sum"),
            refund_before_filing=("refund_due_usd", "sum"),
            basis=("basis", "first"),
        )
        .reset_index()
    )
    g["box3_chapter"] = g.chapter
    g["box3a_ch3_exemption"] = g.apply(lambda q: q.ch3_exemption if q.chapter == "3" else "", axis=1)
    g["box3b_ch3_rate"] = g.apply(lambda q: f"{q.req_rate * 100:.2f}" if q.chapter == "3" else "", axis=1)
    g["box4a_ch4_exemption"] = g.apply(lambda q: F["ch4_exemption_not_subject"] if q.chapter == "3" else "", axis=1)
    g["box4b_ch4_rate"] = g.apply(lambda q: f"{q.req_rate * 100:.2f}" if q.chapter == "4" else "00.00", axis=1)
    g["box10_total_credit"] = g.box7a_withheld
    g["box13a_name"] = g.account_id.map(acc["name"])
    g["box13b_country"] = g.account_id.map(acc.res_country)
    g["box13j_ch3_status"] = g.account_id.map(lambda a: F["ch3_status"]["individual" if acc.loc[a, "holder_type"] == "I" else "corporation"])
    g["box13m_ftin"] = g.account_id.map(acc.ftin)
    g["box13o_account"] = g.account_id
    g["box13p_dob"] = g.account_id.map(acc.dob)
    g["unique_form_id"] = [f"2026{i:06d}" for i in range(1, len(g) + 1)]
    cols = [
        "unique_form_id",
        "account_id",
        "income_code",
        "box2_gross",
        "box3_chapter",
        "box3a_ch3_exemption",
        "box3b_ch3_rate",
        "box4a_ch4_exemption",
        "box4b_ch4_rate",
        "box7a_withheld",
        "box10_total_credit",
        "box11_paid_by_agent",
        "refund_before_filing",
        "box13a_name",
        "box13b_country",
        "box13j_ch3_status",
        "box13m_ftin",
        "box13o_account",
        "box13p_dob",
        "basis",
    ]
    return g[cols].round(2)


def returns_summary(x: pd.DataFrame, deposits: pd.DataFrame) -> dict:
    """Form 1042 and Form 945 liability vs deposits, after refunds of over-withholding and reclassification of tax
    booked under the wrong regime (e.g. NRA tax taken from a payee who must be treated as a US person)."""
    out = {}
    for form, rep, booked_regime in [("1042", "1042-S", "ch3"), ("945", "1099", "backup")]:
        rows = x[x.reporting == rep]
        liability = float(rows.reported_wht_usd.sum() + rows.agent_paid_usd.sum())
        withheld = float(rows.reported_wht_usd.sum())
        agent = float(rows.agent_paid_usd.sum())
        refunds = float(rows.refund_due_usd.sum())
        deposited = float(deposits.loc[deposits.form == form, "amount_usd"].sum())
        reclass_out = float(x[(x.booked_regime == booked_regime) & (x.reporting != rep)].booked_wht_usd.sum())
        reclass_in = float(x[(x.booked_regime != booked_regime) & (x.booked_regime != "none") & (x.reporting == rep)].booked_wht_usd.sum())
        credit = deposited - reclass_out + reclass_in - refunds
        out[form] = {
            "liability_usd": liability,
            "withheld_reported_usd": withheld,
            "paid_by_agent_usd": agent,
            "refunds_before_filing_usd": refunds,
            "deposited_usd": deposited,
            "reclass_out_usd": reclass_out,
            "reclass_in_usd": reclass_in,
            "balance_due_usd": liability - credit,
        }
    return out
