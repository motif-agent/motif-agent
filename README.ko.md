# Motif

[English](README.md) · [개발자 문서](https://motif-agent.github.io/motif-doc/#getting-started)

Motif는 실행 계약을 적용하는 Python 에이전트 런타임입니다. 모델이나 도구를 호출하기 전에 정책상 허용된 요청인지 판단하고, 결과를 내보내기 전에 필요한 검증 조건을 확인합니다. 무엇을 호출할지, 실패에 어떻게 대응할지, 송출이 허용된 값을 어디로 보낼지는 애플리케이션 코드가 결정합니다.

서비스가 **이 호출을 실행해도 되는가?**와 **이 결과를 내보내도 되는가?**를 따로 판단해야 할 때 Motif를 사용하세요. 예를 들어 상담 에이전트가 허용된 경로로 규정 문서를 읽게 하고, 인용문이 제공된 근거에 있는지 검증한 뒤 답변을 내보낼 수 있습니다.

## 실행 방식

1. **호출 경로를 등록합니다.** 모델, 도구, SDK 어댑터마다 경로를 정합니다. 실행 컨텍스트나 구성된 브리지를 거치는 호출은 어댑터가 실행되기 전에 정책 검사를 거칩니다.
2. **검증 조건을 선언합니다.** 송출 정책은 결과가 충족해야 할 검증 차원을 지정합니다. 검증기는 결과 후보와 제공된 근거의 스냅샷을 검사합니다.
3. **송출 결정을 처리합니다.** `ctx.release`는 결정과 사유를 반환합니다. 애플리케이션에서 송출이 허용된 값을 전송하세요. 송출이 보류되면 결과에 후보 값이 담기지 않습니다.

## 퀵스타트

Python 3.12 이상이 필요합니다. v0.2.0이 PyPI에 배포되면 pip로 설치합니다.

```bash
python -m pip install motif-agent==0.2.0
```

다음 코드를 `first_run.py`에 저장하고 `python first_run.py`를 실행합니다. 모델을 대신하는 로컬 Python 함수에는 자격 증명이 필요하지 않습니다. 검증기는 답변에 텍스트가 있는지 검사합니다.

```python
import asyncio
import json
from collections.abc import Sequence

from motif.agent.sdk import Runtime, Snapshot, Verdict, VerificationResult, verifier


async def local_model(request: dict) -> dict:
    return {"answer": request["topic"]}


@verifier("answer.present", verifier_id="nonempty")
def nonempty(subject: Snapshot, evidence: Sequence[Snapshot]) -> VerificationResult:
    answer = json.loads(subject.content)["answer"]
    return VerificationResult(Verdict.PASS if answer.strip() else Verdict.FAIL)


async def main() -> None:
    runtime = Runtime.development(
        models={"local": local_model},
        verifiers=[nonempty],
        require=["answer.present"],
    )
    try:
        async with runtime.run("first-run") as ctx:
            candidate = await ctx.model("local", {"topic": "refunds"})
            print((await ctx.release(candidate)).decision)
    finally:
        await runtime.aclose()


asyncio.run(main())
```

```text
release
```

`"refunds"`를 `""`로 바꾸면 `block`이 출력됩니다. 이 코드는 개발 모드를 사용합니다. 운영 환경의 SECURE 구성은 [배포 가이드](https://motif-agent.github.io/motif-doc/#quickstart)를 참고하세요.

## 기존 코드에 적용하기

### 기존 코드의 출력 검사하기

이미 결과 후보를 생성하는 코드에는 `OutputGate`를 붙일 수 있습니다. `result.released`가 참일 때만 반환된 `result.value`를 전송하세요. 실행 중인 이벤트 루프에서는 `await gate.acheck(...)`를 사용합니다.

```python
import json
from collections.abc import Sequence

from motif.agent.sdk import OutputGate, Snapshot, Verdict, VerificationResult, verifier


@verifier("answer.present", verifier_id="nonempty")
def nonempty(subject: Snapshot, evidence: Sequence[Snapshot]) -> VerificationResult:
    answer = json.loads(subject.content)["answer"]
    return VerificationResult(Verdict.PASS if answer.strip() else Verdict.FAIL)


gate = OutputGate(verifiers=[nonempty])
print(gate.check({"answer": "refunds"}).decision)
print(gate.check({"answer": ""}).decision)
```

```text
release
block
```

### 호출을 관리하고 에이전트 실행하기

런타임에서 권한을 확인해야 하는 호출은 `Context`나 [구성한 SDK 브리지](https://motif-agent.github.io/motif-doc/#a1/bridges)로 옮기세요. `App`에서는 에이전트, 모델, 도구, 검증기를 한곳에 등록할 수 있습니다. 다음 CLI 진입점은 외부 서비스 없이 에이전트를 실행합니다.

`local_app.py`에 저장하고 같은 디렉터리에서 명령을 실행합니다.

```python
from motif.agent.devtools import AgentApp
from motif.agent import App
from motif.agent.sdk import Context, ReleaseResult


def create_app() -> AgentApp:
    app = App.development(banner=False, summary=False, trace=False)

    @app.agent()
    async def greet(ctx: Context, name: str) -> ReleaseResult:
        return await ctx.release({"greeting": f"Hello, {name}"})

    return app.agent_app()
```

```bash
motif-agent run --app local_app:create_app --agent greet --input '{"name":"Ada"}'
```

## 보장 범위와 책임

Motif는 관리 대상 호출에 정책을 적용하고, 송출 요청을 받은 값이 설정된 검증 조건을 충족하는지 판단합니다. Python 코드가 직접 수행하는 호출은 애플리케이션 책임입니다. 검증 통과는 해당 검증기가 구현한 조건을 충족했다는 뜻입니다. 응답을 보류해도 이미 실행된 도구의 효과는 남습니다.

세부 계약은 [런타임 가이드](https://motif-agent.github.io/motif-doc/#c1), [효과 복구 가이드](https://motif-agent.github.io/motif-doc/#c3), [API 레퍼런스](https://motif-agent.github.io/motif-doc/#d1)에서 확인할 수 있습니다. [표준 레시피](docs/recipes.ko.md)는 재사용 가능한 블록을 조합하는 방법을 보여줍니다.

## 개발 및 기여

런타임 개발에는 [uv](https://docs.astral.sh/uv/)와 Make가 필요합니다. `make quality`로 린트, 타입 검사, 테스트를 실행하고 `make build`로 배포 패키지를 빌드합니다. 호환성 변경은 [변경 기록](CHANGELOG.md)을 참고하세요.

## 라이선스

[Apache 2.0](LICENSE)
