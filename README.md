<div align="center">

<img src="https://motif-agent.github.io/motif-doc/assets/agent-banner.svg" alt="motif-agent: Trust is not a prompt. It's a runtime property. A contract-based runtime for plain Python agents." width="100%">

<br>
<br>

<p>
A contract-based execution runtime that mediates the model and tool calls of agents written in plain Python,<br>
and releases only results that pass the checks their policy requires.<br>
<sub><b>English</b> · <a href="https://github.com/motif-agent/motif-agent/blob/main/README.ko.md">한국어</a></sub>
</p>

<p>
<a href="https://motif-agent.github.io/motif-doc"><img src="https://img.shields.io/badge/version-0.1.0-292929?style=flat-square&labelColor=0B0B0B&color=292929" alt="version 0.1.0"></a>
<a href="https://www.python.org/"><img src="https://img.shields.io/badge/python-3.12%2B-292929?style=flat-square&labelColor=0B0B0B&color=292929" alt="Python 3.12+"></a>
<a href="https://github.com/motif-agent/motif-agent/blob/main/LICENSE"><img src="https://img.shields.io/badge/license-Apache--2.0-292929?style=flat-square&labelColor=0B0B0B&color=292929" alt="license Apache-2.0"></a>
<a href="https://motif-agent.github.io/motif-doc"><img src="https://img.shields.io/badge/docs-ko%20%7C%20en-292929?style=flat-square&labelColor=0B0B0B&color=292929" alt="docs in Korean and English"></a>
</p>

<p>
<a href="https://motif-agent.github.io/motif-doc"><b>Documentation</b></a>
&nbsp;&nbsp;·&nbsp;&nbsp;
<a href="#quick-start"><b>Quick start</b></a>
&nbsp;&nbsp;·&nbsp;&nbsp;
<a href="https://github.com/motif-agent/examples"><b>examples</b></a>
&nbsp;&nbsp;·&nbsp;&nbsp;
<a href="https://github.com/motif-agent/motif-viewer"><b>motif-viewer</b></a>
</p>

<br>

<img src="https://motif-agent.github.io/motif-doc/assets/demo.gif" alt="The motif-agent guide site: switching the runtime execution model between allowed, call denied and release blocked, then opening getting started, how the runtime works, guarantees and limits, search, and the audit events page in English" width="100%">
<br>
<sub>The <a href="https://motif-agent.github.io/motif-doc">guide site</a> in a browser: runtime scenarios on the home page, then the runtime docs, search and the English view.</sub>

</div>

<br>

- Import name: `motif.agent`
- Command: `motif-agent`
- Requirements: Python 3.12 or later, Linux or macOS
- Required dependency: [motif-viewer](https://pypi.org/project/motif-viewer/)

## Installation

```bash
pip install motif-agent
```

Optional features are installed as extras, for example `pip install 'motif-agent[sql,otel]'`. The packages each extra installs and where they are used are listed in the [installation section of the developer docs](https://motif-agent.github.io/motif-doc).

## Quick start

The code below runs as-is in an environment with only this package installed, and prints `release`.

```python
import asyncio

from motif.agent.sdk import MODEL_ACTION, Context, OperationKind, ReleaseResult, Runtime


async def echo_model(request: dict) -> dict:
    return {"text": f"hello, {request['message']}"}


async def chat_agent(ctx: Context, message: str) -> ReleaseResult:
    reply = await ctx.invoke(
        OperationKind.MODEL_CALL, "chat-model", MODEL_ACTION, {"message": message}
    )
    return await ctx.release({"answer": reply["text"]})


runtime = Runtime.development(models={"chat-model": echo_model})


async def main() -> None:
    async with runtime.run("run-1") as ctx:
        print((await chat_agent(ctx, "hi")).decision)


asyncio.run(main())
```

`Runtime.development(...)` is a development configuration and does not provide production-grade protection. See the developer docs for the production configuration (SECURE).

## Documentation

- [Developer docs (motif-doc)](https://motif-agent.github.io/motif-doc): usage, security configuration, standard blocks, SDK integrations, build and deployment
- [Examples](https://github.com/motif-agent/examples): example agents, deployment and quick-start configurations
- [Structure viewer (motif-viewer)](https://github.com/motif-agent/motif-viewer)

## License

Apache-2.0
