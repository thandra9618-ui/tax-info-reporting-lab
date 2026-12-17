# Data mapping and test cases (technology projects, from the tax side)

## Static data → tax treatment

| Source field | Used for | Rule |
|---|---|---|
| `tax_forms.form` | Chapter 3 / backup regime | W-9 → US person; W-8BEN / W-8BEN-E → foreign; none → presumption rules |
| `tax_forms.signed` | W-8 expiry | valid to 31 Dec of signed year + 3 |
| `tax_forms.us_tin`, `b_notice`, `exempt_payee_code` | Backup withholding, 1099 | missing / invalid TIN or open B-notice → 24%; exempt payee → no 1099 |
| `tax_forms.treaty_country` + `perm_country` | Treaty rate | must match and be in the treaty table |
| `tax_forms.ch4_status`, `giin` | Chapter 4 | FFI → GIIN regex + IRS FFI list |
| `accounts.birth_country`, `mail_country`, `phone`, flags | US indicia | each needs a cure (`config/rules.yaml`) |
| `securities.issuer_country`, `asset` | Source and income code | US equity → 06; US bond / Treasury → 01, portfolio interest 0% (exemption 05) |
| `controlling_persons` | CRS101 / FATCA102 | reportable CP residence; US CP = substantial US owner |

## Tax treatment → form boxes

| Output | Field | Source |
|---|---|---|
| 1099-DIV | 1a / 1b / 4 / 7 / 8 | Σ dividends / Σ qualified / backup withheld / foreign tax / country (if foreign tax) |
| 1099-INT | 1 / 3 / 4 | corporate interest / Treasury interest / backup withheld |
| 1042-S | 1, 2, 3, 3a, 3b, 4a, 4b | income code, gross, chapter, exemption, rate (4a = 15 when chapter 3) |
| 1042-S | 7a, 10, 11 | tax withheld (after refunds), total credit, tax paid by the withholding agent |
| 1042-S | 13a, 13b, 13j, 13m, 13o, 13p | name, country, chapter 3 status (16 individual, 15 corporation), FTIN, account, DOB |
| CRS XML | AccountHolder, ControllingPerson, AccountBalance, Payment CRS501-503 | accounts, CPs, year-end balance, dividends / interest / gross proceeds |
| FATCA XML | AccountHolder, SubstantialOwner, Payment FATCA501-502 | US accounts, US CPs, income |

## UAT test cases (each automated in `tests/`)

| # | Scenario | Expected |
|---|---|---|
| 1 | W-8BEN signed 2022, US dividend paid 2026 | 30%, presumed foreign; treaty and portfolio-interest exemption lost |
| 2 | W-8BEN with US birthplace, no cure | 24% backup, Form 1099, FATCA reportable |
| 3 | Same, with non-US passport and explanation on file | treaty rate, 1042-S |
| 4 | W-9 without TIN | 24% backup |
| 5 | Treaty claimed by a Singapore resident | 30% |
| 6 | W-8BEN-E participating FFI, GIIN not on FFI list | chapter 4, 30% |
| 7 | Valid W-8BEN, US corporate bond coupon | 0%, income code 01, exemption code 05 |
| 8 | Non-US dividend to a US person | no US withholding, on 1099-DIV with foreign tax in box 7 |
| 9 | $2,000 undeposited at a quarter-monthly period end | deposit due 3 US business days later (holidays excluded) |
| 10 | Ledger event with entitlements missing from the feed | reconciliation break equal to the missing income |
| 11 | Passive NFE with a UK controlling person, IE resident | CRS101 with ControllingPerson |
| 12 | Malformed XML (missing AccountBalance) | schema validation fails |
