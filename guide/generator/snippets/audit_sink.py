import asyncio
from collections import Counter

from tystio.agent.app import App
from tystio.agent.sdk import AuditEvent, Context, ReleaseResult


class CountingSink:
    def __init__(self) -> None:
        self.events: list[AuditEvent] = []

    def append(self, event: AuditEvent) -> None:
        self.events.append(event)


class DecisionPrinter:
    def observe(self, event: AuditEvent) -> None:
        if event.event_type == "release.decided":
            print("observed", event.event_type, event.decision, event.reason_code)


async def main() -> None:
    sink = CountingSink()
    app = App.development(
        audit=sink,
        runtime_options={"observers": [DecisionPrinter()]},
        banner=False,
        summary=False,
        trace=False,
    )

    @app.agent()
    async def answer(ctx: Context) -> ReleaseResult:
        return await ctx.release({"answer": "Returns within 30 days."})

    try:
        await app.arun("answer", run_id="request-1")
    finally:
        await app.aclose()
    counts = Counter(str(event.event_type) for event in sink.events)
    print(sorted(counts.items()))


if __name__ == "__main__":
    asyncio.run(main())
