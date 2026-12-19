from collections.abc import Mapping
from decimal import Decimal

from tystio.agent.blocks.calculate.service import Number, evaluate
from tystio.agent.sdk import Context, block


@block(role="calculate", description="Evaluate an arithmetic expression (`Decimal`)")
async def calculate(
    ctx: Context, expression: str, *, variables: Mapping[str, Number] | None = None
) -> Decimal:
    return evaluate(expression, variables or {})
