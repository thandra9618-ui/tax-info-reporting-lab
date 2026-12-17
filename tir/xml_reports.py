"""CRS and FATCA account reports for the Irish Revenue return, as XML.

Element names follow the OECD CRS XML v2.0 and FATCA XML v2.0 schemas (MessageSpec, ReportingFI, AccountReport,
AccountHolder, ControllingPerson / SubstantialOwner, AccountBalance, Payment). Each file is validated against the
simplified schemas in xml/schemas/, which enforce structure, required elements and code lists. They are not the official
OECD/IRS XSDs, and Revenue's ROS submission specifics are out of scope.
"""

from datetime import datetime

import pandas as pd
from lxml import etree

from tir.config import CFG, DATA, OUT, ROOT, YEAR

CRS_NS, CRS_STF = "urn:oecd:ties:crs:v2", "urn:oecd:ties:crsstf:v5"
FAT_NS, FAT_STF = "urn:oecd:ties:fatca:v2", "urn:oecd:ties:stffatcatypes:v2"
INST = CFG["institution"]
SCHEMAS = ROOT / "xml" / "schemas"


def _el(parent, ns, tag, text=None, **attrs):
    e = etree.SubElement(parent, f"{{{ns}}}{tag}", **{k: str(v) for k, v in attrs.items()})
    if text is not None:
        e.text = str(text)
    return e


def _data():
    acc = pd.read_csv(DATA / "accounts.csv", keep_default_na=False)
    forms = pd.read_csv(DATA / "tax_forms.csv", keep_default_na=False, dtype={"us_tin": str, "ftin": str, "exempt_payee_code": str})
    cps = pd.read_csv(DATA / "controlling_persons.csv", keep_default_na=False)
    bal = pd.read_csv(DATA / "account_balances.csv")
    return acc.merge(forms, on="account_id").merge(bal, on="account_id"), cps


def income_by_account(x: pd.DataFrame) -> pd.DataFrame:
    return x.pivot_table(index="account_id", columns="income_type", values="gross_usd", aggfunc="sum", fill_value=0.0)


def crs_population(rv: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """CRS reportable accounts: individuals and entities resident in a reportable jurisdiction (not IE, not US), and
    passive NFEs (any residence) with controlling persons resident in a reportable jurisdiction. FIs are not reported."""
    a, cps = _data()
    reportable = lambda c: c not in (CFG["crs_reporting_country"], *CFG["crs_non_participating"]) and c != ""
    a = a[a.form != "W-9"]
    a = a.merge(rv[["account_id", "doc_status"]], on="account_id")
    a = a[a.doc_status != "W-8 unreliable (US indicia)"]  # treated as US: reported under FATCA
    cps_rep = cps[cps.cp_res_country.map(reportable)]
    rows = []
    for r in a.itertuples():
        if r.holder_type == "I":
            if reportable(r.res_country):
                rows.append((r.account_id, "CRS102"))
        elif r.ch4_status == "passive_nffe":
            if r.account_id in set(cps_rep.account_id):
                rows.append((r.account_id, "CRS101"))
            elif reportable(r.res_country):
                rows.append((r.account_id, "CRS103"))
        elif r.ch4_status == "active_nffe" and reportable(r.res_country):
            rows.append((r.account_id, "CRS102"))
    pop = pd.DataFrame(rows, columns=["account_id", "acct_holder_type"]).merge(a, on="account_id")
    return pop, cps_rep


def fatca_population(rv: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """US reportable accounts: specified US persons on W-9 (not exempt), individuals treated as US because of uncured
    indicia, and passive NFFEs with US controlling persons (substantial US owners)."""
    a, cps = _data()
    a = a.merge(rv[["account_id", "doc_status"]], on="account_id")
    us_cp = cps[cps.cp_res_country == "US"]
    rows = []
    for r in a.itertuples():
        if r.form == "W-9" and r.exempt_payee_code == "":
            rows.append((r.account_id, "" if r.holder_type == "I" else "FATCA104"))
        elif r.doc_status == "W-8 unreliable (US indicia)":
            rows.append((r.account_id, ""))
        elif r.ch4_status == "passive_nffe" and r.account_id in set(us_cp.account_id):
            rows.append((r.account_id, "FATCA102"))
    return pd.DataFrame(rows, columns=["account_id", "acct_holder_type"]).merge(a, on="account_id"), us_cp


def _address(parent, ns, country, street, city, postcode):
    ad = _el(parent, ns, "Address")
    _el(ad, ns, "CountryCode", country)
    fx = _el(ad, ns, "AddressFix")
    _el(fx, ns, "Street", street)
    _el(fx, ns, "PostCode", postcode)
    _el(fx, ns, "City", city)


def _doc(parent, ns, stf, ref, kind):
    d = _el(parent, ns, "DocSpec")
    _el(d, stf, "DocTypeIndic", kind)
    _el(d, stf, "DocRefId", ref)


def build_crs(rv, x, test=True) -> tuple[bytes, dict]:
    pop, cps = crs_population(rv)
    inc = income_by_account(x)
    ns, stf = CRS_NS, CRS_STF
    root = etree.Element(f"{{{ns}}}CRS_OECD", nsmap={None: ns, "stf": stf}, version="2.0")
    ms = _el(root, ns, "MessageSpec")
    _el(ms, ns, "SendingCompanyIN", INST["irish_tax_number"])
    _el(ms, ns, "TransmittingCountry", "IE")
    _el(ms, ns, "ReceivingCountry", "IE")
    _el(ms, ns, "MessageType", "CRS")
    _el(ms, ns, "MessageRefId", f"IE{YEAR}{INST['irish_tax_number']}CRS0001")
    _el(ms, ns, "MessageTypeIndic", "CRS701")
    _el(ms, ns, "ReportingPeriod", f"{YEAR}-12-31")
    _el(ms, ns, "Timestamp", datetime(YEAR + 1, 1, 8, 9, 0, 0).isoformat())
    body = _el(root, ns, "CrsBody")
    fi = _el(body, ns, "ReportingFI")
    _el(fi, ns, "ResCountryCode", "IE")
    _el(fi, ns, "IN", INST["irish_tax_number"], issuedBy="IE")
    _el(fi, ns, "Name", INST["name"])
    _address(fi, ns, "IE", "1 Custom House Quay", "Dublin", "D01")
    kind = "OECD11" if test else "OECD1"
    _doc(fi, ns, stf, f"IE{YEAR}-FI-1", kind)
    grp = _el(body, ns, "ReportingGroup")
    gaps = {"tin_unknown": 0, "dob_missing": 0}
    cps_by = cps.groupby("account_id")
    for r in pop.itertuples():
        ar = _el(grp, ns, "AccountReport")
        _doc(ar, ns, stf, f"IE{YEAR}-{r.account_id}", kind)
        _el(ar, ns, "AccountNumber", r.account_id)
        ah = _el(ar, ns, "AccountHolder")
        if r.holder_type == "I":
            ind = _el(ah, ns, "Individual")
            _el(ind, ns, "ResCountryCode", r.res_country)
            if r.ftin:
                _el(ind, ns, "TIN", r.ftin, issuedBy=r.res_country)
            else:
                _el(ind, ns, "TIN", "NOTIN", unknown="true")
                gaps["tin_unknown"] += 1
            nm = _el(ind, ns, "Name")
            _el(nm, ns, "FirstName", r.first_name)
            _el(nm, ns, "LastName", r.last_name)
            _address(ind, ns, r.res_country, r.street, r.city, r.postcode)
            if r.dob:
                bi = _el(ind, ns, "BirthInfo")
                _el(bi, ns, "BirthDate", r.dob)
            else:
                gaps["dob_missing"] += 1
        else:
            org = _el(ah, ns, "Organisation")
            _el(org, ns, "ResCountryCode", r.res_country)
            _el(org, ns, "IN", r.ftin or "NOTIN", issuedBy=r.res_country)
            _el(org, ns, "Name", r.name)
            _address(org, ns, r.res_country, r.street, r.city, r.postcode)
            _el(ah, ns, "AcctHolderType", r.acct_holder_type)
        if r.acct_holder_type in ("CRS101",) and r.account_id in cps_by.groups:
            for c in cps_by.get_group(r.account_id).itertuples():
                cp = _el(ar, ns, "ControllingPerson")
                ci = _el(cp, ns, "Individual")
                _el(ci, ns, "ResCountryCode", c.cp_res_country)
                _el(ci, ns, "TIN", c.cp_tin, issuedBy=c.cp_res_country)
                nm = _el(ci, ns, "Name")
                first, _, last = c.cp_name.partition(" ")
                _el(nm, ns, "FirstName", first)
                _el(nm, ns, "LastName", last)
                _address(ci, ns, c.cp_res_country, "Not provided", "Not provided", "00000")
                bi = _el(ci, ns, "BirthInfo")
                _el(bi, ns, "BirthDate", c.cp_dob)
                _el(cp, ns, "CtrlgPersonType", "CRS801")
        _el(ar, ns, "AccountBalance", f"{r.year_end_balance_usd:.2f}", currCode="USD")
        for t, code in [("DIV", "CRS501"), ("INT", "CRS502")]:
            amt = float(inc.loc[r.account_id, t]) if r.account_id in inc.index and t in inc.columns else 0.0
            if amt > 0:
                p = _el(ar, ns, "Payment")
                _el(p, ns, "Type", code)
                _el(p, ns, "PaymentAmnt", f"{amt:.2f}", currCode="USD")
        if r.gross_proceeds_usd > 0:
            p = _el(ar, ns, "Payment")
            _el(p, ns, "Type", "CRS503")
            _el(p, ns, "PaymentAmnt", f"{r.gross_proceeds_usd:.2f}", currCode="USD")
    xml = etree.tostring(root, pretty_print=True, xml_declaration=True, encoding="UTF-8")
    by_country = pop.groupby("res_country").size().sort_values(ascending=False).to_dict()
    return xml, {
        "accounts": len(pop),
        "controlling_persons": int(cps[cps.account_id.isin(pop.account_id)].shape[0]),
        "by_holder_type": pop.acct_holder_type.value_counts().to_dict(),
        "by_country": by_country,
        **gaps,
    }


def build_fatca(rv, x, test=True) -> tuple[bytes, dict]:
    pop, us_cp = fatca_population(rv)
    inc = income_by_account(x)
    ns, stf = FAT_NS, FAT_STF
    root = etree.Element(f"{{{ns}}}FATCA_OECD", nsmap={None: ns, "sfa": stf}, version="2.0")
    ms = _el(root, ns, "MessageSpec")
    _el(ms, stf, "SendingCompanyIN", INST["giin"])
    _el(ms, stf, "TransmittingCountry", "IE")
    _el(ms, stf, "ReceivingCountry", "US")
    _el(ms, stf, "MessageType", "FATCA")
    _el(ms, stf, "MessageRefId", f"IE{YEAR}{INST['giin']}FATCA0001")
    _el(ms, stf, "ReportingPeriod", f"{YEAR}-12-31")
    _el(ms, stf, "Timestamp", datetime(YEAR + 1, 1, 8, 9, 0, 0).isoformat())
    body = _el(root, ns, "FATCA")
    fi = _el(body, ns, "ReportingFI")
    _el(fi, stf, "ResCountryCode", "IE")
    _el(fi, stf, "TIN", INST["giin"], issuedBy="US")
    _el(fi, stf, "Name", INST["name"])
    kind = "FATCA11" if test else "FATCA1"
    _doc(fi, ns, ns, f"{INST['giin']}.{YEAR}-FI", kind)
    grp = _el(body, ns, "ReportingGroup")
    gaps = {"tin_missing": 0}
    for r in pop.itertuples():
        ar = _el(grp, ns, "AccountReport")
        _doc(ar, ns, ns, f"{INST['giin']}.{YEAR}-{r.account_id}", kind)
        _el(ar, ns, "AccountNumber", r.account_id)
        ah = _el(ar, ns, "AccountHolder")
        holder = _el(ah, ns, "Individual" if r.holder_type == "I" else "Organisation")
        _el(holder, stf, "ResCountryCode", r.res_country)
        tin = r.us_tin if r.us_tin else "AAAAAAAAA"  # IRS placeholder for an undocumented US TIN
        gaps["tin_missing"] += 0 if r.us_tin else 1
        _el(holder, stf, "TIN", tin, issuedBy="US")
        nm = _el(holder, stf, "Name")
        if r.holder_type == "I":
            _el(nm, stf, "FirstName", r.first_name)
            _el(nm, stf, "LastName", r.last_name)
        else:
            nm.text = r.name
        if r.acct_holder_type:
            _el(ah, ns, "AcctHolderType", r.acct_holder_type)
        if r.acct_holder_type == "FATCA102":
            for c in us_cp[us_cp.account_id == r.account_id].itertuples():
                so = _el(ar, ns, "SubstantialOwner")
                ii = _el(so, ns, "Individual")
                _el(ii, stf, "TIN", c.cp_tin, issuedBy="US")
                nm = _el(ii, stf, "Name")
                first, _, last = c.cp_name.partition(" ")
                _el(nm, stf, "FirstName", first)
                _el(nm, stf, "LastName", last)
        _el(ar, ns, "AccountBalance", f"{r.year_end_balance_usd:.2f}", currCode="USD")
        for t, code in [("DIV", "FATCA501"), ("INT", "FATCA502")]:
            amt = float(inc.loc[r.account_id, t]) if r.account_id in inc.index and t in inc.columns else 0.0
            if amt > 0:
                p = _el(ar, ns, "Payment")
                _el(p, ns, "Type", code)
                _el(p, ns, "PaymentAmnt", f"{amt:.2f}", currCode="USD")
    xml = etree.tostring(root, pretty_print=True, xml_declaration=True, encoding="UTF-8")
    return xml, {
        "accounts": len(pop),
        "substantial_owners": int(us_cp[us_cp.account_id.isin(pop.account_id)].shape[0]),
        "by_holder_type": pop.acct_holder_type.replace("", "Individual").value_counts().to_dict(),
        **gaps,
    }


def validate(xml: bytes, xsd_name: str) -> list[str]:
    schema = etree.XMLSchema(etree.parse(str(SCHEMAS / xsd_name)))
    doc = etree.fromstring(xml)
    return [] if schema.validate(doc) else [str(e) for e in schema.error_log]


def write_all(rv, x) -> dict:
    (OUT / "xml").mkdir(parents=True, exist_ok=True)
    crs, cs = build_crs(rv, x)
    fat, fs = build_fatca(rv, x)
    (OUT / "xml" / f"CRS_IE_{YEAR}.xml").write_bytes(crs)
    (OUT / "xml" / f"FATCA_IE_{YEAR}.xml").write_bytes(fat)
    cs["schema_errors"] = validate(crs, "crs_simplified.xsd")
    fs["schema_errors"] = validate(fat, "fatca_simplified.xsd")
    return {"crs": cs, "fatca": fs}
