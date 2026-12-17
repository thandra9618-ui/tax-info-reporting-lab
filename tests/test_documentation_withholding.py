import pandas as pd

from tir import documentation as dc


def accounts_with(key, issue):
    return list(key.loc[key.issue == issue, "account_id"])


def test_w8_validity_period():
    assert dc.w8_valid_until("2022-05-10") == pd.Timestamp("2025-12-31")
    assert dc.w8_valid_until("2023-01-01") == pd.Timestamp("2026-12-31")


def test_giin_format():
    assert dc.GIIN.match("98Q96B.00000.LE.250")
    assert not dc.GIIN.match("98Q96B.00000.XX.250") and not dc.GIIN.match("98Q96B.0000.LE.250")


def test_uat1_expired_w8_presumed_foreign_30pct(x, key):
    a = x[x.account_id.isin(accounts_with(key, "expired_w8ben")) & (x.issuer_country == "US")]
    assert (a.req_rate == 0.30).all() and (a.reporting == "1042-S").all()
    assert (a.basis == "presumed foreign: W-8 expired").all()


def test_uat2_uncured_birthplace_presumed_us(x, key, rv):
    a = x[x.account_id.isin(accounts_with(key, "uncured_us_birthplace"))]
    assert (a.req_rate == 0.24).all() and (a.reporting == "1099").all()


def test_uat3_cured_birthplace_accepted(rv):
    cured = rv[rv.indicia.str.contains("us_birthplace") & (rv.uncured == "")]
    assert len(cured) == 3 and (cured.doc_status == "W-8 valid").all()


def test_uat4_w9_without_tin_backup(x, key):
    a = x[x.account_id.isin(accounts_with(key, "w9_missing_tin"))]
    assert (a.req_rate == 0.24).all()


def test_uat5_non_treaty_country_30pct(x, key):
    a = x[x.account_id.isin(accounts_with(key, "non_treaty_claim")) & (x.income_type == "DIV") & (x.issuer_country == "US")]
    assert len(a) > 0 and (a.req_rate == 0.30).all()


def test_uat6_unverified_giin_chapter4(x, key):
    a = x[x.account_id.isin(accounts_with(key, "invalid_giin")) & (x.issuer_country == "US")]
    assert (a.chapter.astype(str) == "4").all() and (a.req_rate == 0.30).all()


def test_uat7_portfolio_interest(x):
    a = x[(x.basis == "portfolio interest")]
    assert len(a) > 1000 and (a.req_rate == 0).all() and (a.ch3_exemption.astype(str).str.zfill(2) == "05").all()


def test_uat8_foreign_dividend_to_us_person(x):
    a = x[(x.reporting == "1099") & (x.issuer_country != "US") & (x.income_type == "DIV")]
    b = a[a.basis == "US person, valid W-9"]
    assert len(b) > 0 and (b.req_rate == 0).all() and (b.foreign_tax_usd >= 0).all()


def test_every_planted_issue_found_and_no_false_positives(analysis):
    ak = analysis["answer_key"]
    assert ak["found"] == ak["with_effect"] and ak["false_positives"] == 0


def test_treaty_rates(x):
    t = x[x.basis.str.startswith("treaty rate")]
    assert set(t[t.basis == "treaty rate IN"].req_rate) == {0.25}
    assert set(t[t.basis == "treaty rate JP"].req_rate) == {0.10}
