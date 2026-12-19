<p align="right"><a href="https://github.com/motif-agent/motif-agent/blob/main/README.md">English</a></p>

<p align="center">
  <img src="https://raw.githubusercontent.com/motif-agent/motif-agent/main/.github/assets/banner.svg" alt="Tystio — 호출은 실행 전에, 결과는 송출 전에." width="100%">
</p>

# Tystio

Tystio는 Python 에이전트 런타임입니다. Tystio를 거치는 모델·도구 호출에 권한을 적용하고, 앱이 내보낼 결과를 검증합니다.

[![CI](https://github.com/motif-agent/motif-agent/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/motif-agent/motif-agent/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/tystio-agent)](https://pypi.org/project/tystio-agent/)
[![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue)](https://pypi.org/project/tystio-agent/)
[![Apache 2.0](https://img.shields.io/badge/license-Apache%202.0-blue)](https://github.com/motif-agent/motif-agent/blob/main/LICENSE)

[**Quick Start**](#quick-start) · [개발자 문서](https://motif-agent.github.io/motif-agent/#getting-started) · [CLI 데모](#cli-데모)

## 작동 방식

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/motif-agent/motif-agent/main/.github/assets/architecture-dark.ko.svg">
  <img src="https://raw.githubusercontent.com/motif-agent/motif-agent/main/.github/assets/architecture.ko.svg" alt="Tystio 런타임: 에이전트 호출은 어댑터가 제공자에 닿기 전에 중재 커널과 permit을 통과합니다. 후보 결과는 receipt가 되고 송출 게이트가 송출하거나 차단합니다. 감사 추적과 효과 저널이 두 경로를 기록합니다." width="100%">
</picture>

## CLI 데모

근거가 있는 답변은 송출하고, 근거가 없는 답변은 차단한 뒤 실행을 추적합니다.

<img src="https://raw.githubusercontent.com/motif-agent/motif-agent/main/.github/assets/demo.gif" alt="이전 CLI 데모에서 출처가 있는 답변은 송출하고 출처가 없는 답변은 차단한 뒤 trace와 뷰어로 실행을 확인하는 화면." width="100%">

## Quick Start

```bash
python -m pip install tystio-agent==0.4.0
```

코어만 설치됩니다. 쓰는 팩은 extra로 적으면 `tystio-packs` 배포본에서 그 팩의 서드파티 의존성과 함께 설치됩니다. 예: `python -m pip install "tystio-agent[ko,pdf]==0.4.0"`.
`[all]`은 모든 팩과 그 의존성을 설치합니다([팩 레퍼런스](https://motif-agent.github.io/motif-agent/#pack-reference) 참고).
거버넌스 팩(`privacy`, `antimoneylaundering`)은 판단을 돕는 도구이며 법률 자문이 아닙니다. 결과는 시행 중인 법령과 대조해 확인하세요.

`first_run.py`로 저장한 뒤 `python first_run.py`를 실행하세요. API 키는 필요 없습니다.

```python
import asyncio
import json
from collections.abc import Sequence

from tystio.agent.sdk import Runtime, Snapshot, Verdict, VerificationResult, verifier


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

기존 출력은 `OutputGate`로 검증하세요. 권한 확인이 필요한 호출은 실행 컨텍스트나 SDK 브리지로 연결할 수 있습니다. 직접 SDK를 호출하는 경로와 결과 전달은 앱이 담당합니다. [통합 가이드](https://motif-agent.github.io/motif-agent/#integration) · [런타임 경계](https://motif-agent.github.io/motif-agent/#architecture) · [운영 설정](https://motif-agent.github.io/motif-agent/#production)

API 키나 외부 서비스 없이 실행되는 예제 여섯 개가 있습니다: 첫 실행, 기존 에이전트의 답 검사, 출처가 뒷받침하지 않는 답 보류, 에이전트가 부를 수 있는 도구 제한, 결과를 모르는 결제의 복구, 이미 있는 요청 처리 코드 안에서 `App` 없이 `Runtime`으로 하는 중재. 연동별로 무엇을 중재하는지는 [지원하는 프레임워크](https://motif-agent.github.io/motif-agent/#integration/frameworks)에 있습니다. [examples/](https://github.com/motif-agent/motif-agent/blob/main/examples/README.ko.md)를 보세요.

## 문서

| 하려는 일 | 읽을 문서 |
|---|---|
| 처음 실행하기 | [첫 에이전트 실행하기](https://motif-agent.github.io/motif-agent/#getting-started), 이어서 [첫 정책](https://motif-agent.github.io/motif-agent/#first-policy)과 [첫 검증](https://motif-agent.github.io/motif-agent/#first-verification) |
| Tystio를 어디까지 쓸지 정하기 | [단계별로 도입하기](https://motif-agent.github.io/motif-agent/#adoption) |
| Tystio가 무엇을 왜 판단하는지 이해하기 | [모델과 도구 호출 제어](https://motif-agent.github.io/motif-agent/#mediation), [결과 검증과 송출](https://motif-agent.github.io/motif-agent/#verification), [정책, 권한과 주체](https://motif-agent.github.io/motif-agent/#policy), [런타임 아키텍처](https://motif-agent.github.io/motif-agent/#architecture) |
| 기존 애플리케이션이나 프레임워크에 붙이기 | [애플리케이션에 Tystio 적용하기](https://motif-agent.github.io/motif-agent/#integration), [실제 모델 연결하기](https://motif-agent.github.io/motif-agent/#connect-model), [지원하는 프레임워크](https://motif-agent.github.io/motif-agent/#integration/frameworks) |
| 운영 환경에서 쓰기 | [운영 런타임 구성하기](https://motif-agent.github.io/motif-agent/#production), [도구 효과 기록과 복구](https://motif-agent.github.io/motif-agent/#effects), [실행 감사와 추적](https://motif-agent.github.io/motif-agent/#audit) |
| 실패한 이유 찾기 | [실행 문제 해결하기](https://motif-agent.github.io/motif-agent/#troubleshooting), [오류와 대처](https://motif-agent.github.io/motif-agent/#errors), [명령줄](https://motif-agent.github.io/motif-agent/#cli) |
| 정확한 시그니처 찾기 | [Python API](https://motif-agent.github.io/motif-agent/#api), [런타임 설정과 선택 의존성](https://motif-agent.github.io/motif-agent/#configuration), [표준 블록](https://motif-agent.github.io/motif-agent/#blocks), [팩](https://motif-agent.github.io/motif-agent/#packs) |
| 검증기, 규칙, 감사 싱크, 저널, 팩 직접 만들기 | [Tystio 확장하기](https://motif-agent.github.io/motif-agent/#extensions), [API 안정성](https://motif-agent.github.io/motif-agent/#stability) |
| PyPI의 이전 버전 `motif-agent` 0.2에서 올리기 | [0.4로 올리기](https://motif-agent.github.io/motif-agent/#migration) |
| 설계를 그렇게 정한 이유 보기 | [설계 결정 기록](https://github.com/motif-agent/motif-agent/blob/main/docs/adr/README.md) |

## 프로젝트 참여

[Star 누르기](https://github.com/motif-agent/motif-agent) · [이슈 등록](https://github.com/motif-agent/motif-agent/issues) · [변경 기록](https://github.com/motif-agent/motif-agent/blob/main/CHANGELOG.md)

코드에 기여한다면 [기여 안내](https://github.com/motif-agent/motif-agent/blob/main/CONTRIBUTING.md)와 [기여 규칙](https://github.com/motif-agent/motif-agent/blob/main/CONTRIBUTING.ko.md)을 읽고, PR을 열기 전에 `make quality`를 실행해 주세요. 보안 문제는 [SECURITY.md](https://github.com/motif-agent/motif-agent/blob/main/SECURITY.md)에 따라 비공개로 알려 주세요. 앞으로의 방향은 [ROADMAP.md](https://github.com/motif-agent/motif-agent/blob/main/ROADMAP.md)에 있습니다.
