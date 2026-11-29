# motif-agent

**English** | [한국어](https://github.com/motif-agent/motif-agent/blob/main/README.ko.md)

A contract-based execution runtime that mediates the model and tool calls of agents written in plain Python, and releases only results that pass the checks their policy requires.

- Import name: `motif.agent`
- Command: `motif-agent`
- Requirements: Python 3.12 or later, Linux or macOS
- Required dependency: [motif-viewer](https://pypi.org/project/motif-viewer/)

## Installation

```bash
pip install motif-agent
```

Optional features are installed as extras, for example `pip install 'motif-agent[sql,otel]'`. The packages each extra installs and where they are used are listed in the [installation section of the developer docs](https://github.com/motif-agent/motif-doc#3-설치와-quick-start).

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

- [Developer docs (motif-doc)](https://github.com/motif-agent/motif-doc): usage, security configuration, standard blocks, SDK integrations, build and deployment
- [Examples](https://github.com/motif-agent/examples): example agents, deployment and quick-start configurations
- [Structure viewer (motif-viewer)](https://github.com/motif-agent/motif-viewer)

## License

Apache-2.0
