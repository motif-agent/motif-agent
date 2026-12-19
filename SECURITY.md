# Security policy

Tystio mediates model and tool calls, verifies results before release and keeps audit and effect records. A flaw in any of these is a security issue even when it needs no exploit code: a call that runs without a permit, a result released without the checks its policy requires, an audit record that can be changed without detection, or a secret that reaches a log, an error or a `repr`.

## Supported versions

| Version | Security fixes |
|---|---|
| 0.4.x | Yes |
| 0.2.x and earlier | No. Upgrade to 0.4 with the [upgrade guide](https://motif-agent.github.io/motif-agent/#migration). 0.3 was never released |

Tystio is pre-1.0. A fix lands in the latest minor release only.

## Report a vulnerability

Report privately on GitHub: open the [Security tab](https://github.com/motif-agent/motif-agent/security) and choose **Report a vulnerability**. Do not open a public issue, discussion or pull request for a vulnerability.

Include what you can of the following:

- the affected version or commit and the Python version
- the component (for example `sdk/execution/context.py`, a bridge, a pack)
- a minimal reproduction, and what you expected to happen instead
- the impact as you see it: which guarantee breaks, and for whom

## What happens next

1. The maintainers acknowledge the report within 7 days.
2. They confirm or reject it, and agree on a severity with you, within 30 days.
3. A confirmed issue is fixed on a private branch and released with a GitHub security advisory and a CHANGELOG entry. You are credited in the advisory unless you ask not to be.

If a report goes unanswered for 14 days, reply on the same report to raise it again.

## Scope

In scope: the code in this repository, including every pack under `packs/`, and the published `tystio-agent` and `tystio-packs` distributions.

Out of scope:

- vulnerabilities in third-party dependencies with no Tystio-specific impact; report those upstream
- behavior that the protection report (`tystio-agent check`) or the documentation already names as unprotected in the development posture (`Runtime.development`, `App.development`)
- the correctness of legal or regulatory conclusions from the governance packs (`privacy`, `antimoneylaundering`); these are decision aids, and errors in them are ordinary bugs
