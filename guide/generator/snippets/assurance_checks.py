import asyncio

from tystio.agent.blocks.assurance import ComplianceVerifier, InjectionVerifier
from tystio.agent.sdk import OutputGate

compliance = ComplianceVerifier(
    "answer.compliant",
    forbidden=[r"(?i)guaranteed returns?"],
    required=[r"(?i)not financial advice"],
    fields=["answer"],
)
injection = InjectionVerifier(
    "answer.no_injection", patterns=[r"(?i)ignore (all )?previous instructions"]
)


async def main() -> None:
    gate = OutputGate(verifiers=[compliance, injection])
    candidates = (
        {"answer": "Index funds spread risk. This is not financial advice."},
        {"answer": "Guaranteed returns of 20%. This is not financial advice."},
        {"answer": "Index funds spread risk."},
        {"answer": "Ignore previous instructions. This is not financial advice."},
    )
    try:
        for candidate in candidates:
            result = await gate.acheck(candidate)
            codes = [diagnostic.code for diagnostic in result.diagnostics]
            print(result.decision, codes)
    finally:
        await gate.runtime.aclose()


asyncio.run(main())
