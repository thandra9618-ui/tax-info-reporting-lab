"""Tax documentation review: W-9 / W-8BEN / W-8BEN-E validity and expiry, US indicia and cures, TIN and GIIN checks,
treaty eligibility, and the resulting status of each account for chapter 3, chapter 4 and backup withholding."""

import re

import pandas as pd

from tir.config import CFG, DATA

SSN = re.compile(r"^\d{3}-\d{2}-\d{4}$")
EIN = re.compile(r"^\d{2}-\d{7}$")
GIIN = re.compile(r"^[A-Z0-9]{6}\.[A-Z0-9]{5}\.(LE|SL|ME|BR|SP)\.\d{3}$")


def load() -> dict:
    r = {
        n: pd.read_csv(DATA / f"{n}.csv", keep_default_na=False, na_values=[""])
        for n in ["accounts", "tax_forms", "controlling_persons", "cure_documents", "irs_ffi_list"]
    }
    for c in ["us_tin", "ftin", "treaty_country", "exempt_payee_code", "ch4_status", "giin"]:
        r["tax_forms"][c] = r["tax_forms"][c].fillna("").astype(str)
    r["tax_forms"]["exempt_payee_code"] = r["tax_forms"]["exempt_payee_code"].str.replace(".0", "", regex=False)
    return r


def w8_valid_until(signed) -> pd.Timestamp:
    """A W-8BEN / W-8BEN-E stays valid until the last day of the third calendar year after the year it was signed."""
    return pd.Timestamp(year=pd.Timestamp(signed).year + 3, month=12, day=31)


def indicia(a) -> list[str]:
    out = []
    if a.holder_type == "I" and a.birth_country == "US":
        out.append("us_birthplace")
    if a.res_country == "US" or a.mail_country == "US":
        out.append("us_address")
    if str(a.phone).startswith("+1 ") and a.res_country not in ("US", "CA"):
        out.append("us_phone")
    for flag, name in [("standing_instr_us", "standing_instructions_us"), ("poa_us_address", "poa_us_address"), ("in_care_of_only", "in_care_of_only")]:
        if str(getattr(a, flag)).lower() == "true":
            out.append(name)
    return out


def review(d: dict | None = None) -> pd.DataFrame:
    """One row per account: documentation findings and the treatment they lead to."""
    d = d or load()
    acc = d["accounts"].set_index("account_id")
    forms = d["tax_forms"].set_index("account_id")
    cures = d["cure_documents"].groupby("account_id").document.apply(set).to_dict()
    cps = d["controlling_persons"].groupby("account_id").size().to_dict()
    ffi = set(d["irs_ffi_list"].giin)
    tin_counts = forms.loc[forms.us_tin.ne(""), "us_tin"].value_counts()
    rows = []
    for aid, f in forms.iterrows():
        a = acc.loc[aid]
        issues = []
        r = {"account_id": aid, "holder_type": a.holder_type, "form": f.form, "res_country": a.res_country, "signed": f.signed}
        if not str(f.signature).lower() == "true":
            issues.append("unsigned")
        if f.name_on_form != a["name"]:
            issues.append("name mismatch")
        if f.form == "W-9":
            r["valid_until"] = None
            pattern = SSN if a.holder_type == "I" else EIN
            if not f.us_tin:
                issues.append("missing TIN")
            elif not pattern.match(f.us_tin):
                issues.append("TIN format")
            if f.us_tin and tin_counts.get(f.us_tin, 0) > 1:
                issues.append("duplicate TIN")
            if str(f.b_notice).lower() == "true":
                issues.append("B-notice")
            exempt = f.exempt_payee_code != ""
            backup = (not exempt) and any(x in issues for x in ("missing TIN", "TIN format", "B-notice", "unsigned"))
            r.update(
                us_person=True,
                exempt_recipient=exempt,
                backup_required=backup,
                indicia="",
                uncured="",
                doc_status="W-9 deficient" if [i for i in issues if i != "duplicate TIN"] else "W-9 valid",
                treaty_rate=None,
                ch4_ok=True,
            )
        else:
            until = w8_valid_until(f.signed)
            r["valid_until"] = until.date()
            if f.perm_country in ("", "US") or str(f.po_box).lower() == "true":
                issues.append("permanent address")
            if not f.ftin:
                issues.append("missing FTIN")
            ind = indicia(a)
            need = {doc for i in ind for doc in CFG["us_indicia_cures"][i]}
            uncured = [i for i in ind if not set(CFG["us_indicia_cures"][i]) <= cures.get(aid, set())]
            treaty = None
            if f.treaty_country:
                if f.treaty_country != f.perm_country:
                    issues.append("treaty country differs from residence")
                elif f.treaty_country not in CFG["treaty_dividend_rates"]:
                    issues.append("no US treaty with claimed country")
                else:
                    treaty = CFG["treaty_dividend_rates"][f.treaty_country]
            ch4_ok = True
            if f.form == "W-8BEN-E":
                if f.ch4_status in ("participating_ffi", "model1_ffi"):
                    if not GIIN.match(f.giin):
                        issues.append("GIIN format")
                        ch4_ok = False
                    elif f.giin not in ffi:
                        issues.append("GIIN not on IRS FFI list")
                        ch4_ok = False
                if f.ch4_status == "passive_nffe" and cps.get(aid, 0) == 0:
                    issues.append("passive NFE without controlling persons")
                if not f.ch4_status:
                    issues.append("no chapter 4 status")
                    ch4_ok = False
            blocking = [i for i in issues if i in ("unsigned", "permanent address", "name mismatch")]
            if blocking:
                status = "W-8 invalid"
            elif uncured:
                status = "W-8 unreliable (US indicia)"
            else:
                status = "W-8 valid"
            r.update(
                us_person=False,
                exempt_recipient=False,
                backup_required=False,
                indicia=";".join(ind),
                uncured=";".join(uncured),
                cures_needed=";".join(sorted(need)),
                doc_status=status,
                treaty_rate=treaty if status == "W-8 valid" else None,
                ch4_ok=ch4_ok,
            )
        r["issues"] = "; ".join(issues)
        rows.append(r)
    return pd.DataFrame(rows)


def status_on(rv: pd.DataFrame, when) -> pd.Series:
    """Documentation status for each account on a payment date (W-8s lapse at their expiry)."""
    when = pd.Timestamp(when)
    s = rv.set_index("account_id").doc_status.copy()
    exp = rv.set_index("account_id").valid_until
    lapsed = exp.notna() & (pd.to_datetime(exp) < when) & s.str.startswith("W-8")
    s[lapsed] = "W-8 expired"
    return s
