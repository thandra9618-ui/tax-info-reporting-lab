"""Required withholding for every income payment, compared with what the custody system booked.

Order of rules for a payment:
1. Non-US-source income: no US withholding (still reportable on Form 1099 for US persons).
2. US person on a W-9: 0%, or 24% backup withholding if the TIN is missing or invalid or a B-notice is open.
   Exempt recipients (exempt payee code) are neither withheld on nor reported.
3. No reliable W-8 on the payment date (expired, invalid, uncured US indicia): presumption rules.
   An individual with US indicia is presumed a US non-exempt recipient (24% backup withholding, Form 1099).
   Otherwise the payee is presumed foreign (30%, Form 1042-S, with no portfolio-interest exemption or treaty benefit).
4. Entity claiming FFI status whose GIIN cannot be verified: chapter 4 withholding at 30% on US-source FDAP income.
5. Documented foreign person: dividends at the treaty rate if the claim is valid, otherwise 30%;
   interest on US obligations is portfolio interest at 0% (chapter 3 exemption code 05).
"""

import numpy as np
import pandas as pd

from tir.config import CFG, DATA
from tir.documentation import status_on

R = CFG["rates"]


def load_feed() -> pd.DataFrame:
    f = pd.read_csv(DATA / "income_feed.csv", parse_dates=["pay_date"])
    s = pd.read_csv(DATA / "securities.csv")
    return f.merge(s[["isin", "asset", "issuer_country", "qualified"]], on="isin")


def required(feed: pd.DataFrame, rv: pd.DataFrame) -> pd.DataFrame:
    rv_i = rv.set_index("account_id")
    out = feed.copy()
    res = {k: [] for k in ["regime", "req_rate", "chapter", "ch3_exemption", "reporting", "basis"]}
    status_cache = {d: status_on(rv, d) for d in out.pay_date.unique()}
    for r in out.itertuples():
        a = rv_i.loc[r.account_id]
        st = status_cache[r.pay_date][r.account_id]
        us_src = r.issuer_country == "US"
        div = r.income_type == "DIV"
        if a.us_person:
            if a.exempt_recipient:
                v = ("none", 0.0, "", "", "none", "exempt recipient (W-9)")
            else:
                rate = R["backup_withholding"] if a.backup_required else 0.0
                v = ("backup", rate, "", "", "1099", "backup: " + a.issues if a.backup_required else "US person, valid W-9")
        elif st != "W-8 valid" and a.holder_type == "I" and a.uncured:
            v = ("backup", R["backup_withholding"], "", "", "1099", f"presumed US: uncured indicia ({a.uncured})")
        elif not us_src:
            v = ("none", 0.0, "", "", "none", "foreign-source income to foreign person")
        elif st != "W-8 valid":
            v = ("ch3", R["nra_statutory"], "3", "", "1042-S", f"presumed foreign: {st}")
        elif not a.ch4_ok:
            v = ("ch4", R["chapter4"], "4", "", "1042-S", "chapter 4: GIIN not verified")
        elif div:
            if pd.notna(a.treaty_rate):
                v = ("ch3", float(a.treaty_rate), "3", "", "1042-S", f"treaty rate {a.res_country}")
            else:
                v = ("ch3", R["nra_statutory"], "3", "", "1042-S", "no valid treaty claim")
        else:
            v = ("ch3", 0.0, "3", CFG["form_1042s"]["ch3_exemption"]["portfolio_interest"], "1042-S", "portfolio interest")
        if not us_src and v[4] != "1099":
            v = ("none", 0.0, "", "", "none", "foreign-source income to foreign person")
        for k, x in zip(res, v, strict=True):
            res[k].append(x)
    for k, x in res.items():
        out[k] = x
    out["req_wht_usd"] = (out.gross_usd * out.req_rate).round(2)
    out["diff_usd"] = (out.booked_wht_usd - out.req_wht_usd).round(2)
    out["finding"] = np.select([out.diff_usd < -0.011, out.diff_usd > 0.011], ["UNDER-WITHHELD", "OVER-WITHHELD"], "OK")  # 1 cent = rounding
    booked_form = out.booked_regime.map({"backup": "1099", "ch3": "1042-S", "none": "none"})
    out["regime_mismatch"] = (out.regime != "none") & (booked_form != out.reporting) & (out.gross_usd > 0)
    return out
