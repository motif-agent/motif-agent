<p align="right"><a href="https://github.com/motif-agent/motif-agent/blob/main/README.md">English</a></p>

<p align="center">
  <img src="https://raw.githubusercontent.com/motif-agent/motif-agent/main/.github/assets/banner.svg" alt="Motif — 호출은 실행 전에, 결과는 송출 전에." width="100%">
</p>

# Motif

Motif는 Python 에이전트 런타임입니다. Motif를 거치는 모델·도구 호출에 권한을 적용하고, 앱이 내보낼 결과를 검증합니다.

[![CI](https://github.com/motif-agent/motif-agent/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/motif-agent/motif-agent/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/motif-agent)](https://pypi.org/project/motif-agent/)
[![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue)](https://pypi.org/project/motif-agent/)
[![Apache 2.0](https://img.shields.io/badge/license-Apache%202.0-blue)](https://github.com/motif-agent/motif-agent/blob/main/LICENSE)

[**Quick Start**](#quick-start) · [개발자 문서](https://motif-agent.github.io/motif-doc/#getting-started) · [CLI 데모](#cli-데모)

## CLI 데모

근거가 있는 답변은 송출하고, 근거가 없는 답변은 차단한 뒤 실행을 추적합니다.

<img src="https://raw.githubusercontent.com/motif-agent/motif-agent/main/.github/assets/demo.gif" alt="이전 CLI 데모에서 출처가 있는 답변은 송출하고 출처가 없는 답변은 차단한 뒤 trace와 뷰어로 실행을 확인하는 화면." width="100%">

## Quick Start

Python 3.12 이상이 필요합니다. v0.2.0 공개 후에는 `python -m pip install motif-agent==0.2.0`으로 설치하세요. 공개 전에는 [uv](https://docs.astral.sh/uv/)로 소스에서 실행하세요.

```bash
git clone https://github.com/motif-agent/motif-agent.git
cd motif-agent
uv sync --frozen
```

`first_run.py`로 저장한 뒤 `python first_run.py`를 실행하세요. 소스를 받았다면 `uv run --frozen python first_run.py`를 사용하세요. API 키는 필요 없습니다.

```python
import asyncio
import json
from collections.abc import Sequence

from motif.agent.sdk import Runtime, Snapshot, Verdict, VerificationResult, verifier


async def draft_quote(request: dict) -> dict:
    return {"quote": "Refunds are available for 30 days."}


@verifier("quote.in_source", verifier_id="exact-quote")
def exact_quote(
    candidate: Snapshot, evidence: Sequence[Snapshot]
) -> VerificationResult:
    quote = json.loads(candidate.content)["quote"]
    found = any(quote in json.loads(source.content) for source in evidence)
    return VerificationResult(Verdict.PASS if quote and found else Verdict.FAIL)


async def main() -> None:
    runtime = Runtime.development(
        models={"draft": draft_quote},
        verifiers=[exact_quote],
        require=["quote.in_source"],
    )
    try:
        async with runtime.run("refund-policy") as ctx:
            draft = await ctx.model("draft", {"question": "What is the refund window?"})
            for source in ("Refunds are available for 30 days.", "All sales are final."):
                result = await ctx.release(draft, evidence=[source])
                print(result.decision.value, result.value)
    finally:
        await runtime.aclose()


asyncio.run(main())
```

```text
release {'quote': 'Refunds are available for 30 days.'}
block None
```

같은 초안도 근거에 따라 결과가 달라집니다. 출처에 없는 인용문은 보류됩니다.

## 기존 에이전트에 적용하기

기존 출력은 `OutputGate`로 검증하세요. 권한 확인이 필요한 호출은 실행 컨텍스트나 SDK 브리지로 연결할 수 있습니다. 직접 SDK를 호출하는 경로와 결과 전달은 앱이 담당합니다. [통합 가이드](https://motif-agent.github.io/motif-doc/#a1) · [런타임 경계](https://motif-agent.github.io/motif-doc/#c1) · [운영 설정](https://motif-agent.github.io/motif-doc/#quickstart)

<details>
<summary>런타임 아키텍처 (라이트·다크 모드)</summary>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/motif-agent/motif-agent/main/.github/assets/architecture-dark.svg">
  <img src="https://raw.githubusercontent.com/motif-agent/motif-agent/main/.github/assets/architecture.svg" alt="호출 제어, 검증, 송출, 감사를 보여주는 Motif 런타임 구조." width="100%">
</picture>

</details>

## 프로젝트 참여

[Star 누르기](https://github.com/motif-agent/motif-agent) · [이슈 등록](https://github.com/motif-agent/motif-agent/issues) · [변경 기록](https://github.com/motif-agent/motif-agent/blob/main/CHANGELOG.md)

코드에 기여한다면 PR을 열기 전에 `make quality`를 실행해 주세요.
