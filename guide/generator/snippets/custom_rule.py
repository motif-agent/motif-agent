import asyncio

from motif.agent.app import App
from motif.agent.sdk import Context, MediationDenied, Operation, OperationKind


def pause_refunds(operation: Operation) -> str | None:
    if operation.kind is OperationKind.TOOL_CALL and operation.resource == "refund":
        return "refunds_paused"
    return None


async def main() -> None:
    app = App.development(
        audit=None,
        runtime_options={"rules": [pause_refunds]},
        banner=False,
        summary=False,
        trace=False,
    )

    @app.tool(name="refund.calculate", key_scope="call")
    async def calculate_refund(order_id: str) -> dict:
        print("tool ran for", order_id)
        return {"order_id": order_id, "amount": 12000}

    @app.agent(calls=[calculate_refund])
    async def refund(ctx: Context, order_id: str) -> dict:
        return await calculate_refund(ctx, f"refund-{order_id}", order_id=order_id)

    try:
        await app.arun("refund", order_id="A-1")
    except MediationDenied as denied:
        print("denied:", denied.reason)
    finally:
        await app.aclose()


if __name__ == "__main__":
    asyncio.run(main())
