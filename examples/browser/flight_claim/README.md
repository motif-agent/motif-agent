<p align="right"><b>English</b> · <a href="README.ko.md">한국어</a></p>

# Flight delay compensation

**Try it:** [Flight delay compensation](https://claude.ai/artifact/ReFBBVJLxV1iggpmSYH5mZ)

A phone-first page that checks whether a delayed, cancelled or overbooked flight is owed fixed compensation under EU261 or UK261, works out the amount from the great circle distance, and writes a claim letter. The answer appears as a boarding pass that the release gate stamps VERIFIED or BLOCKED. Everything runs in the browser with Python (Pyodide).

## Who answers

- **Claude agent**: Claude answers on the visitor's own Claude account, using two page tools, `lookup_airport` and `great_circle_km`. The first run asks the visitor's permission.
- **Rules (offline)**: a rule engine answers with no account and no network. The page switches to it when Claude is not available.

Either way, Tystio does not trust the answer. It recomputes it from the regulation data and shows only what passes.

## What Tystio checks

| Agent | Requires | Verifier | Blocks when |
|---|---|---|---|
| `flight_claim` | `claim.citation` | `regulation-quote` | a quote is not word for word in the cited article, or there is no citation |
| `flight_claim` | `claim.amount` | `recompute` | the regulation, the distance (±1 km) or the amount differs from an independent recomputation |
| `claim_letter` | `letter.consistent` | `letter-matches-claim` | the letter asks for another amount than the released claim |

The letter agent only runs after the claim is released, and the released claim is its evidence. The verifiers never import the rule engine: they read the article parameters in `rules.json` and the airport coordinates passed as evidence.

The **Agent** tab shows the declared structure in the Tystio agent viewer, and its run panel runs an agent in the page. The **Logs** tab lists each run's audit events: blocks, authorised model calls, each verifier's verdict and receipt, and the release decision.

## Demo switches

| Switch | Result |
|---|---|
| none (sample: DUB → ATH, EU airline, 3 h 40 min late) | claim VERIFIED, EU261, 2,876 km, €400; letter VERIFIED |
| Always claim the top amount | claim BLOCKED, `amount_mismatch` (€600 claimed, €400 recomputed) |
| Quote a sentence the regulation does not contain | claim BLOCKED, `quote_mismatch` |
| Put a higher amount in the letter | claim VERIFIED, letter BLOCKED, `letter_amount` |

## Files

| File | What it holds |
|---|---|
| [`flight.py`](flight.py) | trip input, rule engine, Claude prompts, verifiers, agents and runtime |
| [`rules.json`](rules.json) | article texts and the parameters the verifiers recompute from |
| [`airports.json`](airports.json) | IATA code, name, city, country and coordinates for each airport |
| [`index.html`](index.html) | the page: form, boarding pass, Claude tools, Pyodide loader |
| [`../devtools.js`](../devtools.js) | the Agent and Logs tabs, shared with the year-end example |

## Build and test

```bash
python scripts/build_browser_examples.py flight_claim
uv run pytest tests/project/test_project_browser_examples.py
```

The build writes the page's files for this release into `dist/browser/flight_claim/`. Pyodide 0.27.7 is served next to them under `pyodide/` and is not built. The test runs the rule engine path, every demo switch and the viewer run panel, and checks that the bundled Tystio source matches this checkout.

## Sources and limits

A prototype, not legal advice. The airline does not have to pay if it proves extraordinary circumstances, and a passenger can claim only once per flight. Regulation text is quoted from [legislation.gov.uk](https://www.legislation.gov.uk/eur/2004/261/contents); the EU rule on long delays (Sturgeon) is summarised. EEA countries and Switzerland are treated as EU. Airports come from [OurAirports](https://ourairports.com/data/). The sample passenger, flight `ZZ 2610` and booking reference are made up.
