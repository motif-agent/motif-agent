# Governance

Tystio is maintained by a small group and decides in the open: every decision that changes what users or extension authors rely on is made in a public issue or pull request.

## Roles

| Role | Who | Can |
|---|---|---|
| Maintainer | members of the [tystio-agent](https://github.com/tystio-agent) organization with write access | merge pull requests, triage issues, cut releases, decide proposals |
| Contributor | anyone who opens an issue or pull request | propose changes, review, vote with reactions |

A contributor who has landed several substantial pull requests and reviews others' work can be invited as a maintainer by the existing maintainers.

## How changes are accepted

- Every change goes through a pull request with green CI. Maintainers do not push to `main` directly.
- A pull request needs one maintainer approval. A maintainer's own pull request needs another maintainer's approval when one is available; while there is a single maintainer, it may merge its own pull request once CI passes. A pull request that changes `tests/project/public_surface.json`, a stored format or a security check stays open for at least 48 hours before that merge, so others can comment.
- Changes listed under "Changes that need discussion first" in [CONTRIBUTING.md](CONTRIBUTING.md) start as a `proposal` issue. A proposal is accepted when a maintainer labels it `accepted` after the discussion; the reasons go in the issue, and lasting structural decisions also go in an [ADR](docs/adr/README.md).

## What belongs in the core

A feature is added to the core only when every answer below is yes; otherwise it belongs in a pack, a bridge or a separate package:

1. It serves execution control, verification, release, audit, recovery or the policy those need.
2. More than one domain, language or country needs it.
3. It cannot be built well outside the core with the public and extension APIs.
4. It adds no required dependency.
5. It can be tested and documented as a contract.

## Public API and deprecation

The tiers, the version rules and the conditions for 1.0 are in [API stability](https://motif-agent.github.io/motif-agent/#stability).

- Public names are those in each module's `__all__`; `tests/project/public_surface.json` records them. Changing that file is an API change and is called out in the pull request.
- While Tystio is 0.x, a minor release (0.4 → 0.5) may break the public API; every break is listed in [CHANGELOG.md](CHANGELOG.md) with what to use instead. A patch release (0.4.0 → 0.4.1) does not break it.
- Where a replacement exists, the old name keeps working for at least one minor release and emits a `DeprecationWarning` that names the replacement and the release that removes it. This applies from 0.5.0; 0.4.0 moved and removed names without a warning period, and its CHANGELOG lists where each one went.

## Dependencies and licenses

- The core has no required dependencies and keeps it that way. An optional dependency belongs to one extra and is imported only by the code that needs it.
- Every dependency an extra installs must be under a license in the allow list checked by `scripts/test_pack.py` (MIT, BSD, Apache-2.0, ISC, MPL-2.0, PSF-2.0 and similar).
- Contributions are accepted under the project's [Apache-2.0 license](LICENSE).

## Releases

A maintainer tags a release from a `main` commit whose CI is green. The publish workflow builds and uploads it only for a tag on `main`.

## Continuity

The repositories, the PyPI projects and the documentation site belong to the `tystio-agent` organization, not to a person. If no maintainer responds to issues or pull requests for six months, contributors may open an issue asking the organization owners to add new maintainers.
