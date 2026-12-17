import pandas as pd
import pytest
from lxml import etree

from tir import documentation, xml_reports
from tir.config import OUT
from tir.payments import qm_period_end, schedule


def test_quarter_monthly_periods():
    assert qm_period_end(pd.Timestamp("2026-06-03")) == pd.Timestamp("2026-06-07")
    assert qm_period_end(pd.Timestamp("2026-02-23")) == pd.Timestamp("2026-02-28")


def test_uat9_deposit_due_three_us_business_days():
    s = schedule(pd.Series({pd.Timestamp("2026-06-05"): 2500.0}), "1042").set_index("period_end")
    assert str(s.loc[pd.Timestamp("2026-06-07").date(), "due_date"]) == "2026-06-10"
    s = schedule(pd.Series({pd.Timestamp("2026-12-20"): 5000.0}), "1042").set_index("period_end")
    assert str(s.loc[pd.Timestamp("2026-12-22").date(), "due_date"]) == "2026-12-28"  # 25 Dec excluded
    s = schedule(pd.Series({pd.Timestamp("2026-03-10"): 500.0}), "1042").set_index("period_end")
    assert str(s.loc[pd.Timestamp("2026-03-31").date(), "due_date"]) == "2026-04-15"  # monthly rule


def test_1042s_ties_and_codes(analysis, x):
    s = pd.read_csv(OUT / "form_1042s.csv", keep_default_na=False, dtype={"box3a_ch3_exemption": str, "income_code": str})
    r = x[x.reporting == "1042-S"]
    assert s.box2_gross.sum() == pytest.approx(r.gross_usd.sum(), abs=0.05)
    assert (s.box7a_withheld + s.box11_paid_by_agent).sum() == pytest.approx(r.req_wht_usd.sum(), abs=1)
    zero = s[(s.box3_chapter.astype(str) == "3") & (s.box3b_ch3_rate == 0)]
    assert (zero.box3a_ch3_exemption != "").all()
    assert set(s.income_code) == {"01", "06"}


def test_1099_threshold(analysis):
    d = pd.read_csv(OUT / "form_1099_div.csv")
    assert ((d.box1a_ordinary >= 10) | (d.box4_fed_withheld > 0)).all()


def test_return_balances(analysis):
    r = analysis["returns"]
    assert r["1042"]["balance_due_usd"] == pytest.approx(r["1042"]["paid_by_agent_usd"], abs=0.05)
    assert r["945"]["balance_due_usd"] == pytest.approx(r["945"]["paid_by_agent_usd"] + 150, abs=0.05)


def test_xml_valid_and_populations(analysis):
    assert analysis["xml"]["crs"]["schema_errors"] == [] and analysis["xml"]["fatca"]["schema_errors"] == []
    xml = (OUT / "xml" / "CRS_IE_2026.xml").read_bytes()
    root = etree.fromstring(xml)
    ns = {"c": "urn:oecd:ties:crs:v2"}
    cps = root.xpath("//c:AccountReport[c:AccountHolder/c:AcctHolderType='CRS101']/c:ControllingPerson", namespaces=ns)
    assert len(cps) == analysis["xml"]["crs"]["controlling_persons"]
    assert not root.xpath("//c:ResCountryCode[.='US']/ancestor::c:AccountHolder", namespaces=ns)


def test_uat12_malformed_xml_rejected(analysis):
    root = etree.fromstring((OUT / "xml" / "CRS_IE_2026.xml").read_bytes())
    ns = "{urn:oecd:ties:crs:v2}"
    bal = root.find(f".//{ns}AccountReport/{ns}AccountBalance")
    bal.getparent().remove(bal)
    assert xml_reports.validate(etree.tostring(root), "crs_simplified.xsd")


def test_presumed_us_reported_under_fatca(analysis, key):
    rv = documentation.review()
    pop, _ = xml_reports.fatca_population(rv)
    born = key.loc[key.issue == "uncured_us_birthplace", "account_id"]
    assert set(born) <= set(pop.account_id)
