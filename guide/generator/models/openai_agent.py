import asyncio

from openai import AsyncOpenAI

from tystio.agent.app import App
from tystio.agent.bridge import http
from tystio.agent.sdk import Context, ReleaseResult

app = App.development(trace=False)
app.provider("openai", origins=["https://api.openai.com"], kind="model")


@app.check("answer.present")
def answer_present(candidate: str, evidence: list) -> bool:
    return bool(candidate.strip())


@app.agent(requires=["answer.present"])
async def answer(ctx: Context, question: str) -> ReleaseResult:
    client = AsyncOpenAI(http_client=http.client(ctx, "openai"))  # reads OPENAI_API_KEY
    response = await client.chat.completions.create(
        model="gpt-4.1-mini",  # any chat model your account can use
        messages=[{"role": "user", "content": question}],
    )
    return await ctx.release(response.choices[0].message.content or "")


async def main() -> None:
    try:
        result = await app.arun("answer", question="In one sentence, what is a refund policy?")
        print(result.decision, result.value)
    finally:
        await app.aclose()


if __name__ == "__main__":
    asyncio.run(main())
