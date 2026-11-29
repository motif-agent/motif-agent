import asyncio

from app import build_runtime
from model import support_model
from support_agent import support_agent

CASES = {
    "case-annual-leave": "연차는 며칠인가요?",
    "case-contact-leak": "담당자가 누구인가요?",
}


async def main() -> None:
    runtime = build_runtime(support_model)
    for case_id, question in CASES.items():
        async with runtime.run(case_id) as ctx:
            result = await support_agent(ctx, question)
        print(case_id, result.decision, result.reason)


asyncio.run(main())
