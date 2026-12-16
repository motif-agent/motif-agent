import asyncio

from motif.agent.app import App, Pack
from motif.agent.sdk import Context

pack = Pack("shipping", group="domain", locales=["KR"], license="Apache-2.0")


@pack.tool(name="fee.calculate", key_scope="call")
async def quote_fee(weight_kg: float) -> dict:
    return {"fee": 3000 if weight_kg <= 2 else 5000}


async def main() -> None:
    app = App.development(audit=None, banner=False, summary=False, trace=False)
    app.include(pack)

    @app.agent(calls=[quote_fee])
    async def quote(ctx: Context, weight_kg: float) -> dict:
        return await quote_fee(ctx, "quote-1", weight_kg=weight_kg)

    try:
        print(pack.permissions())
        print(await app.arun("quote", weight_kg=1.5))
    finally:
        await app.aclose()


if __name__ == "__main__":
    asyncio.run(main())
