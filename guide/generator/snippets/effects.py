import asyncio

from tystio.agent.app import App
from tystio.agent.sdk import Context, EffectRecordExists

app = App.development(audit=None, banner=False, summary=False, trace=False)


@app.tool(name="ticket.create")
async def create_ticket(ticket_id: str) -> dict:
    return {"ticket_id": ticket_id, "status": "created"}


@app.agent
async def open_ticket(ctx: Context, ticket_id: str) -> None:
    effect_id = f"ticket-{ticket_id}"
    outcome = await ctx.call("ticket", "create", {"ticket_id": ticket_id}, effect_id=effect_id)
    print(outcome.state, outcome.effect_id)
    try:
        await ctx.call("ticket", "create", {"ticket_id": ticket_id}, effect_id=effect_id)
    except EffectRecordExists:
        print("second call refused: effect already recorded")


async def main() -> None:
    try:
        await app.arun("open_ticket", ticket_id="T-42")
    finally:
        await app.aclose()


if __name__ == "__main__":
    asyncio.run(main())
