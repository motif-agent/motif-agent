<p align="right"><b>English</b> · <a href="README.ko.md">한국어</a></p>

# Year-end tax deduction finder

**Try it:** [연말정산 공제 찾기](https://claude.ai/artifact/LvgHQ8N1pLjkkb7oHTVwZr) (the page is in Korean)

A phone-first page for Korean employees' year-end tax settlement (연말정산). It finds four deductions that are easy to miss (monthly rent, medical expenses, pension accounts and dependents) and works out how much tax each saves. The visitor uploads the Hometax simplified-data PDF or types the amounts. Each finding is a receipt that the release gate stamps released (`검증 통과`) or blocked (`송출 차단`). Everything runs in the browser with Python (Pyodide), and the PDF never leaves the device. The rules are those for tax year 2025.

## Who answers

- **Claude agent**: Claude decides on the visitor's own Claude account, using two page tools, `calculate` (arithmetic) and `dependent_tax_effect` (the tax saved by adding dependents). The first run asks the visitor's permission.
- **Rule engine (offline)**: a rule engine answers with no account and no network. The page switches to it when Claude is not available.

The PDF memo, which may hold a resident registration number, is never put in the prompt sent to Claude. The input shown in the Logs tab masks resident registration numbers too.

## What Tystio checks

The `find_deductions` agent submits each finding to the release gate on its own. Only a blocked finding is left out of the results and the total; the rest are released.

| Requires | Verifier | Blocks when |
|---|---|---|
| `tax.citation` | `statute-quote` | a quote is not word for word in the cited statute, or there is no citation |
| `tax.amount` | `recompute` | the amount differs by even one won from an independent recomputation with the statute figures |
| `tax.no_rrn` | `rrn-free` | what would be shown contains a resident registration number |

The verifiers never import the rule engine: they read the statute figures in `statutes.json` and the worker profile passed as evidence. The total uses only released findings, and falls back to the standard tax credit (₩130,000) when the rent and medical credits are smaller.

The Agent tab (`에이전트`) shows the declared structure in the Tystio agent viewer, and its run panel runs the agent in the page. The Logs tab (`로그`) lists each run's audit events.

## Demo switches

Sample: gross pay ₩48,000,000, existing income deductions ₩3,800,000, rent ₩6,000,000 (homeless householder), general medical ₩2,100,000, pension savings ₩3,000,000, dependents a parent aged 63 and a sibling aged 25.

| Switch | Result |
|---|---|
| none | rent ₩1,020,000, medical ₩99,000, pension ₩450,000 and one dependent ₩225,000, all released; ₩1,973,400 including local income tax |
| apply a 20% rent rate | only rent blocked, `amount_mismatch`; the other three released |
| cite a sentence the statute does not contain | only medical blocked, `quote_mismatch` |
| paste the PDF text with a resident number into a summary | only pension blocked, `rrn_exposed` |

The sibling aged 25 does not meet the age rule (20 or under, or 60 or over) and is not counted.

## Files

| File | What it holds |
|---|---|
| [`yearend.py`](yearend.py) | worker input, rule engine, Claude prompt, verifiers, agent and runtime |
| [`statutes.json`](statutes.json) | summaries and figures of the Income Tax Act, Articles 47, 50, 55, 59, 59-3 and 59-4, and the Restriction of Special Taxation Act, Article 95-2 |
| [`index.html`](index.html) | the page: form, PDF reading, receipts, Claude tools, Pyodide loader |
| [`../devtools.js`](../devtools.js) | the Agent and Logs tabs, shared with the flight example |

## Build and test

```bash
python scripts/build_browser_examples.py yearend
uv run pytest tests/project/test_project_browser_examples.py
```

The build writes the page's files for this release into `dist/browser/yearend/`. Pyodide 0.27.7 is served next to them under `pyodide/` and is not built. The test runs the rule engine path, every demo switch and the viewer run panel, and checks that the bundled Tystio source matches this checkout.

## Sources and limits

An information prototype, not tax filing or advice. The statute texts are summaries that have not yet been checked against the official text, and amendments for tax year 2026 are not included. Check with the employer's payroll staff or a tax professional before filing. `900101-1234567` in the sample is a fake number.
