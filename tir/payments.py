"""Payments to the IRS: deposit schedules for Form 1042 (chapter 3/4 tax) and Form 945 (backup withholding).

Form 1042 (Treas. Reg. 1.6302-2): if undeposited tax is $2,000 or more at the end of a quarter-monthly period
(7th, 15th, 22nd, last day of the month), deposit within 3 US business days; if $200-$1,999 at month end, deposit by the
15th of the next month; under $200 at year end, pay with the return (15 March).
Form 945: modelled as a monthly depositor (deposit by the 15th of the following month).
"""

import pandas as pd
from pandas.tseries.holiday import USFederalHolidayCalendar
from pandas.tseries.offsets import CustomBusinessDay

from tir.config import YEAR

USBD = CustomBusinessDay(calendar=USFederalHolidayCalendar())


def qm_period_end(d: pd.Timestamp) -> pd.Timestamp:
    for day in (7, 15, 22):
        if d.day <= day:
            return d.replace(day=day)
    return d + pd.offsets.MonthEnd(0)


def schedule(withheld_by_date: pd.Series, form: str) -> pd.DataFrame:
    """Deposits required for a series of tax withheld by payment date."""
    w = withheld_by_date.copy()
    w.index = pd.to_datetime(w.index)
    rows = []
    if form == "945":
        by_m = w.groupby(w.index.to_period("M")).sum()
        for m, amt in by_m.items():
            end = m.to_timestamp(how="end").normalize()
            due = (pd.Timestamp(year=end.year, month=end.month, day=1) + pd.DateOffset(months=1)).replace(day=15)
            rows.append({"period_end": end.date(), "liability": amt, "amount_due": amt, "due_date": due.date(), "rule": "monthly (945)"})
        return pd.DataFrame(rows)
    by_qm = w.groupby(w.index.map(qm_period_end)).sum()
    periods = sorted({qm_period_end(d) for d in pd.date_range(f"{YEAR}-01-01", f"{YEAR}-12-31")})
    undeposited = 0.0
    for pe in periods:
        liab = float(by_qm.get(pe, 0.0))
        undeposited += liab
        due, rule, amount = None, "", 0.0
        month_end = pe == pe + pd.offsets.MonthEnd(0)
        if undeposited >= 2000:
            due, rule, amount = pe + 3 * USBD, "quarter-monthly: 3 business days", undeposited
        elif month_end and undeposited >= 200:
            due, rule, amount = (pe + pd.Timedelta(days=1)).replace(day=15), "monthly: 15th of next month", undeposited
        elif month_end and pe.month == 12:
            due, rule, amount = pd.Timestamp(f"{YEAR + 1}-03-15"), "annual: with Form 1042", undeposited
        if amount:
            undeposited = 0.0
        rows.append(
            {
                "period_end": pe.date(),
                "liability": round(liab, 2),
                "amount_due": round(amount, 2),
                "due_date": due.date() if due is not None else None,
                "rule": rule,
            }
        )
    return pd.DataFrame(rows)


def check_deposits(required: pd.DataFrame, made: pd.DataFrame, form: str) -> pd.DataFrame:
    """Match each required deposit to the deposit made for the same period: on time and in full?"""
    req = required[required.amount_due > 0].copy()
    m = made[made.form == form].copy()
    req["period_end"] = req.period_end.astype(str)
    m["period_end"] = m.period_end.astype(str)
    x = req.merge(m, on="period_end", how="left")
    x["days_late"] = [
        (len(pd.bdate_range(d, p, freq=USBD)) - 1) if isinstance(p, str) and p > str(d) else 0
        for d, p in zip(x.due_date.astype(str), x.paid_date.astype(str), strict=True)
    ]
    x["shortfall_usd"] = (x.amount_due - x.amount_usd.fillna(0)).round(2)
    x["status"] = "OK"
    x.loc[x.days_late > 0, "status"] = "LATE"
    x.loc[x.shortfall_usd > 0.01, "status"] = "SHORT"
    x.loc[x.paid_date.isna(), "status"] = "MISSING"
    x["form"] = form
    return x[["form", "period_end", "liability", "amount_due", "due_date", "rule", "paid_date", "amount_usd", "days_late", "shortfall_usd", "status"]]
