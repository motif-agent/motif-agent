# Roadmap

This is the intended direction, not a promise of dates. Feedback from users can reorder it; the issue tracker has the current detail.

| Version | Focus | Main work |
|---|---|---|
| 0.4.0 | Reliability and a base for outside use | Known defects fixed, state ownership cleaned up, public API reviewed, documentation and contributor setup |
| 0.4.x | First user feedback | Installation, error messages, compatibility and regression fixes |
| 0.5.0 | Extensibility | Documented extension contracts (verifier, policy, adapter, audit sink, effect journal, guardrail, observer), contract tests that extension authors can run |
| 0.6.0 | Interoperability | More agent frameworks connected, each with supported versions, a runnable example and tests |
| 0.7.0 | Operations | Performance, observability, recovery and long-running runs |
| 0.8.0 | Ecosystem | Community packs and the tooling to publish and check them |
| 0.9.0 | Stabilization | Public contracts frozen, migrations verified |
| 1.0.0 | Long-term stability | A stable public API with a compatibility guarantee |

## Open evaluations

These were evaluated and deliberately left undecided. Each is reopened when its trigger appears.

| Topic | Current state | Reopen when |
|---|---|---|
| Phone numbers in the `kr`, `us`, `cn` and `jp` packs via `phonenumberslite` | Each pack validates with its own numbering-plan tables. Validating 3,000 random numbers per country agreed with `phonenumberslite` 9.0.45 for 90.5% (KR) to 97.1% (JP); each difference has to be settled from the numbering plan first. A move would first align the packs' public functions to `validate`, `parse` and `format(international=...)`, then add a differential test, then move only countries with few intended differences. | There are more than six country packs, or a pack misses a numbering-plan change. |
| Model-based PII detection with Presidio | `pii.mask` finds PII with patterns and the Luhn check. Presidio pulls in spaCy, numpy and pydantic plus a separate language model, is English-first, and its model output must be pinned to fit the audit and replay contract. It would come as an optional extra behind a detector interface that does not exist yet. | A use case needs unstructured PII such as names or addresses. |
| Single-module layout for small standard blocks | `template`, `clarify`, `ranking` and `normalize` keep the `__init__.py`, `block.py`, `service.py` layout although each is under 100 lines. Merging them removes paths such as `blocks.template.service` that tests and users import. | The public API review decides whether `service` modules are public. If they are not, topics under 300 lines become one module. |

## Not planned

Tystio mediates, verifies, releases, audits and recovers agent work. These stay out of the core; use an existing framework and connect it to Tystio instead:

- general agent orchestration or a workflow engine
- hosting or providing language models
- a vector database or large-scale data processing
- a general document editor
- complete industry applications
