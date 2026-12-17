# API stability

Every module under `motif.agent` belongs to one tier. The tier says who may depend on it and how a change to it is released. `src/motif/agent/_surface.py` assigns the tiers, and `tests/project/test_project_public_surface.py` fixes the names and parameters of every Public and Extension module in `tests/project/public_surface.json`; the pack API is fixed the same way in `packs/_shared/tests/public_surface.json`.

| Tier | What it is | Who depends on it | How it changes in 0.x |
|---|---|---|---|
| Public | `motif.agent.app`, `motif.agent.sdk`, the standard blocks (`motif.agent.blocks.*`), contracts, recipes, the SDK bridges and the listed `ext` storage, audit, trust and integration modules | applications | only in a minor release, listed in CHANGELOG.md with what to use instead |
| Extension | the protocols an outside implementation is written against: effect journals, audit events, principals and directories, policy bundles and holders, signing, clocks, bridge transports and rule sets | journals, audit sinks, directories, transports and verifiers written outside this repository | only in a minor release, listed in CHANGELOG.md; a new required method is a breaking change |
| Experimental | a Public feature that emits `ExperimentalWarning` when used: today `JournaledBackend`, which also refuses to start under `MOTIF_ENV=production` unless `allow_experimental=True` | early adopters who accept change | may change in any minor release; the warning names the feature |
| Internal | every other module, and any name or parameter that starts with `_`, such as the `Runtime` constructor's `_parts` | nothing outside this repository | may change in any release, including a patch |
| Deprecated | a Public or Extension name that still works and emits `DeprecationWarning` naming its replacement and the release that removes it | existing callers, until they move | removed no earlier than the next minor release |

Only names in a module's `__all__` are part of its tier. A package's top-level import (`from motif.agent.sdk import Runtime`) is the stable path; a deeper path to the same object can move.

## Versions

Motif follows [semantic versioning](https://semver.org) with the 0.x rules:

- **Patch** (0.4.0 → 0.4.1): fixes only. No Public or Extension name, parameter or default changes, except to close a security issue.
- **Minor** (0.4 → 0.5): may break Public and Extension APIs. Every break is listed under "호환되지 않는 변경" (breaking changes) in [CHANGELOG.md](../CHANGELOG.md), with the replacement.
- Stored formats (the audit log, effect journal records, policy state logs, recordings) are read by the next minor release, or the release says how to migrate them.

## Deprecation

1. The old name keeps working and emits `DeprecationWarning` with the replacement and the version that removes it.
2. CHANGELOG.md lists the deprecation in the release that adds it.
3. The name is removed no earlier than the next minor release, and the removal is listed again.

A change that cannot keep the old behavior, such as a security fix, skips the warning and says so in CHANGELOG.md.

These steps apply from 0.5.0. 0.4.0 moved and removed names without a warning period; its CHANGELOG lists where each one went.

## Before 1.0

1.0 fixes the Public and Extension tiers for the whole 1.x series. It needs:

- no Experimental feature left in the Public tier, or the feature moved out of it
- every Extension protocol with a contract test that an outside implementation can run
- a full minor release with no breaking change to the Public tier
- stored formats readable across that release
