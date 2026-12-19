import asyncio

from tystio.agent.app import App
from tystio.agent.bridge.anthropic import anthropic_client
from tystio.agent.sdk import Context, ReleaseResult

app = App.development(trace=False)
app.provider("anthropic", origins=["https://api.anthropic.com"], kind="model")


@app.check("answer.present")
def answer_present(candidate: str, evidence: list) -> bool:
    return bool(candidate.strip())


@app.agent(requires=["answer.present"])
async def answer(ctx: Context, question: str) -> ReleaseResult:
    client = anthropic_client(ctx)  # reads ANTHROPIC_API_KEY
    message = await client.messages.create(
        model="claude-sonnet-5-5",
        max_tokens=300,
        messages=[{"role": "user", "content": question}],
    )
    return await ctx.release(message.content[0].text)


async def main() -> None:
    try:
        result = await app.arun("answer", question="In one sentence, what is a refund policy?")
        print(result.decision, result.value)
    finally:
        await app.aclose()


if __name__ == "__main__":
    asyncio.run(main())
