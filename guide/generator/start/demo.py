import asyncio
import json
import re

from motif.agent.sdk import OperationKind, Runtime, Verdict, agent, verifier

NO_PHONE = "support.no_phone_number"


@verifier(NO_PHONE)
def no_phone(subject, evidence):
    answer = json.loads(subject.content)["answer"]
    return Verdict.FAIL if re.search(r"\d{3}-\d{3}-\d{4}", answer) else Verdict.PASS


async def echo(request):
    return {"text": request["message"]}


@agent(requires=[NO_PHONE])
async def answer(ctx, message):
    reply = await ctx.invoke(
        OperationKind.MODEL_CALL, "echo", "complete", {"message": message}
    )
    return await ctx.release({"answer": reply["text"]})


async def main():
    runtime = Runtime.development(
        models={"echo": echo}, agents=[answer], verifiers=[no_phone]
    )
    for run_id, message in [("clean", "Hello"), ("phone", "202-555-0100")]:
        async with runtime.run(run_id) as ctx:
            result = await answer(ctx, message)
            print(result.decision, result.reason)


if __name__ == "__main__":
    asyncio.run(main())
