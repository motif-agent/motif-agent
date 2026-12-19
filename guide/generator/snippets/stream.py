import asyncio

from tystio.agent.app import App
from tystio.agent.sdk import Context, ListSink, VerifiedStream

app = App.development(audit=None, banner=False, summary=False, trace=False)


@app.check("answer.present")
def answer_present(candidate: str, evidence: list) -> bool:
    return bool(candidate.strip())


@app.agent(requires=["answer.present"])
async def stream_answer(ctx: Context, chunks: list[str]) -> None:
    sink = ListSink()
    async with VerifiedStream.for_context(sink, ctx, max_buffer_bytes=16_384) as stream:
        for chunk in chunks:
            await stream.feed(chunk.encode("utf-8"))
        outcome = await stream.finish()
    if outcome.released:
        print("released:", sink.content.decode("utf-8"))
    else:
        print("withheld")


async def main() -> None:
    try:
        await app.arun("stream_answer", chunks=["Returns within ", "30 days."])
        await app.arun("stream_answer", chunks=["  "])
    finally:
        await app.aclose()


if __name__ == "__main__":
    asyncio.run(main())
