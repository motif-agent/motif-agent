import asyncio

from tystio.agent.app import App
from tystio.agent.sdk import Context, ReleaseResult

SOURCES = ["Refund requests are accepted within 30 days of purchase."]

app = App.development(audit=None, banner=False, summary=False, trace=False)


@app.check("answer.quoted", needs_evidence=True)
def quote_in_source(candidate: str, sources: list[str]) -> bool:
    return bool(candidate.strip()) and any(candidate in source for source in sources)


@app.agent(requires=["answer.quoted"])
async def answer(ctx: Context, candidate: str) -> ReleaseResult:
    return await ctx.release(candidate, evidence=SOURCES)


async def main() -> None:
    try:
        for candidate in ("within 30 days", "within 90 days"):
            result = await app.arun("answer", candidate=candidate)
            print(f"{candidate!r}:", result.decision.value, result.reason)
    finally:
        await app.aclose()


if __name__ == "__main__":
    asyncio.run(main())
