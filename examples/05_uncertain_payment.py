import asyncio

from tystio.agent.app import App
from tystio.agent.sdk import Context, EffectRecordExists

PROVIDER_CHARGES: list[tuple[str, int]] = []

app = App.development(audit=None, banner=False, summary=False, trace=False)


@app.tool(name="payment.charge")
async def charge(payment_id: str, amount: int) -> dict[str, str]:
    PROVIDER_CHARGES.append((payment_id, amount))
    raise TimeoutError("the provider applied the charge, then the response was lost")


@app.agent
async def pay(ctx: Context, payment_id: str, amount: int) -> str:
    try:
        outcome = await ctx.call(
            "payment", "charge", {"payment_id": payment_id, "amount": amount}, effect_id=payment_id
        )
    except EffectRecordExists:
        return "refused: this payment is already recorded"
    return f"charge {outcome.state.value}"


async def main() -> None:
    try:
        print("first attempt:", await app.arun("pay", payment_id="P-7", amount=1200))
        print("second attempt:", await app.arun("pay", payment_id="P-7", amount=1200))
        print("provider charges:", PROVIDER_CHARGES)
        if ("P-7", 1200) in PROVIDER_CHARGES:
            state = await app.runtime.resolve_effect("P-7", "confirmed", operator="operator-1")
            print("operator resolution:", state.value)
    finally:
        await app.aclose()


if __name__ == "__main__":
    asyncio.run(main())
