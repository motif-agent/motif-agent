import asyncio
from typing import Any

from tystio.agent.sdk import (
    MODEL_ACTION,
    Context,
    MediationDenied,
    OperationKind,
    Runtime,
    RuntimeClosed,
    agent,
    json_adapter,
)

CUSTOMERS = {"T-1": "acme", "T-2": "globex"}
CUSTOMER_LOOKUPS: list[str] = []
DELETED: list[str] = []


def lookup_customer(ticket_id: str) -> str:
    CUSTOMER_LOOKUPS.append(ticket_id)
    return CUSTOMERS[ticket_id]


async def support_model(request: dict[str, Any]) -> dict[str, Any]:
    return {"text": f"ticket {request['ticket_id']} is waiting on the customer"}


async def delete_ticket(request: dict[str, Any]) -> dict[str, Any]:
    DELETED.append(request["ticket_id"])
    return {"deleted": request["ticket_id"]}


@agent(calls=[(OperationKind.MODEL_CALL, "support-model", MODEL_ACTION)])
async def summarize(ctx: Context, ticket_id: str, *, close: bool) -> str:
    if close:
        delete = {"ticket_id": ticket_id}
        await ctx.call("ticket", "delete", delete, effect_id=f"delete-{ticket_id}")
    reply = await ctx.model("support-model", {"ticket_id": ticket_id})
    return str(reply["text"])


async def handle_request(runtime: Runtime, request_id: str, ticket_id: str, *, close: bool) -> str:
    customer = lookup_customer(ticket_id)
    async with runtime.run(request_id) as ctx:
        return f"{customer}: {await summarize(ctx, ticket_id, close=close)}"


async def main() -> None:
    runtime = Runtime.development(
        models={"support-model": support_model},
        adapters={(OperationKind.TOOL_CALL, "ticket", "delete"): json_adapter(delete_ticket)},
        agents=[summarize],
    )
    try:
        print("req-1:", await handle_request(runtime, "req-1", "T-1", close=False))
        try:
            await handle_request(runtime, "req-2", "T-2", close=True)
        except MediationDenied as denied:
            print("req-2 denied:", denied.reason)
        print("tickets deleted by the tool:", DELETED)
        print("customer lookups outside Tystio:", CUSTOMER_LOOKUPS)
    finally:
        await runtime.aclose()
    try:
        await handle_request(runtime, "req-3", "T-1", close=False)
    except RuntimeClosed:
        print("req-3 after close: refused")


if __name__ == "__main__":
    asyncio.run(main())
