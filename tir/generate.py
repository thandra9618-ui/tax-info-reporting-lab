"""Synthetic securities-custody data for tax year 2026.

Accounts and their tax forms, US indicia and cure documents, controlling persons, securities, dividend and coupon
events, per-account income entitlements with the withholding the legacy custody system booked, the income ledger,
and the tax deposits made. The legacy system trusts whatever form is on file: it ignores expiry, US indicia,
treaty eligibility, missing TINs and GIIN validity. Those gaps, plus a few operational errors, are the planted issues.
"""

import string

import numpy as np
import pandas as pd

from tir.config import CFG, DATA, YEAR

COUNTRIES = {  # residence country weights for non-US holders
    "IE": 0.24,
    "GB": 0.14,
    "DE": 0.08,
    "FR": 0.06,
    "NL": 0.04,
    "ES": 0.04,
    "IT": 0.04,
    "CH": 0.04,
    "CA": 0.04,
    "JP": 0.04,
    "CN": 0.03,
    "IN": 0.07,
    "SG": 0.04,
    "HK": 0.04,
    "BR": 0.03,
    "AE": 0.03,
}
PHONE = {
    "US": "+1",
    "CA": "+1",
    "IE": "+353",
    "GB": "+44",
    "DE": "+49",
    "FR": "+33",
    "NL": "+31",
    "ES": "+34",
    "IT": "+39",
    "CH": "+41",
    "JP": "+81",
    "CN": "+86",
    "IN": "+91",
    "SG": "+65",
    "HK": "+852",
    "BR": "+55",
    "AE": "+971",
}
CITY = {
    "US": "New York",
    "IE": "Dublin",
    "GB": "London",
    "DE": "Frankfurt",
    "FR": "Paris",
    "NL": "Amsterdam",
    "ES": "Madrid",
    "IT": "Milan",
    "CH": "Zurich",
    "CA": "Toronto",
    "JP": "Tokyo",
    "CN": "Shanghai",
    "IN": "Mumbai",
    "SG": "Singapore",
    "HK": "Hong Kong",
    "BR": "Sao Paulo",
    "AE": "Dubai",
}
FIRST = [
    "Aoife",
    "Liam",
    "Sofia",
    "Lukas",
    "Emma",
    "Noah",
    "Chloe",
    "Hiro",
    "Mei",
    "Arjun",
    "Priya",
    "Lucas",
    "Ana",
    "Omar",
    "Sara",
    "Conor",
    "Niamh",
    "Marco",
    "Julia",
    "Yuki",
    "Wei",
    "Ravi",
    "Isabel",
    "Pierre",
    "Hannah",
    "James",
    "Olivia",
    "Mateo",
    "Leila",
    "Finn",
]
LAST = [
    "Byrne",
    "Murphy",
    "Schmidt",
    "Dubois",
    "Rossi",
    "Garcia",
    "Tanaka",
    "Chen",
    "Sharma",
    "Silva",
    "Smith",
    "Brown",
    "Muller",
    "Kelly",
    "Walsh",
    "Nakamura",
    "Li",
    "Patel",
    "Costa",
    "Martin",
    "Novak",
    "Haddad",
    "Larsen",
    "Fischer",
    "Moreau",
    "Ryan",
]
ENT_SUFFIX = {
    "IE": "DAC",
    "GB": "Ltd",
    "DE": "GmbH",
    "FR": "SAS",
    "NL": "BV",
    "ES": "SL",
    "IT": "Srl",
    "CH": "AG",
    "CA": "Inc",
    "JP": "KK",
    "CN": "Co Ltd",
    "IN": "Pvt Ltd",
    "SG": "Pte Ltd",
    "HK": "Ltd",
    "BR": "Ltda",
    "AE": "FZE",
    "US": "LLC",
}
PLANTED = {
    "expired_w8ben": "W-8BEN signed in 2022 expired on 31 Dec 2025; legacy kept applying the treaty rate in 2026",
    "uncured_us_birthplace": "W-8BEN holder born in the US with no cure documents; legacy applied the treaty rate",
    "us_address_change": "W-8BEN holder moved to a US address (change in circumstances); legacy kept the treaty rate",
    "w9_missing_tin": "W-9 on file without a TIN; legacy did not apply backup withholding",
    "b_notice": "IRS B-notice received for an incorrect TIN; legacy did not start backup withholding",
    "non_treaty_claim": "Treaty rate claimed by residents of countries with no US treaty (SG, HK, AE, BR)",
    "invalid_giin": "W-8BEN-E claiming participating FFI status with a malformed or unlisted GIIN",
    "passive_nfe_no_cp": "Passive NFE with no controlling persons recorded (CRS)",
    "over_withholding": "Valid treaty claims (IE/GB residents) withheld at 30% instead of 15%",
    "ledger_break": "One coupon event: income ledger posted, but 3 entitlements missing from the tax reporting feed",
    "late_deposit": "One quarter-monthly 1042 deposit made 5 weekdays late (4 US business days: Juneteenth falls in between)",
    "short_deposit": "One 945 backup-withholding deposit short",
    "duplicate_tin": "The same US TIN on two unrelated accounts",
    "missing_dob": "CRS-reportable individuals with no date of birth on file",
}


def _tin(rng, kind):
    if kind == "ssn":
        return f"{rng.integers(100, 899):03d}-{rng.integers(10, 99):02d}-{rng.integers(1000, 9999):04d}"
    return f"{rng.integers(10, 99):02d}-{rng.integers(1000000, 9999999):07d}"


def _street(rng):
    return f"{rng.integers(1, 200)} {rng.choice(['Main', 'Harbour', 'Station', 'Park', 'River', 'Market'])} {rng.choice(['Street', 'Road', 'Avenue'])}"


def _giin(rng, country_num="372"):
    al = list(string.ascii_uppercase + string.digits)
    return f"{''.join(rng.choice(al, 6))}.{''.join(rng.choice(al, 5))}.LE.{country_num}"


def accounts(rng, n_ind=1420, n_ent=580):
    rows = []
    ctry = list(COUNTRIES)
    p = np.array(list(COUNTRIES.values()))
    p = p / p.sum()
    for i in range(n_ind + n_ent):
        ind = i < n_ind
        us = rng.random() < (0.16 if ind else 0.12)
        res = "US" if us else rng.choice(ctry, p=p)
        first, last = rng.choice(FIRST), rng.choice(LAST)
        rows.append(
            {
                "account_id": f"LCS{100000 + i}",
                "holder_type": "I" if ind else "E",
                "name": f"{first} {last}" if ind else f"{last} {rng.choice(['Holdings', 'Capital', 'Investments', 'Trading', 'Partners'])} {ENT_SUFFIX[res]}",
                "first_name": first if ind else "",
                "last_name": last if ind else "",
                "dob": (pd.Timestamp("1950-01-01") + pd.Timedelta(days=int(rng.integers(0, 20000)))).date() if ind else None,
                "citizenship": res if ind else "",
                "birth_country": res if ind else "",
                "res_country": res,
                "street": _street(rng),
                "city": CITY[res],
                "postcode": f"{rng.integers(10000, 99999)}",
                "mail_country": res,
                "phone": f"{PHONE[res]} {rng.integers(1000000, 9999999)}",
                "standing_instr_us": False,
                "poa_us_address": False,
                "in_care_of_only": False,
                "opened": (pd.Timestamp("2012-01-01") + pd.Timedelta(days=int(rng.integers(0, 5000)))).date(),
            }
        )
    return pd.DataFrame(rows)


def documentation(rng, acc):
    """The form on file for each account, as captured from the paper/e-form, plus controlling persons and cures."""
    docs, cps, cures = [], [], []
    for a in acc.itertuples():
        us, ind = a.res_country == "US", a.holder_type == "I"
        signed = (pd.Timestamp(f"{rng.integers(2023, 2027)}-01-01") + pd.Timedelta(days=int(rng.integers(0, 360)))).date()
        signed = min(signed, pd.Timestamp(f"{YEAR}-06-30").date())
        d = {
            "account_id": a.account_id,
            "form": None,
            "signed": signed,
            "signature": True,
            "name_on_form": a.name,
            "perm_country": a.res_country,
            "po_box": False,
            "ftin": f"{a.res_country}{rng.integers(10**7, 10**8)}" if not us else "",
            "dob_on_form": a.dob,
            "treaty_country": "",
            "us_tin": "",
            "exempt_payee_code": "",
            "b_notice": False,
            "legacy_backup_flag": False,
            "ch4_status": "",
            "giin": "",
            "crs_self_cert": True,
        }
        if us:
            d["form"] = "W-9"
            d["us_tin"] = _tin(rng, "ssn" if ind else "ein")
            if not ind and rng.random() < 0.6:
                d["exempt_payee_code"] = "5"  # corporation
        elif ind:
            d["form"] = "W-8BEN"
            d["treaty_country"] = a.res_country if a.res_country in CFG["treaty_dividend_rates"] else ""
        else:
            d["form"] = "W-8BEN-E"
            d["treaty_country"] = a.res_country if a.res_country in CFG["treaty_dividend_rates"] else ""
            r = rng.random()
            d["ch4_status"] = "active_nffe" if r < 0.45 else "passive_nffe" if r < 0.75 else "participating_ffi" if r < 0.9 else "model1_ffi"
            if d["ch4_status"] in ("participating_ffi", "model1_ffi"):
                d["giin"] = _giin(rng)
            if d["ch4_status"] == "passive_nffe":
                for _ in range(int(rng.integers(1, 3))):
                    cres = a.res_country if rng.random() < 0.7 else rng.choice(list(COUNTRIES) + ["US"])
                    cps.append(
                        {
                            "account_id": a.account_id,
                            "cp_name": f"{rng.choice(FIRST)} {rng.choice(LAST)}",
                            "cp_res_country": cres,
                            "cp_dob": (pd.Timestamp("1955-01-01") + pd.Timedelta(days=int(rng.integers(0, 15000)))).date(),
                            "cp_tin": f"{cres}{rng.integers(10**7, 10**8)}" if cres != "US" else _tin(rng, "ssn"),
                            "ownership_pct": 25 + int(rng.integers(0, 50)),
                        }
                    )
        docs.append(d)
    docs = pd.DataFrame(docs)
    return docs, pd.DataFrame(cps), cures


def plant(rng, acc, docs, cps):
    """Inject the documented issues. Returns an answer key: account_id -> issue."""
    key = []
    A = acc.set_index("account_id")
    D = docs.set_index("account_id")
    w8 = D.index[(D.form == "W-8BEN") & D.treaty_country.ne("")]
    w8_ieg = D.index[(D.form == "W-8BEN") & D.perm_country.isin(["IE", "GB"])]
    w9 = D.index[(D.form == "W-9") & (D.exempt_payee_code == "")]
    pick = lambda idx, n, excl: rng.choice(sorted(set(idx) - excl), n, replace=False)
    used = set()

    for a in pick(w8, 23, used):
        D.loc[a, "signed"] = pd.Timestamp(f"2022-{rng.integers(1, 12):02d}-15").date()
        key.append((a, "expired_w8ben"))
        used.add(a)
    born = pick(w8, 14, used)
    for i, a in enumerate(born):
        A.loc[a, "birth_country"] = "US"
        used.add(a)
        if i < 11:
            key.append((a, "uncured_us_birthplace"))
    cures = [
        {"account_id": a, "document": doc, "received": pd.Timestamp("2025-03-10").date()} for a in born[11:] for doc in CFG["us_indicia_cures"]["us_birthplace"]
    ]  # 3 properly cured: must NOT be flagged
    for a in pick(w8, 3, used):
        A.loc[a, ["mail_country", "city"]] = ["US", "Boston"]
        key.append((a, "us_address_change"))
        used.add(a)
    for a in pick(w8, 6, used):  # other indicia, all cured
        A.loc[a, "phone"] = f"+1 {rng.integers(1000000, 9999999)}"
        cures += [{"account_id": a, "document": "non_us_passport", "received": pd.Timestamp("2024-09-01").date()}]
        used.add(a)
    for a in pick(w9, 9, used):
        D.loc[a, "us_tin"] = ""
        key.append((a, "w9_missing_tin"))
        used.add(a)
    for a in pick(w9, 4, used):
        D.loc[a, "b_notice"] = True
        key.append((a, "b_notice"))
        used.add(a)
    for a in pick(w9, 12, used):  # B-notices the legacy system did act on (correct)
        D.loc[a, ["b_notice", "legacy_backup_flag"]] = [True, True]
        used.add(a)
    for a in pick(D.index[(D.form == "W-8BEN") & D.perm_country.isin(CFG["no_treaty"])], 6, used):
        D.loc[a, "treaty_country"] = D.loc[a, "perm_country"]
        key.append((a, "non_treaty_claim"))
        used.add(a)
    ffis = D.index[D.ch4_status.isin(["participating_ffi", "model1_ffi"])]
    for i, a in enumerate(pick(ffis, 4, used)):
        D.loc[a, "giin"] = D.loc[a, "giin"].replace(".LE.", ".XX.") if i < 2 else D.loc[a, "giin"][:-3] + "999"
        key.append((a, "invalid_giin"))
        used.add(a)
    passive = sorted(set(D.index[D.ch4_status == "passive_nffe"]) - used)
    for a in rng.choice(passive, 5, replace=False):
        cps = cps[cps.account_id != a]
        key.append((a, "passive_nfe_no_cp"))
        used.add(a)
    for a in pick(w8_ieg, 15, used):
        key.append((a, "over_withholding"))
        used.add(a)
    ust = D.index[(D.form == "W-9") & D.us_tin.ne("") & ~D.b_notice]
    a1, a2 = pick(ust, 2, used)
    D.loc[a2, "us_tin"] = D.loc[a1, "us_tin"]
    key += [(a1, "duplicate_tin"), (a2, "duplicate_tin")]
    used |= {a1, a2}
    crs_ind = D.index[(D.form == "W-8BEN") & ~D.perm_country.isin(["IE", "US"])]
    for a in pick(crs_ind, 7, used):
        A.loc[a, "dob"] = None
        D.loc[a, "dob_on_form"] = None
        key.append((a, "missing_dob"))
        used.add(a)
    return A.reset_index(), D.reset_index(), cps, pd.DataFrame(cures), pd.DataFrame(key, columns=["account_id", "issue"])


def securities(rng):
    us_eq = [
        ("Northwind Corp", 0.62),
        ("Bluefin Systems", 0.44),
        ("Granite Rail", 0.95),
        ("Pioneer Health", 0.71),
        ("Summit Foods", 0.38),
        ("Atlas Energy", 0.88),
        ("Keystone Bank", 0.52),
        ("Harbor Retail", 0.27),
        ("Redwood Software", 0.19),
        ("Lakeside Utilities", 0.83),
    ]
    rows = [
        {"isin": f"US{rng.integers(10**9, 10**10)}0", "name": n, "asset": "equity", "issuer_country": "US", "rate": r, "freq": 4, "qualified": True}
        for n, r in us_eq
    ]
    rows += [
        {"isin": f"US{rng.integers(10**9, 10**10)}1", "name": n, "asset": "corp_bond", "issuer_country": "US", "rate": c, "freq": 2, "qualified": False}
        for n, c in [
            ("Northwind 4.25% 2031", 0.0425),
            ("Granite Rail 5.10% 2034", 0.051),
            ("Atlas Energy 3.90% 2029", 0.039),
            ("Keystone Bank 4.75% 2030", 0.0475),
        ]
    ]
    rows += [
        {
            "isin": f"US912{rng.integers(10**6, 10**7)}2",
            "name": "US Treasury 4.00% 2033",
            "asset": "treasury",
            "issuer_country": "US",
            "rate": 0.04,
            "freq": 2,
            "qualified": False,
        }
    ]
    rows += [
        {"isin": f"{c}{rng.integers(10**9, 10**10)}3", "name": n, "asset": "equity", "issuer_country": c, "rate": r, "freq": 2, "qualified": True}
        for n, c, r in [("Shannon Airways plc", "IE", 0.35), ("Rheinwerk AG", "DE", 1.10), ("Thames Water Assets plc", "GB", 0.48), ("Lumiere SA", "FR", 0.90)]
    ]
    return pd.DataFrame(rows)


def events_and_entitlements(rng, acc, sec):
    ev = []
    for s in sec.itertuples():
        months = [3, 6, 9, 12] if s.freq == 4 else [5, 11]
        for m in months:
            pay = pd.Timestamp(year=YEAR, month=m, day=int(rng.integers(1, 28)))
            ev.append(
                {
                    "event_id": f"EV{len(ev) + 1:04d}",
                    "isin": s.isin,
                    "type": "DIV" if s.asset == "equity" else "INT",
                    "pay_date": pay.date(),
                    "per_unit": round(s.rate if s.asset == "equity" else 100 * s.rate / 2, 4),
                }
            )
    ev = pd.DataFrame(ev)
    hold = []
    for a in acc.itertuples():
        for isin in rng.choice(sec["isin"].values, int(rng.integers(2, 7)), replace=False):
            asset = sec.set_index("isin").loc[isin, "asset"]
            qty = int(rng.lognormal(6.0, 1.1)) * (1 if asset == "equity" else 10)
            hold.append({"account_id": a.account_id, "isin": isin, "quantity": max(qty, 10)})
    return ev, pd.DataFrame(hold)


def legacy_rate(doc, a, sec_row, over):
    """What the legacy custody system withholds: trusts the form on file, nothing else."""
    us_source = sec_row.issuer_country == "US"
    if doc.form == "W-9":
        return (CFG["rates"]["backup_withholding"] if doc.legacy_backup_flag else 0.0), "backup"
    if not us_source:
        return 0.0, "none"
    if sec_row.asset != "equity":
        return 0.0, "ch3"  # portfolio interest
    if over:
        return CFG["rates"]["nra_statutory"], "ch3"
    if doc.form == "W-8BEN" and doc.treaty_country:
        return CFG["treaty_dividend_rates"].get(doc.treaty_country, 0.15), "ch3"  # non-treaty claims defaulted to 15%
    if doc.form == "W-8BEN-E" and doc.treaty_country:
        return CFG["treaty_dividend_rates"][doc.treaty_country], "ch3"
    return CFG["rates"]["nra_statutory"], "ch3"


def entitlements(acc, docs, sec, ev, hold, key):
    D = docs.set_index("account_id")
    A = acc.set_index("account_id")
    S = sec.set_index("isin")
    over = set(key.loc[key.issue == "over_withholding", "account_id"])
    m = ev.merge(hold, on="isin")
    rows = []
    for r in m.itertuples():
        s = S.loc[r.isin]
        gross = round(r.quantity * r.per_unit, 2)
        ftax = round(gross * CFG["foreign_dividend_wht"].get(s.issuer_country, 0.0), 2) if s.issuer_country != "US" else 0.0
        rate, kind = legacy_rate(D.loc[r.account_id], A.loc[r.account_id], s, r.account_id in over)
        rows.append(
            {
                "event_id": r.event_id,
                "account_id": r.account_id,
                "isin": r.isin,
                "pay_date": r.pay_date,
                "income_type": r.type,
                "quantity": r.quantity,
                "gross_usd": gross,
                "foreign_tax_usd": ftax,
                "booked_rate": rate,
                "booked_wht_usd": round(gross * rate, 2),
                "booked_regime": kind,
            }
        )
    return pd.DataFrame(rows)


def ledger(ent, rng):
    """Income ledger by event, as posted by custody accounting (gross and US tax withheld)."""
    led = ent.groupby(["event_id", "pay_date"]).agg(gross_usd=("gross_usd", "sum"), us_wht_usd=("booked_wht_usd", "sum")).reset_index()
    return led.round(2)


def drop_feed_rows(ent, ev, rng):
    """Planted ledger break: three entitlements of one coupon event never reach the tax reporting feed."""
    coupon = ev[(ev.type == "INT")].event_id.iloc[3]
    victims = ent[ent.event_id == coupon].sample(3, random_state=7).index
    return ent.drop(victims), coupon, ent.loc[victims, "account_id"].tolist()


def deposits(ent):
    """Deposits actually made (based on booked withholding), with one late 1042 deposit and one short 945 deposit."""
    from tir.payments import schedule

    rows = []
    for form, regime in [("1042", "ch3"), ("945", "backup")]:
        x = ent[ent.booked_regime == regime]
        sch = schedule(x.groupby("pay_date").booked_wht_usd.sum(), form)
        for r in sch.itertuples():
            if r.amount_due <= 0:
                continue
            paid, amt = r.due_date, r.amount_due
            rows.append({"form": form, "period_end": r.period_end, "paid_date": paid, "amount_usd": round(amt, 2)})
    dep = pd.DataFrame(rows)
    i = dep.index[(dep.form == "1042")][5]
    dep.loc[i, "paid_date"] = (pd.Timestamp(dep.loc[i, "paid_date"]) + pd.offsets.BDay(5)).date()
    j = dep.index[(dep.form == "945")][2]
    dep.loc[j, "amount_usd"] = round(dep.loc[j, "amount_usd"] - 150.0, 2)
    return dep


def balances(rng, acc, hold, sec):
    px = {r.isin: (rng.uniform(20, 300) if r.asset == "equity" else 100.0) for r in sec.itertuples()}
    asset = sec.set_index("isin")["asset"]
    h = hold.assign(value=[q * px[i] / (1 if asset[i] == "equity" else 100) for q, i in zip(hold.quantity, hold["isin"], strict=True)])
    b = h.groupby("account_id").value.sum().round(2).rename("year_end_balance_usd").reset_index()
    b["gross_proceeds_usd"] = (b.year_end_balance_usd * rng.choice([0, 0, 0, 0.1, 0.25], len(b))).round(2)
    return b


def main():
    rng = np.random.default_rng(CFG["seed"])
    DATA.mkdir(exist_ok=True)
    acc = accounts(rng)
    docs, cps, _ = documentation(rng, acc)
    acc, docs, cps, cures, key = plant(rng, acc, docs, cps)
    sec = securities(rng)
    ev, hold = events_and_entitlements(rng, acc, sec)
    ent = entitlements(acc, docs, sec, ev, hold, key)
    led = ledger(ent, rng)
    feed, coupon, victims = drop_feed_rows(ent, ev, rng)
    key = pd.concat([key, pd.DataFrame({"account_id": victims, "issue": "ledger_break"})], ignore_index=True)
    dep = deposits(ent)
    bal = balances(rng, acc, hold, sec)
    # FFI list snapshot (IRS published list): all GIINs on file except the planted unlisted ones
    giins = docs.loc[docs.giin.ne(""), "giin"]
    ffi_list = giins[~giins.str.endswith("999") & ~giins.str.contains(".XX.", regex=False)]
    for name, df in {
        "accounts": acc,
        "tax_forms": docs,
        "controlling_persons": cps,
        "cure_documents": cures,
        "securities": sec,
        "income_events": ev,
        "holdings": hold,
        "income_feed": feed,
        "income_ledger": led,
        "tax_deposits": dep,
        "account_balances": bal,
        "irs_ffi_list": ffi_list.to_frame("giin"),
    }.items():
        df.to_csv(DATA / f"{name}.csv", index=False)
    key.to_csv(DATA / "_answer_key.csv", index=False)
    pd.Series(PLANTED).rename("description").to_csv(DATA / "_planted_issues.csv", index_label="issue")
    return {"accounts": len(acc), "events": len(ev), "entitlements": len(feed), "coupon_break": coupon}


if __name__ == "__main__":
    print(main())
