# Contributing to Motif

Thank you for helping. This page gets you from a fresh clone to an open pull request. The full rule book for the core and the packs is [CONTRIBUTING.ko.md](CONTRIBUTING.ko.md) (Korean); every rule marked **[CI]** there is checked automatically, so a green `make quality` already means you follow most of it.

By taking part you agree to the [Code of Conduct](CODE_OF_CONDUCT.md). Report vulnerabilities privately as described in [SECURITY.md](SECURITY.md), never in an issue.

## Set up

You need Python 3.12 or later, [uv](https://docs.astral.sh/uv/) and `make`. Linux and macOS are tested.

```bash
git clone https://github.com/motif-agent/motif-agent.git
cd motif-agent
make setup
make quality
```

`make setup` (`uv sync --frozen`) installs the locked development environment, including every optional dependency the tests use. `make quality` runs lint, the type checker and the whole test suite; it passes on `main`.

## Run only what you changed

| You want to | Run |
|---|---|
| one test file | `uv run pytest tests/sdk/test_sdk_strict_returns.py` |
| one test | `uv run pytest tests/sdk/test_sdk_strict_returns.py -k first_of_many` |
| the core tests in parallel, without packs | `make test-core` |
| the SDK tests only | `make test-sdk` |
| everything in parallel, without coverage | `make test-fast` |
| one pack, installed alone from the wheel | `make test-pack PACK=ko` |
| the README, docs and guide checks | `make test-docs` |
| lint and the repository checks | `make lint` |
| the type checker | `make typecheck` |
| the package build and install checks | `make dist-check` |
| the benchmarks | `make bench` |

## Checks to run by area

| You changed | Run before you push |
|---|---|
| core code under `src/motif/agent` | `make quality` |
| a pack under `packs/` | `make quality` and `make test-pack PACK=<pack>` |
| `pyproject.toml`, the extras or the build | `make dist-check` |
| a public name (anything in a Public or Extension module's `__all__`, see [API stability](https://motif-agent.github.io/motif-doc/#stability)) | `MOTIF_UPDATE_PUBLIC_SURFACE=1 uv run pytest tests/project/test_project_public_surface.py`, then review the diff of `tests/project/public_surface.json` |
| the developer guide under `guide/` | `python3 guide/generator/build.py`, then `make test-docs` (see [guide/README.md](guide/README.md)) |
| `README.md` or `README.ko.md` | change both; the Quick Start in each is run by the tests |

## Kinds of contribution

- **Core.** Keep the layer order in CONTRIBUTING.ko.md section 1.1: each part imports only the parts below it, and `scripts/check_boundary.py` enforces it. Every behavior change needs a test that fails without it.
- **Packs.** A pack holds knowledge for one language, country, domain, format, protocol or service; the processing engine stays in the core. Start a new pack with `uv run python scripts/new_pack.py <name> --group <group> --title <name> --summary <what it does>` and follow the checklist in CONTRIBUTING.ko.md section 13. Packs need 100% coverage when installed alone.
- **Documentation.** English and Korean pages change together and show the same code. Describe what the code does now, not plans.
- **Examples and integrations.** An example must run without an API key unless it says which variable it needs.

## Commits and pull requests

1. Branch from `main`.
2. Keep each commit to one change, with a message that says what the code now does, in the imperative ("Refuse a withheld result the run did not decide").
3. Record behavior changes in [CHANGELOG.md](CHANGELOG.md) under the next version. The changelog is written in Korean; an English entry is welcome and a maintainer will translate it.
4. Open the pull request against `main` and fill in the template. CI runs the same checks as `make quality` on Python 3.12, 3.13 and 3.14, plus the pack isolation, Postgres, dependency audit, benchmark and distribution jobs.

## When a check fails

| Failure | What it means |
|---|---|
| `ruff format --check` | run `uv run ruff format src tests scripts packs` |
| `check_boundary.py` | an import goes up a layer or into a pack's internals; move the code or import a public name |
| `check_style.py` | the message names the file and rule, for example an error message that does not start with `{MODULE}: `, or a `MODULE` constant that is not the file's own path |
| `check_wording.py` | a line in a file, commit message or pull request text describes how the product is offered instead of what the code does; reword it |
| `test_project_public_surface.py` | a public name or signature changed; if it is deliberate, rewrite the snapshot as in the table above |
| coverage below 85% | add tests for the new branches |

## Changes that need discussion first

Open an issue with the `proposal` label before writing code when a change:

- adds, removes or renames a public name, or changes a default that users rely on
- adds a required dependency (the core has none) or a new optional extra
- writes its own protocol, parser or general engine where a library exists; these also need an [ADR](docs/adr/README.md)
- changes the audit event schema, the effect journal format or any other stored format
- adds a new pack group or moves code between the core and a pack

Small fixes, tests, documentation and new packs that follow the checklist can go straight to a pull request.

## Getting help

See [SUPPORT.md](SUPPORT.md).
