import asyncio

from tystio.agent.app import App
from tystio.agent.sdk import Context, MediationDenied, OperationKind

DELETED: list[str] = []

app = App.development(audit=None, banner=False, summary=False, trace=False)


@app.tool(name="ticket.read")
async def read_ticket(ticket_id: str) -> dict[str, str]:
    return {"ticket_id": ticket_id, "status": "open"}


@app.tool(name="ticket.delete")
async def delete_ticket(ticket_id: str) -> dict[str, str]:
    DELETED.append(ticket_id)
    return {"ticket_id": ticket_id, "status": "deleted"}


@app.agent(calls=[(OperationKind.TOOL_CALL, "ticket", "read")])
async def support(ctx: Context, action: str, ticket_id: str) -> str:
    effect_id = f"{action}-{ticket_id}"
    outcome = await ctx.call("ticket", action, {"ticket_id": ticket_id}, effect_id=effect_id)
    return f"{action} {outcome.state.value}"


async def main() -> None:
    try:
        print(await app.arun("support", action="read", ticket_id="T-1"))
        try:
            await app.arun("support", action="delete", ticket_id="T-1")
        except MediationDenied as denied:
            print("delete denied:", denied.reason)
        print("tickets deleted by the tool:", DELETED)
    finally:
        await app.aclose()


if __name__ == "__main__":
    asyncio.run(main())
