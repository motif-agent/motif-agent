## What this changes

<!-- What the code does now that it did not do before, and why. Link the issue it closes. -->

## How it was checked

- [ ] `make quality`
- [ ] `uv run python scripts/test_pack.py <pack>` (if a pack changed)
- [ ] `make dist-check` (if packaging or extras changed)
- [ ] A test that fails without this change

## Public surface

- [ ] No public name, signature or default changed
- [ ] Public names changed, `tests/project/public_surface.json` is updated and CHANGELOG.md says what to use instead

## Documentation

- [ ] CHANGELOG.md has an entry for any behavior change
- [ ] README.md and README.ko.md, or the guide pages in both languages, are updated together
