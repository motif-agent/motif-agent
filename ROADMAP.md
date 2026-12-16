# Roadmap

This is the intended direction, not a promise of dates. Feedback from users can reorder it; the issue tracker has the current detail.

| Version | Focus | Main work |
|---|---|---|
| 0.4.0 | Reliability and a base for outside use | Known defects fixed, state ownership cleaned up, public API reviewed, documentation and contributor setup |
| 0.4.x | First user feedback | Installation, error messages, compatibility and regression fixes |
| 0.5.0 | Extensibility | Documented extension contracts (verifier, policy, adapter, audit sink, effect journal, guardrail, observer), contract tests that extension authors can run, packs built as separate packages |
| 0.6.0 | Interoperability | More agent frameworks connected, each with supported versions, a runnable example and tests |
| 0.7.0 | Operations | Performance, observability, recovery and long-running runs |
| 0.8.0 | Ecosystem | Community packs and the tooling to publish and check them |
| 0.9.0 | Stabilization | Public contracts frozen, migrations verified |
| 1.0.0 | Long-term stability | A stable public API with a compatibility guarantee |

## Not planned

Motif mediates, verifies, releases, audits and recovers agent work. These stay out of the core; use an existing framework and connect it to Motif instead:

- general agent orchestration or a workflow engine
- hosting or providing language models
- a vector database or large-scale data processing
- a general document editor
- complete industry applications
