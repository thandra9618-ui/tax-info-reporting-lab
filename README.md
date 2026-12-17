# FATCA / CRS Tax Information Reporting Lab

This lab runs the year-end tax information reporting for a securities custodian (fictional *Liffey Custody Services DAC*, Dublin). The custodian acts as a Qualified Intermediary for US withholding and as an Irish Reporting Financial Institution for FATCA and CRS.

Starting from 2,000 synthetic accounts and 24,529 dividend and coupon payments in tax year 2026, it:
- reviews every W-9, W-8BEN and W-8BEN-E (validity, expiry, US indicia and cures, TINs, GIINs, treaty claims);
- works out the withholding each payment needed (chapter 3, chapter 4 or backup) and compares it with what the custody system booked;
- produces Forms 1099-DIV, 1099-INT and 1042-S;
- reconciles Forms 1042 and 945 to the deposits made with the IRS;
- builds CRS and FATCA XML for Revenue;
- runs 12 controls into an exceptions register;
- produces an audit evidence pack.

```
make all     # generate -> review documentation -> withholding -> forms -> returns -> XML -> controls -> Excel + HTML
make test    # 26 tests, one per UAT case in docs/data_mapping.md, plus the Excel recalculation check
```

## Tax year 2026 results

| Area | Result |
|---|---|
| Documentation | 1,683 valid W-8s, 277 valid W-9s, **26 deficient W-9s** (missing or invalid TIN, open B-notice), **14 W-8s unreliable** because of uncured US indicia. 23 W-8BENs expired on 31 Dec 2025 and kept being used. 3 US-born holders with cure documents were correctly accepted. |
| Withholding | **$994,604 under-withheld** and $10,639 over-withheld, across 74 accounts. Biggest cause: expired W-8BENs still getting treaty rates and portfolio-interest exemption ($770k). Others: US-born holders with no cure (should be backup withholding at 24% with a 1099); W-9s without a TIN; B-notices not acted on; treaty rates for Singapore, Hong Kong, UAE and Brazil residents (no US treaty); unverified GIINs (chapter 4). |
| Forms | 2,767 Form 1042-S (1,673 recipients, $63.7m gross; income codes 06 and 01, exemption code 05 for portfolio interest), 279 1099-DIV, 212 1099-INT. Gross and tax tie to the withholding check. |
| Returns | Form 1042 balance due **$792,497**: under-withheld tax the agent must pay, 1042-S box 11. Form 945 balance due **$202,257**, including a $150 short deposit. Over-withholding is refunded before filing; $5,348 is moved from Form 1042 to Form 945 because it was booked under the wrong regime. |
| Deposits | Quarter-monthly 1042 rule ($2,000 → 3 US business days) and monthly 945 schedule: one deposit 4 business days late (Juneteenth fell in the gap), one deposit short. |
| Reconciliation | 58 income events, ledger vs tax reporting feed: **1 break, $48,348**. Coupon income for 3 accounts never reached the feed, so it would have been missing from every form. |
| CRS / FATCA | CRS XML: 1,173 accounts (120 passive NFEs with 171 controlling persons). FATCA XML: 286 US accounts (5 passive NFFEs with substantial US owners). Both valid against their schemas. Gaps: 7 individuals without a date of birth, 5 passive NFEs without controlling persons, 28 US accounts without a TIN. |
| Controls | 194 exceptions (128 high) across 10 of 12 controls. **All 91 planted issues that had an effect were found, with 0 false positives.** The 25-account audit sample (298 payments): 4 of 5 high-risk and 1 of 20 random accounts failed. |

## Excel pack (`outputs/tax_reporting_pack.xlsx`)

27,847 formulas, zero errors after a LibreOffice recalculation. Every headline figure matches the Python engine; return balances differ by under $1 because of per-payment rounding, shown in the pack.

| Sheet | What it does |
|---|---|
| Inputs | Backup, statutory and chapter 4 rates; treaty table; deposit thresholds; US federal holidays (named ranges) |
| Withholding_Check | 4,535 account × income lines. Status in the year (W-8 expiry), required rate (nested rules + treaty `VLOOKUP`), reporting form, required tax, difference, finding |
| Deposits | Quarter-monthly periods with running undeposited tax, due amount and due date (`WORKDAY` with holidays), business days late (`NETWORKDAYS`), short or late status |
| Reconciliation | Ledger vs feed by event; tie-out to the withholding check |
| Forms_1042S | Box-level 1042-S records; tie-outs for gross, tax (7a + 11) and missing exemption codes |
| Returns | Forms 1042 and 945: required tax, deposits, refunds, reclassification, balance due, cross-check to the engine |
| Exceptions / Controls | Register with a status dropdown. Control results are `COUNTIFS` on open items, so they turn PASS as items close |
| Audit_Sample | Sample re-performance with tester and reviewer sign-off fields |
| Deadlines | 1099 statements 16 Feb, 1042-S and 1042 15 Mar, 1099 e-file 31 Mar, FATCA/CRS to Revenue 30 Jun; days and business days remaining |

## Rules implemented

- **W-8 validity:** a W-8BEN / W-8BEN-E is valid until 31 Dec of the third year after signing. It needs a signature, a permanent residence address that is not a PO box or in-care-of address, and a foreign TIN. A treaty rate needs residence in a treaty country.
- **US indicia (FATCA / IGA Annex I):** US birthplace, US address, US phone, standing instructions, POA with a US address, in-care-of address as the only address. Each has a cure set (non-US passport, explanation). Uncured → presumed US person.
- **Presumption rules:** no reliable W-8 → an individual with US indicia is a US non-exempt recipient (24% backup, Form 1099); otherwise foreign (30%, no treaty, no portfolio-interest exemption).
- **Chapter 4:** an FFI's GIIN must match `XXXXXX.XXXXX.XX.XXX` and appear on the IRS FFI list, otherwise 30%.
- **Rates:** portfolio dividends at treaty rates (15% standard; JP and CN 10%; IN 25%); interest on US obligations at 0% under the portfolio-interest exemption; backup withholding at 24%.
- **Filing basis:** over-withholding is refunded before filing. Under-withholding is paid by the withholding agent (1042-S box 11), or is the payer's 945 liability.
- **CRS:** individuals and active NFEs resident outside IE and the US are reported (CRS102). Passive NFEs with reportable controlling persons are CRS101; otherwise CRS103. FIs are not reported. **FATCA:** specified US persons, presumed-US individuals, and passive NFFEs with US owners (FATCA102).

## How it works

| Module | Role |
|---|---|
| `config/rules.yaml` | Rates, treaty table, CRS jurisdictions, 1042-S codes, deadlines, indicia cures |
| `tir/generate.py` | Synthetic accounts, forms, cures, controlling persons, securities, events, booked withholding (legacy system logic), ledger, deposits, balances. Planted issues are in `data/_planted_issues.csv` |
| `tir/documentation.py` | Form review, indicia, cures, TIN / GIIN / treaty checks, status on each payment date |
| `tir/withholding.py` | Required treatment per payment, compared with the booked tax |
| `tir/forms.py` | 1099-DIV / 1099-INT / 1042-S records and the Forms 1042 and 945 summary |
| `tir/payments.py` | Deposit schedules (quarter-monthly / monthly, US business days) and deposit checks |
| `tir/xml_reports.py` | CRS and FATCA XML, validated with lxml against `xml/schemas/` |
| `tir/controls.py` | 12 controls, exceptions register, audit sample |
| `excel/`, `report/` | Excel pack with LibreOffice recalculation check; HTML summary |

Documents:
- [docs/operating_procedure.md](docs/operating_procedure.md): onboarding, monthly and year-end procedure, audit support, escalation.
- [docs/data_mapping.md](docs/data_mapping.md): static data → treatment → form boxes and XML elements, plus 12 UAT cases.

## Limitations

- All data is synthetic and the institution is fictional. This is not tax advice.
- The XSDs in `xml/schemas/` are simplified versions written for this repo. They follow the OECD CRS v2.0 and FATCA v2.0 element structures but are not the official schemas. Validate against the official XSDs and Revenue's ROS requirements before any submission.
- 1042-S chapter 4 recipient status codes and any new 2026 codes for reduced treaty rates are configuration items, to be mapped from the final IRS instructions.
- Out of scope: Form 1099-B / gross-proceeds withholding, section 871(m), W-8IMY pooled reporting, IRS FIRE / IRIS electronic file formats.
