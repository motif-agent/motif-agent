from collections.abc import Mapping
from decimal import Decimal

from motif.agent.blocks.calculate.service import Number, evaluate
from motif.agent.sdk import Context, block


@block(role="calculate", description="Evaluate an arithmetic expression (`Decimal`)")
async def calculate(
    ctx: Context, expression: str, *, variables: Mapping[str, Number] | None = None
) -> Decimal:
    return evaluate(expression, variables or {})
