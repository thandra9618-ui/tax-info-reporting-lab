# Operating procedure: tax information reporting (FATCA, CRS, Forms 1099 and 1042-S)

**Scope:** securities accounts at Liffey Custody Services DAC (fictional), a Qualified Intermediary with primary chapter 3 and 4 withholding and Form 1099 responsibility, and an Irish Reporting Financial Institution.
**Owner:** Tax Operations. **Review:** annually and after any IRS, OECD or Revenue change.

## 1. Onboarding and documentation (ongoing)

1. Obtain a tax form before the first income payment:
   - W-9 for US persons;
   - W-8BEN for foreign individuals;
   - W-8BEN-E for foreign entities;
   - W-8IMY or W-8ECI where relevant;
   - a CRS self-certification for every new account.
2. Validate the form (`tir/documentation.py`, controls C01 to C05):
   - **W-9:** name matches the account, TIN present and in SSN or EIN format, certification signed, no open B-notice. If the TIN is missing or invalid, start 24% backup withholding the same day.
   - **W-8BEN / W-8BEN-E:** signed and dated; permanent residence address is not a PO box or in-care-of address; a foreign TIN is present. Record the expiry date: 31 December of the third year after signing.
   - **Treaty claims:** the claimed country must be the country of residence and have a US income tax treaty. Otherwise withhold at 30%.
   - **Entities claiming FFI status:** the GIIN format must be valid and the GIIN must appear on the latest IRS FFI list. Otherwise apply chapter 4 withholding.
   - **Passive NFEs:** record controlling persons (CRS) and substantial US owners (FATCA).
3. Check for US indicia: US birthplace, US residence or mailing address, US phone with no non-US phone, standing instructions to a US account, POA or signatory with a US address, in-care-of address as the only address.
   - If any indicium is present, request the cure documents listed in `config/rules.yaml`.
   - Until they arrive, treat the account as a US person (backup withholding, Form 1099, FATCA reportable).
4. Record everything in the static data. The withholding engine reads only static data, never the paper form.

## 2. Monthly

| Step | Control | Evidence |
|---|---|---|
| Run the withholding check: rate supported by documentation vs rate booked, per payment | C06 | `withholding_by_payment.csv`, Excel *Withholding_Check* |
| Under-withholding: charge to the withholding agent's liability, fix static data, record in the register | C06 | Exceptions register |
| Over-withholding: refund the customer (reimbursement or set-off) before filing | C06 | Refund log |
| Reconcile the income ledger to the tax reporting feed by event (income and tax) | C07, C08 | *Reconciliation* sheet |
| Check deposits: quarter-monthly for Form 1042 ($2,000 → 3 US business days), monthly for Form 945 | C09 | *Deposits* sheet |
| Chase forms expiring within 90 days | C01 | Expiry report |

## 3. Year-end (January to March)

1. Freeze the reporting population on the run date. Re-run documentation review, withholding, forms and controls (`make all`).
2. All high-severity exceptions must be closed, or approved by the Head of Tax with a documented reason.
3. **Tie-outs that must show "TIES":**
   - gross income on 1042-S = 1042-S population in the withholding check;
   - 1042-S tax (box 7a + box 11) = required tax;
   - feed income = ledger income.
4. **Forms:**
   - 1099-DIV and 1099-INT: $10 threshold, or any backup withholding.
   - 1042-S: one per recipient per income code, chapter and rate; every 0% chapter 3 rate carries an exemption code.
   - Map chapter 4 status codes and any new codes from the final IRS instructions for the year.
5. **Returns:** Form 1042 and Form 945 balance due = required tax − (deposits − refunds ± reclassification between regimes). Pay the balance with the return.
6. **Deadlines (tax year 2026):** 1099 recipient statements 16 Feb; 1042-S and Form 1042 15 Mar; 1099 e-file 31 Mar; FATCA and CRS to Revenue 30 Jun.

## 4. FATCA and CRS return to Revenue (by 30 June)

1. Build the XML (`tir/xml_reports.py`) and validate it against the official OECD CRS and FATCA XSDs and Revenue's ROS requirements. The repo's simplified schemas are a pre-check only.
2. Gaps to clear first: CRS individuals without a date of birth or TIN, passive NFEs without controlling persons, and FATCA accounts without a US TIN (solicit annually and record the solicitation).
3. File as test data (OECD11 / FATCA11) first, then production (OECD1 / FATCA1). Corrections use OECD2 / FATCA2 with the original DocRefId.

## 5. Audit support

- **Evidence pack:** this procedure, the exceptions register with status history, the Excel pack (*Withholding_Check*, *Deposits*, *Reconciliation*, *Forms_1042S*, *Returns*), XML validation output, and the sample test (*Audit_Sample*) signed by the tester and reviewer.
- **Sample design:** 20 accounts at random plus 5 from the high-risk stratum (forms not valid). Every payment in the year is re-performed.
- **IRS or Revenue queries:** answer from the run outputs for the year. Never re-run a closed year without version control.

## 6. Escalation

- Under-withholding over $10,000 on one account, a late or short deposit, or a reconciliation break not cleared in 5 business days: escalate to the Head of Tax Operations the same day.
- Systemic causes (for example, the custody system ignoring W-8 expiry): raise a technology change request, with the requirements and test cases in `docs/data_mapping.md`.
