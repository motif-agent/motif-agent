<p align="right"><a href="https://github.com/motif-agent/motif-agent/blob/main/README.md">English</a> · <b>한국어</b></p>

<div align="center">

<img src=".github/assets/banner.svg" alt="motif-agent: Mediate every call. Release what passes. 일반 Python 에이전트를 위한 계약 기반 런타임." width="100%">

<br>
<br>

<p>
일반 Python으로 작성한 에이전트의 모델·도구 호출을 중재하고,<br>
정책이 요구하는 검증을 통과한 결과만 내보내는 계약 기반 실행 런타임입니다.
</p>

<p>
<a href="https://github.com/motif-agent/motif-agent/actions/workflows/ci.yml"><img src="https://github.com/motif-agent/motif-agent/actions/workflows/ci.yml/badge.svg?branch=main" alt="CI"></a>
<a href="https://pypi.org/project/motif-agent/"><img src="https://img.shields.io/pypi/v/motif-agent?style=flat-square&label=pypi&labelColor=0B0B0B&color=292929" alt="PyPI 버전"></a>
<a href="https://pypi.org/project/motif-agent/"><img src="https://img.shields.io/pypi/pyversions/motif-agent?style=flat-square&label=python&labelColor=0B0B0B&color=292929" alt="Python 버전"></a>
<a href="#요구-사항"><img src="https://img.shields.io/badge/platform-Linux%20%7C%20macOS-292929?style=flat-square&labelColor=0B0B0B" alt="플랫폼: Linux, macOS"></a>
<a href="#요구-사항"><img src="https://img.shields.io/badge/dependencies-motif--viewer-292929?style=flat-square&labelColor=0B0B0B" alt="필수 의존성 하나: motif-viewer"></a>
<a href="https://github.com/motif-agent/motif-agent/blob/main/pyproject.toml"><img src="https://img.shields.io/badge/typing-mypy%20strict-292929?style=flat-square&labelColor=0B0B0B" alt="타입 포함, mypy strict 검사"></a>
<a href="https://github.com/motif-agent/motif-agent/blob/main/LICENSE"><img src="https://img.shields.io/badge/license-Apache--2.0-292929?style=flat-square&labelColor=0B0B0B" alt="라이선스: Apache-2.0"></a>
</p>

<p>
<a href="#퀵스타트"><b>퀵스타트</b></a>
&nbsp;&nbsp;·&nbsp;&nbsp;
<a href="#미리-보기"><b>데모</b></a>
&nbsp;&nbsp;·&nbsp;&nbsp;
<a href="#사용법"><b>사용법</b></a>
&nbsp;&nbsp;·&nbsp;&nbsp;
<a href="https://motif-agent.github.io/motif-doc"><b>문서</b></a>
</p>

</div>

<br>

## 미리 보기

<div align="center">
<img src=".github/assets/demo.gif" alt="터미널에서 motif-agent run으로 작은 고객 지원 에이전트를 두 번 실행합니다. 출처를 인용한 첫 답변은 송출되고, 출처가 없는 두 번째 답변은 진단 sources_missing과 함께 차단됩니다. 이어서 motif-agent trace가 감사 로그에서 차단된 실행을 재구성하고, motif-agent dev로 연 뷰어의 실행 패널에서 같은 두 질문을 실행합니다." width="100%">
<br>
<sub><a href="#명령줄에서-에이전트-실행해-보기">아래 고객 지원 에이전트</a>를 실제로 실행한 출력입니다. 터미널 화면은 캡처한 표준 출력을 그대로 그린 것이고, 뷰어 화면은 <code>motif-agent dev</code>가 띄운 페이지의 스크린숏입니다.</sub>
</div>

<br>

## 왜 motif agent인가

에이전트는 모델과 도구를 부르고 무언가를 돌려주는 루프입니다. 무엇을 부를지는 모델이 정하고, 돌려준 값은 그대로 사용자나 데이터베이스나 다음 시스템으로 갑니다. 프롬프트의 지시는 무시될 수 있고, 로그는 이미 나간 뒤에야 무엇이 잘못됐는지 알려 줍니다.

motif agent는 에이전트와 바깥 세계 사이에 계약을 둡니다.

- **관리 대상 호출은 모두 커널을 지납니다.** `ctx.invoke`와 `ctx.call`은 어댑터가 실행되기 전에 경로, 정책, Permit을 확인하는 중재 커널을 거칩니다. 아무도 등록하지 않은 경로는 시도되지 않고 거부됩니다. `ctx`나 `motif.agent.bridge`를 거치지 않고 SDK나 HTTP 클라이언트를 직접 부르는 호출은 보지 못합니다.
- **정책이 요구하는 검증 없이는 아무것도 나가지 않습니다.** `ctx.release`는 실제로 내보내려는 값을 봅니다. 요구된 검증이 빠졌으면 그때 실행하고, 검증한 뒤 값이 바뀌었으면 다시 검증합니다. 이때 실행되는 검증에는 근거(evidence)가 전달되지 않으므로, 출처와 대조하는 검증기는 송출 전에 `ctx.verify(차원, 값, evidence=...)`를 불러야 합니다. 실패하거나 알 수 없는 판정이면 막습니다.
- **도구의 부수 효과는 저널에 남습니다.** `ctx.call`은 효과를 디스패치하기 전에 기록하므로, 확정되지 않은 결과는 조용히 재시도되지 않고 알 수 없음(unknown)으로 보고됩니다.
- **모든 결정이 감사 이벤트로 남습니다.** 실행, 연산, 검증, 송출 결정이 사유 코드와 함께 기록되며, 프롬프트·payload·모델 출력은 담지 않습니다. OpenTelemetry 연결은 이와 별개입니다. `observe`로 감싼 함수는 기본으로 인자와 반환값을 기록하고, 중재된 호출의 본문은 `record_calls=True`일 때 기록됩니다.
- **에이전트는 평범한 `async` 함수로 남습니다.** 상속할 에이전트 클래스가 없습니다. 데코레이터는 선택이고, `Context`를 직접 쓰는 코드에도 같은 통제가 적용됩니다. 에이전트, 블록, 도구, 어댑터는 `async`여야 합니다. 검증기는 일반 함수여도 되며, 그 경우 이벤트 루프 위에서 실행됩니다. 동기 클라이언트는 `asyncio.to_thread`로 어댑터 뒤에 둘 수 있습니다.
- **기존 코드는 출력부터 시작할 수 있습니다.** `OutputGate`는 코드가 이미 만든 값을 동기 코드에서 검사하고, `GateMode.REPORT`는 막았을 결정을 기록만 하고 막지는 않습니다.

<br>

## 기능

<table>
<tr>
<td width="50%" valign="top">

**기본 거부 중재 커널**<br>
<sub>모델·조회·도구 호출은 `(종류, resource, action)` 경로로 나뉩니다. 호출마다 그 연산에 묶인 일회용 Permit을 받고, 등록되지 않은 경로는 `unregistered_operation`으로 거부됩니다.</sub>

</td>
<td width="50%" valign="top">

**Receipt 기반 송출 게이트**<br>
<sub>검증기는 차원마다 `pass`, `fail`, `unknown`, `not_applicable` 판정의 Receipt를 발급합니다. `ctx.release`는 이 Receipt와 현재 정책으로 `release`, `block`, `revise`, `abstain`, `human_review` 중 하나를 정합니다. `revisable_dimensions`에 든 차원이 `fail`이면 `block` 대신 진단과 함께 `revise`가 됩니다.</sub>

</td>
</tr>
<tr>
<td valign="top">

**일반 Python, 선택적 데코레이터**<br>
<sub>`@agent(requires=[...])`, `@block`, `@register`, `@verifier`는 얇은 포장입니다. `@agent`와 `@block`은 `calls=[...]`로 그 노드가 부를 수 있는 경로도 선언할 수 있습니다.</sub>

</td>
<td valign="top">

**도구 호출의 효과 저널**<br>
<sub>`ctx.call`은 의도, 인가, 디스패치, 결과를 저널에 남깁니다. 확정되지 않은 결과는 `ToolOutcomeUnconfirmed`가 됩니다. 파일·Postgres 저널은 재시작 뒤에도 상태를 유지합니다.</sub>

</td>
</tr>
<tr>
<td valign="top">

**데이터를 최소화한 감사 기록**<br>
<sub>JSON Lines·SQLite 감사 저장소, 로컬에 먼저 쓰는 outbox, OpenTelemetry 연결을 제공합니다. 감사 이벤트에는 프롬프트나 payload가 아니라 사유 코드와 ID가 담깁니다. span에는 본문이 담길 수 있습니다. 연결에 `capture_bodies=False`를 주지 않으면 `observe`가 인자와 반환값을 기록하고, `record_calls=True`이면 중재된 호출의 본문도 더합니다.</sub>

</td>
<td valign="top">

**기본은 SECURE, 개발용은 명시적으로**<br>
<sub>`SecurityConfig()`는 SECURE이며 필요한 것이 없으면 시작을 거부합니다. `Runtime.development(...)`는 로컬 작업을 위해 이를 완화하고, `security_report()`가 무엇이 켜졌고 선언되지 않았고 꺼졌는지 정확히 알려 줍니다.</sub>

</td>
</tr>
<tr>
<td valign="top">

**표준 블록 22종**<br>
<sub>`classify`, `extract`, `retrieve`, `rerank`, `text_to_sql`, `query_sql`, `guardrail`, `mask_pii`, `structured_output` 등과 짝 검증기, 그리고 모델·검색·마스터·SQL 프로바이더 규약을 제공합니다.</sub>

</td>
<td valign="top">

**쓰던 스택 그대로**<br>
<sub>`motif.agent.bridge`는 공급자 SDK를 HTTP·함수·프로세스 경계에서 중재하며 Claude Agent SDK 도구도 포함합니다. 확장으로 LangChain 모델·도구(LangGraph 그래프 안에서도 사용), MCP 서버, OpenAI 호환 공급자를 연결합니다.</sub>

</td>
</tr>
<tr>
<td valign="top">

**개발 도구**<br>
<sub>`motif-agent run`은 개발 구성에서 에이전트를 한 번 실행하고, `trace`는 감사 로그에서 실행을 재구성하며, `manifest`는 motif viewer용 구조를 쓰고, `dev`는 실행 버튼이 달린 뷰어를 띄웁니다. `--replay`로 녹화본에서 다시 실행합니다.</sub>

</td>
<td valign="top">

**실행 전 정적 검사**<br>
<sub>`motif.agent.ext.analyzer`는 에이전트의 호출을 읽어 등록되지 않은 경로, 빠진 송출, `await`하지 않은 호출을 보고하고, 어떤 가정을 했는지 함께 밝힙니다.</sub>

</td>
</tr>
</table>

<br>

## 퀵스타트

### 요구 사항

Python 3.12 이상, Linux 또는 macOS가 필요합니다. 필수 의존성은 [motif-viewer](https://pypi.org/project/motif-viewer/) 하나입니다.

### 설치

```bash
pip install motif-agent
```

선택 기능은 extra로 함께 설치합니다. 예를 들면 다음과 같습니다.

```bash
pip install 'motif-agent[sql,otel]'
```

extra마다 설치되는 패키지는 [extra 표](#extras)에 있습니다. motif-agent 자체를 고치려면 소스에서 설치합니다. [기여하기](#기여하기)를 보세요.

설치를 확인합니다.

```bash
python -c "import motif.agent.sdk, motif.viewer; print('ok')"
```

### 첫 실행

아래 코드는 패키지만 설치된 환경에서 그대로 실행되며 `release`를 출력합니다.

```python
import asyncio

from motif.agent.sdk import MODEL_ACTION, Context, OperationKind, ReleaseResult, Runtime


async def echo_model(request: dict) -> dict:
    return {"text": f"hello, {request['message']}"}


async def chat_agent(ctx: Context, message: str) -> ReleaseResult:
    reply = await ctx.invoke(
        OperationKind.MODEL_CALL, "chat-model", MODEL_ACTION, {"message": message}
    )
    return await ctx.release({"answer": reply["text"]})


runtime = Runtime.development(models={"chat-model": echo_model})


async def main() -> None:
    async with runtime.run("run-1") as ctx:
        print((await chat_agent(ctx, "hi")).decision)


asyncio.run(main())
```

```text
release
```

모델 호출은 `(model_call, chat-model, MODEL_ACTION)` 경로로 커널을 지났고, 답변은 송출 게이트를 지났습니다. 이 정책은 검증을 요구하지 않으므로 게이트가 그대로 내보냅니다.

> [!IMPORTANT]
> `Runtime.development(...)`은 개발용 구성이며 운영 보호 수준이 아닙니다. 운영 구성(SECURE)은 [개발자 문서](https://motif-agent.github.io/motif-doc)를 보세요.

<br>

## 사용법

### 명령줄에서 에이전트 실행해 보기

작은 고객 지원 에이전트입니다. 등록한 도구로 정책 문서 두 조각을 검색하고, 모델로 답변 초안을 만들며, 정책은 무엇이든 내보내기 전에 `answer.sources_cited` 차원을 요구합니다. 예제가 오프라인에서 돌도록 모델은 로컬 함수입니다.

```python
@verifier(CITED, verifier_id="sources-cited")
def sources_cited(subject: Snapshot, evidence: Sequence[Snapshot]) -> VerificationResult:
    if json.loads(subject.content).get("sources"):
        return VerificationResult(Verdict.PASS)
    return VerificationResult(Verdict.FAIL, (Diagnostic("sources_missing"),))


@agent(requires=[CITED])
async def support_agent(ctx: Context, question: str) -> ReleaseResult:
    passages = await retrieve(ctx, question)
    return await ctx.release(await draft(ctx, question, passages))
```

<details>
<summary><code>support_app.py</code> 전체</summary>

<br>

```python
import json
from collections.abc import Sequence

from motif.agent.devtools import AgentApp
from motif.agent.ext.audit_jsonl import JsonlAuditSink
from motif.agent.sdk import (
    Context,
    Diagnostic,
    Operation,
    OperationKind,
    ReleaseResult,
    Runtime,
    Snapshot,
    Verdict,
    VerificationResult,
    agent,
    block,
    register,
    verifier,
)

CITED = "answer.sources_cited"
ANSWER_ROUTE = (OperationKind.MODEL_CALL, "answer-model", "complete")
POLICIES = {
    "refund.md#2": "Unused items can be refunded within 14 days.",
    "shipping.md#1": "Shipping starts within 2 business days.",
}


@register("documents", "search")
async def search_documents(query: str) -> list[dict[str, str]]:
    words = [word.strip("?.,!") for word in query.lower().split() if len(word) > 3]
    return [
        {"doc": doc, "text": text}
        for doc, text in POLICIES.items()
        if any(word in text.lower() for word in words)
    ]


@block(role="retrieve")
async def retrieve(ctx: Context, question: str) -> list[dict[str, str]]:
    return await search_documents(ctx, f"{ctx.run_id}:search", question)


@block(role="generate")
async def draft(ctx: Context, question: str, passages: list[dict[str, str]]) -> dict[str, object]:
    reply = await ctx.invoke(
        OperationKind.MODEL_CALL,
        "answer-model",
        "complete",
        {"question": question, "passages": passages},
    )
    return {"answer": reply["text"], "sources": [p["doc"] for p in passages]}


@verifier(CITED, verifier_id="sources-cited")
def sources_cited(subject: Snapshot, evidence: Sequence[Snapshot]) -> VerificationResult:
    if json.loads(subject.content).get("sources"):
        return VerificationResult(Verdict.PASS)
    return VerificationResult(Verdict.FAIL, (Diagnostic("sources_missing"),))


@agent(requires=[CITED])
async def support_agent(ctx: Context, question: str) -> ReleaseResult:
    passages = await retrieve(ctx, question)
    return await ctx.release(await draft(ctx, question, passages))


async def answer_model(content: bytes, operation: Operation) -> bytes:
    request = json.loads(content)
    passages = request["passages"]
    text = passages[0]["text"] if passages else "I think so."
    return json.dumps({"text": text}).encode()


def app() -> AgentApp:
    runtime = Runtime.development(
        adapters={ANSWER_ROUTE: answer_model},
        registered=[search_documents],
        agents=[support_agent],
        verifiers=[sources_cited],
        audit=JsonlAuditSink("audit.jsonl"),
    )
    return AgentApp(runtime=runtime, agents=[support_agent], audit_path="audit.jsonl")
```

</details>

`support_app.py`가 있는 디렉터리에서 두 번 실행합니다.

```bash
motif-agent run --app support_app:app --agent support_agent --input '{"question": "Can I get a refund?"}' --run-id run-1
```

```text
decision: release
reason: ok
content: {"answer":"Unused items can be refunded within 14 days.","sources":["refund.md#2"]}
run_id: run-1
view the run: motif-agent trace --audit audit.jsonl --run run-1
```

```bash
motif-agent run --app support_app:app --agent support_agent --input '{"question": "Do you sell gift cards?"}' --run-id run-2
```

```text
decision: block
reason: failed:answer.sources_cited
diagnostic: sources_missing
run_id: run-2
view the run: motif-agent trace --audit audit.jsonl --run run-2
```

두 번째 질문은 출처를 찾지 못해 검증기가 실패하고, 게이트가 답변을 막습니다. 마지막 줄은 그 실행을 볼 `trace` 명령을 알려 줍니다. `run`은 런타임 posture가 개발용일 때만 실행됩니다.

### 감사 로그에서 실행 재구성하기

```bash
motif-agent trace --audit audit.jsonl --run run-2 --format mermaid
```

```text
flowchart TD
  run_root["run: run-2<br/>run.started, release.decided:block, run.completed:block"]
  op0["c46a069d334f4f7aa8ead442c4d03185<br/>support_app.retrieve<br/>block.started, block.completed"]
  op1["588373dc9c084afcbf8a1661eac421bd<br/>support_app.search_documents<br/>effect.transitioned:intent_recorded, effect.transitioned:authorized, effect.transitioned:dispatched, operation.authorized, effect.transitioned:confirmed, operation.completed"]
  op2["53280b5798e04171a511ff0efac7cb2c<br/>support_app.draft<br/>block.started, block.completed"]
  op3["50ebd67f39bc4009a929f98f26b9e41d<br/>support_app.draft<br/>operation.authorized, operation.completed"]
  op4["f54ae9df4af14c72952bf9c3054fe56d<br/>support_app.support_agent<br/>verification.completed:fail"]
  run_root --> op0
  run_root --> op2
  run_root --> op4
  op0 --> op1
  op2 --> op3
  classDef unknown stroke-dasharray: 4 4
```

연산은 `operation_id`와 `parent_operation_id`로 묶입니다. `--format mermaid`를 빼면 같은 트리를 JSON으로 출력합니다.

### 뷰어에서 에이전트 실행해 보기

```bash
motif-agent dev --app support_app:app
```

```text
agent viewer: http://127.0.0.1:8000/index.html?manifest=manifest.json&watch=1&run=run&token=<token>
runs use the development runtime; press Ctrl+C to stop
```

출력된 주소를 엽니다. 페이지는 에이전트, 블록, 도구, 검증기 슬롯, 송출 게이트를 그리고, `.py` 파일이 바뀌면 다시 그립니다. 에이전트를 고르면 입력 목록과 JSON 입력란이 나옵니다. 실행은 매번 새 프로세스의 `motif-agent run --json`으로 하므로 명령줄과 똑같이 정책, 검증기, 송출 게이트가 적용됩니다. 페이지는 결정, 사유, 출력, 진단 코드, `run_id`, 그리고 감사 로그에 있으면 `trace_id`를 보여 줍니다. 실행 안에서 무슨 일이 있었는지는 `motif-agent trace`로, OpenTelemetry 브리지를 쓰면 추적 백엔드에서 봅니다.

아무것도 실행하지 않고 구조만 공유하려면 정적 페이지를 씁니다.

```bash
motif-agent manifest --app support_app:app -o manifest.json
motif-viewer page -o viewer --manifest manifest.json
```

### 등록되지 않은 호출은 거부됩니다

```python
import asyncio

from motif.agent.core.kernel import MediationDenied
from motif.agent.sdk import MODEL_ACTION, OperationKind, Runtime


async def echo_model(request: dict) -> dict:
    return {"text": request["message"]}


runtime = Runtime.development(models={"chat-model": echo_model})


async def main() -> None:
    async with runtime.run("run-1") as ctx:
        try:
            await ctx.invoke(OperationKind.MODEL_CALL, "other-model", MODEL_ACTION, {"text": "hi"})
        except MediationDenied as denied:
            print("denied:", denied.reason)


asyncio.run(main())
```

```text
denied: unregistered_operation
```

### 기존 코드의 출력 검사하기

`OutputGate`는 코드가 이미 만든 값을 검사합니다. 다른 것은 바꾸지 않아도 됩니다. 코드는 동기여도 되고, 그 값을 만든 호출은 중재되지 않습니다. `check`는 호출마다 실행 하나를 열고, 근거를 모든 검증기에 넘긴 뒤 송출 게이트에 묻습니다.

```python
import json
from collections.abc import Sequence

from motif.agent.sdk import (
    Diagnostic,
    GateMode,
    OutputGate,
    Snapshot,
    Verdict,
    VerificationResult,
    verifier,
)


@verifier("answer.grounded", verifier_id="grounded")
def grounded(subject: Snapshot, evidence: Sequence[Snapshot]) -> VerificationResult:
    if not evidence:
        return VerificationResult(Verdict.UNKNOWN, (Diagnostic("no_evidence"),))
    answer = json.loads(subject.content)["answer"]
    texts = [json.loads(item.content)["text"] for item in evidence]
    if any(answer in text for text in texts):
        return VerificationResult(Verdict.PASS)
    return VerificationResult(Verdict.FAIL, (Diagnostic("unsupported", "answer"),))


gate = OutputGate(verifiers=[grounded], revisable=["answer.grounded"])
documents = [{"text": "Unused items can be refunded within 14 days."}]

for answer in ["within 14 days", "within 30 days"]:
    result = gate.check({"answer": answer}, evidence=documents)
    print(result.decision, result.reason, [d.code for d in result.diagnostics])

shadow = OutputGate(verifiers=[grounded], mode=GateMode.REPORT)
result = shadow.check({"answer": "within 30 days"}, evidence=documents)
print(result.decision, "judged:", result.judged, "enforced:", result.enforced)
```

```text
release ok []
revise failed:answer.grounded ['unsupported']
release judged: block enforced: False
```

- `require=[...]`로 일부만 고르지 않으면 모든 검증기의 차원이 요구됩니다. 검증기를 등록해 놓고 조용히 건너뛰는 일이 생기지 않습니다.
- `GateMode.REPORT`는 값을 내보내고 판정은 남깁니다. `judged`는 강제했다면 나왔을 결정이고, 감사 이벤트에는 실제 결정과 `enforced=false`가 남으며, `security_report()`는 `release_enforcement`를 꺼짐으로 보고합니다. 강제하지 않는 것은 검증이 부족한 경우뿐입니다. 위조되거나 대상이 맞지 않는 Receipt, 정책 부재, 감사 기록 실패는 그대로 강제합니다. SECURE posture는 이 모드를 거부합니다.
- `check`는 실행 중인 이벤트 루프가 없는 코드용입니다. 루프 안에서는 `await gate.acheck(...)`를 씁니다. `normalize=`는 날짜 같은 값을 검사 전에 변환하며, 그 밖의 값은 JSON이어야 합니다.
- `OutputGate(runtime=...)`는 직접 구성한 런타임(예: SECURE)을 쓰고 정책도 그 런타임에서 가져옵니다.

`ctx`로 실행하는 에이전트에는 `Runtime.development(...)`가 같은 송출 옵션을 받습니다. `require=[...]`, `revisable=[...]`, 기록만 하는 송출을 위한 `enforce=False`, 감사 저장소를 위한 `audit=`, `MODEL_ACTION` 밖의 경로를 위한 `adapters=`입니다. 검증기의 차원이 어디에서도 요구되지 않으면 송출이 그 검증기를 실행하지 않으므로 `SdkWarning`으로 경고합니다.

### 런타임이 실제로 무엇을 보호하는지 묻기

```python
from motif.agent.sdk import Runtime

report = Runtime.development(models={}).security_report()
print(report.posture, "weakened:", report.weakened)
for state in report.protections:
    if state.status == "disabled":
        print(f"  {state.protection}: {state.detail}")
```

```text
development weakened: True
  policy_bundle: static policy layers are used without a policy bundle
  risk_tiering: static policy layers are used without a policy bundle
  execution_guard: static policy layers are used without a policy bundle
  permission_policy: static policy layers are used without a policy bundle
  delegation_control: static policy layers are used without a policy bundle
```

SECURE 런타임은 다음이 없으면 시작을 거부합니다.

- 서명된 정책 번들을 가진 `policy_holder`와 그 번들에 쓸 `principal_directory`
- 기록하는 감사 저장소(`Runtime.local(audit=...)`)
- Receipt를 쓰면 비대칭 `receipt_signer`와 `receipt_verifier`(Ed25519는 `motif-agent[asymmetric]` 설치). 대칭 키는 `allow_symmetric_receipts=True`가 필요합니다.
- 도구 경로가 등록되면 내구성 있는 효과 저널
- 영속 상태를 쓰면 `state_mode` bootstrap 또는 restore

기능별로 무엇을 공급해야 하는지는 [개발자 문서](https://motif-agent.github.io/motif-doc)에 있습니다.

### 실행 전에 에이전트 검사하기

```python
from motif.agent.ext.analyzer import check
from motif.agent.ext.analyzer_facts import facts_of

from support_app import app, support_agent

report = check(facts_of(support_agent), app().runtime.analysis_configuration())
for finding in report.findings:
    print(finding.status, finding.code)
```

```text
proven route_registered
proven route_registered
proven release_present
deferred required_dimension_deferred
```

`proven`은 그 호출이 코드에 있다는 뜻이고, `deferred`는 송출 게이트가 실행 시점에 강제한다는 뜻입니다. 정적 결과는 런타임 강제를 대체하지 않습니다.

<br>

## 아키텍처

<picture>
  <source media="(prefers-color-scheme: dark)" srcset=".github/assets/architecture-dark.svg">
  <img src=".github/assets/architecture.svg" alt="아키텍처: 일반 async 에이전트가 ctx.invoke, ctx.call, ctx.verify, ctx.release를 부릅니다. 호출은 중재 커널(경로 등록, 정책 레이어 또는 서명된 번들, Permit과 승인, 효과 저널)을 지납니다. 검증기는 pass, fail, unknown, not_applicable 판정의 Receipt를 발급합니다. 송출 게이트는 release, block, revise, abstain, human_review 중 하나를 돌려줍니다. 모든 단계는 감사 로그에 남습니다. 아래에는 core, sdk, blocks, bridge, ext, devtools 패키지와 유일한 필수 의존성 motif.viewer가 있습니다." width="100%">
</picture>

| 패키지 | 책임 |
|---|---|
| `motif.agent.core` | 중재 커널과 Permit, 정책 레이어와 번들, 권한과 위임, 승인 장부, Receipt 검증과 송출 게이트, 효과 저널 계약, 정보 라벨. |
| `motif.agent.sdk` | 공개 API: `Runtime`, `Context`, `OutputGate`, `SecurityConfig`와 `SecurityReport`, `agent`·`block`·`register`·`verifier` 데코레이터, 감사 계약, 백엔드, `VerifiedStream`. |
| `motif.agent.blocks` | 표준 블록 22종. 블록마다 폴더 하나이고, 짝 검증기와 `repository`의 프로바이더 규약을 둡니다. |
| `motif.agent.bridge` | 공급자 SDK와 외부 프로세스를 커널 뒤에 두는 이음새: HTTP 전송, 모델 프록시, Claude Agent SDK 도구, 요청 규칙 집합. |
| `motif.agent.ext` | 확장: Ed25519 서명, 영속 로그와 저널, JSONL·SQLite·outbox 감사 저장소, Postgres 효과 저널, MCP, LangChain, OpenTelemetry, 사람 검증, 기록·재생, 정적 분석기, OpenAI 호환 공급자. |
| `motif.agent.devtools` | `AgentApp`, 매니페스트 생성, 슬롯 호환성 진단, `trace` 읽기, `motif-agent` CLI. 실행 통제에는 관여하지 않습니다. |
| `motif.viewer` | motif-agent가 의존하는 별도 패키지([motif-viewer](https://github.com/motif-agent/motif-viewer)): 매니페스트 스키마, 호출 분석, 뷰어 페이지. 의존 방향은 `motif.agent`에서 `motif.viewer` 한쪽뿐입니다. |

<br>

## 비교

에이전트를 정해진 범위 안에 두는 다른 방식과 motif agent의 관계입니다. 특정 제품이 아니라 접근 방식이며, 함께 쓸 수 있습니다.

| | 프롬프트 속 규칙 | 최종 출력 필터 | 추적·관측 | **motif agent** |
|---|:---:|:---:|:---:|:---:|
| 호출을 실행 전에 확인 | 아니요, 모델이 정함 | 아니요 | 아니요, 기록함 | **예, 커널에서** |
| 아무도 등록하지 않은 호출 | 모델에 달림 | 보지 못함 | 기록됨 | **거부** |
| 요구 검증 통과 전 출력 보류 | 아니요 | 필터가 보는 것만 | 아니요 | **예, 정책 차원별로** |
| 도구 부수 효과 추적 | 아니요 | 아니요 | span으로 | **효과 저널에** |
| 무엇이 왜 막혔는지 기록 | 아니요 | 필터에 따라 다름 | 보통 결정은 없음 | **사유 코드가 있는 감사 이벤트** |
| 에이전트 코드에서 바뀌는 것 | 프롬프트 | 출력을 감싸는 래퍼 | 계측 | **호출이 `ctx`를 지남** |

motif agent 열은 `ctx`나 `motif.agent.bridge`를 거친 호출에 해당하며, SDK나 HTTP 클라이언트를 직접 부르는 호출은 보지 못합니다. motif agent는 실행 시점에 강제합니다. 답변 품질을 스스로 판단하지는 않습니다. 검증기가 무엇을 검사할지는 사용자가 정하며, 함께 들어 있는 표준 블록은 자기 출력에 대한 검증기를 제공합니다.

<br>

## 범위와 한계

**포함된 것**

- [x] 경로 등록, 정책 레이어, 서명된 정책 번들, Permit과 승인을 갖춘 중재 커널
- [x] 검증기, Receipt, `release`·`block`·`revise`·`abstain`·`human_review`를 내는 송출 게이트
- [x] 기존 코드의 출력을 검사하는 `OutputGate`와 개발용 posture의 기록 전용 송출
- [x] 도구 호출의 효과 저널(메모리, 파일, Postgres)
- [x] JSONL·SQLite·outbox 감사 저장소와 OpenTelemetry 연결
- [x] 짝 검증기를 갖춘 표준 블록 22종
- [x] 공급자 SDK, LangChain(LangGraph 그래프 안에서도 사용), MCP 연결
- [x] `motif-agent manifest`·`trace`·`run`·`dev`와 정적 분석기
- [x] Python 3.12·3.13·3.14 CI와 태그로 실행되는 배포 워크플로

**한계**

- 검증하거나 내보내는 값, 근거, 모델 요청과 응답은 JSON이어야 합니다. 키는 문자열이어야 하고 `NaN`이나 날짜 같은 객체는 거부됩니다(`OutputGate`는 `normalize=`를 받습니다).
- Receipt 하나는 진단을 최대 10개, 필드당 200자까지 담고, 감사 이벤트에는 진단 코드만 남습니다.
- SECURE posture에서 감사 기록에 실패하면 송출이 `audit_unavailable`로 막히고 실행은 suspended 상태가 됩니다(최대 1024개, `abandon_suspended`로 정리). outbox 저장소는 `max_pending_bytes`에 닿으면 새 이벤트를 거부해 같은 결과가 됩니다. 감사 저장소가 가용성 경로에 있습니다.
- 감사 저장소 인터페이스는 동기입니다. 함께 든 저장소는 호출한 스레드에서 이벤트마다 내구성을 확보합니다. JSONL·outbox 저장소는 `fsync`를 부르고, SQLite 저장소는 `synchronous=FULL`로 씁니다.
- `VerifiedStream`은 출력 전체(기본 1 MiB)를 버퍼에 담았다가 송출 뒤에 보냅니다. 토큰 단위로 검증하며 내보내는 스트리밍은 없습니다.
- 커널, 열린 실행, Permit은 한 프로세스 안에 있으므로 실행과 Receipt는 프로세스나 호스트 사이에서 공유되지 않습니다.
- 감사 저장소는 위변조를 막지 않습니다.

이 한계와 그 이유는 [개발자 문서](https://motif-agent.github.io/motif-doc)에 설명되어 있습니다.

<br>

## 기여하기

기여를 환영합니다. 이 프로젝트는 [uv](https://docs.astral.sh/uv/)를 쓰며 Linux나 macOS에서 실행합니다.

```bash
git clone https://github.com/motif-agent/motif-agent.git
cd motif-agent
uv sync --frozen
make quality
```

체크아웃을 다른 환경에서 쓰려면 경로로 설치합니다. 예를 들어 `pip install ./motif-agent`나 `pip install './motif-agent[sql,otel]'`입니다.

`make quality`는 ruff(린트와 포맷 검사), strict 모드 mypy, 분기 커버리지를 함께 재는 pytest를 실행하며 커버리지가 85% 미만이면 실패합니다. `make dist-check`는 패키지를 빌드하고 `twine check --strict`와 `scripts/check_dist.py`로 배포본을 검사합니다. CI는 모든 풀 리퀘스트와 `main` 푸시에서 Python 3.12, 3.13, 3.14로 두 대상을 모두 실행합니다.

다음 프로젝트 규칙을 지켜 주세요.

- **필수 의존성 하나.** `[project] dependencies`는 `motif-viewer`뿐이며 `tests/test_packaging.py`가 고정합니다. 나머지는 모두 extra입니다.
- **한 방향 의존.** `motif.agent`는 `motif.viewer`를 가져올 수 있지만 반대는 안 됩니다.
- **공용 네임스페이스.** `motif`는 PEP 420 네임스페이스 패키지이므로 `src/motif/__init__.py`가 없습니다.
- **퀵스타트는 하나.** `tests/test_quick_start.py`가 `README.md`와 `README.ko.md`의 퀵스타트를 실행해 `release`를 확인하고, 두 코드가 같은지 검사합니다.
- **오류 메시지**는 `<모듈 경로>: <대상>: <사유>` 형식이며 경로는 `motif/agent` 아래 상대 경로입니다(예: `devtools/cli.py: run: ...`).

변경 종류별 시작 위치와 표준 블록 추가 방법은 개발자 문서의 "저장소에서 개발하기"에 있습니다.

<br>

## 레퍼런스

<details>
<summary><b>패키지 정보</b></summary>

<br>

- import 이름: `motif.agent`
- 명령: `motif-agent`(또는 `python -m motif.agent.devtools`)
- 요구 사항: Python 3.12 이상, Linux·macOS. `motif.agent.ext.fileio`가 POSIX 전용 모듈을 씁니다.
- 필수 의존성: [motif-viewer](https://pypi.org/project/motif-viewer/)(`motif-viewer>=0.2,<0.3`)
- 타입: `py.typed` 포함

</details>

<a id="extras"></a>
<details>
<summary><b>Extra</b></summary>

<br>

선택 기능은 extra로 설치합니다. 예를 들어 `motif-agent[sql,otel]`처럼 여러 개를 쉼표로 잇습니다.

| extra | 설치되는 패키지 | 쓰는 곳 |
|---|---|---|
| `asymmetric` | `cryptography` | Ed25519 비대칭 서명 `motif.agent.ext.asymmetric` |
| `otel` | `opentelemetry-api` | OpenTelemetry 연결 `motif.agent.ext.otel` |
| `otel-file` | `opentelemetry-api`, `opentelemetry-sdk` | span 파일 저장 `span_file_provider` |
| `postgres` | `psycopg[binary]` | 공유 효과 저널 `motif.agent.ext.effects_postgres` |
| `mcp` | `mcp`, `jsonschema` | 외부 MCP 서버 도구 `motif.agent.ext.mcp` |
| `langchain` | `langchain-core` | LangChain 확장 `motif.agent.ext.langchain` |
| `sql` | `sqlglot`(`>=30,<31`) | SQL 블록 `text_to_sql`, `query_sql` |
| `openai` | `openai`, `httpx2` | OpenAI 호환 공급자 `motif.agent.ext.providers.openai` |
| `openai-agents` | `openai-agents`, `httpx2` | HTTP 이음새 뒤의 OpenAI Agents SDK `motif.agent.bridge.transport_httpx` |
| `claude-agent-sdk` | `claude-agent-sdk`, `httpx2` | Claude Agent SDK 도구와 모델 프록시 `motif.agent.bridge.claude_agent`, `motif.agent.bridge.proxy` |
| `anthropic`, `gemini`, `mistral` | 각 공급자 SDK, `httpx2` | HTTP 이음새 뒤의 공급자 SDK `motif.agent.bridge.transport_httpx` |
| `cohere`, `ollama` | 각 공급자 SDK, `httpx`, `httpx2` | HTTP 이음새 뒤의 공급자 SDK `motif.agent.bridge.transport_httpx` |
| `bedrock` | `boto3` | boto3로 쓰는 Bedrock `motif.agent.bridge.bedrock_boto` |
| `pymupdf`, `docling` | `pymupdf`, `docling` | 문서 파싱 블록 `parse_document` |

extra별로 설치되는 패키지와 쓰는 곳은 [개발자 문서](https://motif-agent.github.io/motif-doc)의 설치 절에도 정리되어 있습니다.

</details>

<details>
<summary><b>CLI</b></summary>

<br>

```text
motif-agent manifest --app module:function [-o manifest.json]
motif-agent trace --audit audit.jsonl --run RUN_ID [--format json|mermaid]
motif-agent run --app module:function --agent NAME [--input JSON] [--run-id ID] [--replay DIR]
motif-agent run --app module:function --json [--run-id ID] [--replay DIR] < request.json
motif-agent dev --app module:function [--host 127.0.0.1] [--port 8000] [--allow-host HOST ...] [--replay DIR] [--timeout 300]
```

- `--app`은 `AgentApp`을 돌려주는 함수를 가리킵니다. 모듈은 현재 작업 디렉터리에서도 찾습니다.
- 종료 코드: `0` 성공, `2` 사용법 오류, `1` 실패. 송출이 막혀도 실행 자체는 성공이므로 `0`으로 끝납니다. 실패는 표준 오류에 `devtools/cli.py: <명령>: <예외 타입>: <메시지>` 형식으로 씁니다.
- `run`은 posture가 개발용이 아닌 런타임을 거부합니다. `ReleaseResult`의 결정·사유·내용·진단 코드 또는 에이전트가 돌려준 JSON 값을 출력하고, 이어서 `run_id`를 출력합니다. 기록 전용 송출이면 `unenforced: <결정>` 줄이 더해집니다.
- `run --replay DIR`은 등록된 모든 어댑터를 `FileRecordVault` 디렉터리의 녹화본으로 바꿉니다. 녹화본이 없는 호출은 실제 모델이나 도구로 가지 않고 실패합니다.
- `trace`는 한 실행의 감사 이벤트를 `operation_id`로 묶고, 기록 전용 송출을 `release.decided:<결정>[unenforced]`로 표시하며, 읽지 못한 줄은 표준 오류로 경고합니다.
- `run --json`은 표준 입력에서 `{"agent": 이름, "input": {...}}`를 읽고 표준 출력에 JSON 객체 하나를 씁니다. 필드는 `run_id`, `status`(`ok` 또는 `error`), `outcome`, `reason`, `output`, `diagnostics`, `trace_id`, `message`로, `motif.viewer.schema`의 실행 경로 계약입니다. 송출된 JSON 값은 `output`에 풀어 넣고, 다른 내용은 텍스트로 둡니다. 오류도 같은 모양으로 답하며 종료 코드는 텍스트 모드와 같습니다. 에이전트가 출력하는 내용은 표준 오류로 갑니다.
- `dev`는 `motif.viewer.server`로 뷰어 페이지를 띄웁니다. `.py` 파일이 바뀌면 `/manifest.json`을 `motif-agent manifest`로 다시 만들고, `POST /run` 요청은 하나씩 새 프로세스의 `motif-agent run --json`에 넘기며 `--timeout`초를 넘기지 않습니다. loopback 주소에만 바인딩하고, posture가 개발용이 아닌 런타임은 거부하며, `--replay`를 모든 실행에 넘깁니다. 실행 경로는 `Host`, `Origin`, 시작할 때 만든 토큰을 검사합니다.
- 매니페스트는 에이전트마다 `inputs`를 적습니다. 컨텍스트 인자 다음의, 실행이 이름으로 넘길 수 있는 파라미터입니다.
- 정적 뷰어 페이지는 [motif-viewer](https://github.com/motif-agent/motif-viewer) 패키지의 `motif-viewer page`로 만듭니다.

</details>

<details>
<summary><b>개발용 구성과 SECURE 구성</b></summary>

<br>

- `SecurityConfig()`의 기본값은 SECURE입니다. 키나 저장소를 자동으로 만들지 않으며, 기능에 필요한 것이 공급되지 않으면 구성 단계에서 `SecurityConfigurationError`로 거부합니다.
- `Runtime.development(models={이름: 함수})`는 개발용 기본값(`SecurityConfig.development()`, 정책 레이어 `development`)을 채워 `Runtime.local`을 부릅니다. 모델 함수는 `(OperationKind.MODEL_CALL, 이름, MODEL_ACTION)` 경로에 등록되고, `adapters=`로 다른 경로를 더합니다. `require=`와 `revisable=`은 개발용 정책 레이어를 정하고, `audit=`은 감사 저장소를 받으며, `enforce=False`는 `allow_unenforced_release`를 켭니다.
- `SecurityConfig.allow_unenforced_release`는 검증이 부족한 값도 내보내고 실제 결정을 `enforced=false`와 함께 기록합니다. 개발용 posture에서만 허용되며 `release_enforcement: disabled`로 보고됩니다.
- `runtime.security_report()`는 보호마다 `ACTIVE`, `NOT_DECLARED`, `DISABLED`를 보고합니다. `DISABLED`가 하나라도 있으면 `weakened`가 참입니다.
- 실행은 `async with runtime.run(external_id) as ctx:`로만 엽니다. 블록이 끝난 `ctx`를 쓰면 `RunNotActive`가 납니다.

</details>

<details>
<summary><b>시험과 배포</b></summary>

<br>

- `tests/`는 SDK·core 강화 시험, 표준 블록, bridge, 확장, devtools, 패키지 구성, README 퀵스타트를 다룹니다.
- `.github/workflows/ci.yml`은 모든 풀 리퀘스트와 `main` 푸시에서 Python 3.12, 3.13, 3.14로 `uv sync --frozen` 뒤 `make quality`와 `make dist-check`를 실행합니다. 세 번째 작업은 `EXAMPLES_READ_TOKEN` 비밀 값이 있을 때 examples 저장소의 통합 시험을 실행하고, 없으면 건너뜁니다.
- `.github/workflows/publish.yml`은 `v*` 태그에서 실행됩니다. 태그가 `pyproject.toml`의 버전과 같은지 확인하고, `make release-check`(`make quality`와 `make dist-check`)를 실행하고, `dist/`에 그 버전만 있는지 확인한 뒤 Trusted Publishing으로 TestPyPI와 PyPI에 올립니다.
- sdist에는 `src/motif`, `tests`, `scripts`, `README.md`, `README.ko.md`, `LICENSE`, `pyproject.toml`이 들어가고, wheel에는 `motif/agent`가 들어갑니다.

</details>

<details>
<summary><b>문서</b></summary>

<br>

- [개발자 문서(motif-doc)](https://motif-agent.github.io/motif-doc): 사용법, 보안 구성, 표준 블록, SDK 연결, 빌드·배포
- [구조 뷰어(motif-viewer)](https://github.com/motif-agent/motif-viewer)

</details>

<br>

## 라이선스

[Apache License 2.0](https://github.com/motif-agent/motif-agent/blob/main/LICENSE)

<br>

<div align="center">

<img src=".github/assets/logo.svg" alt="motif agent 로고" width="56">

<p><b>Mediate every call. Release what passes.</b></p>

<p><sub>motif agent가 에이전트를 정해진 범위 안에 두는 데 도움이 되었다면, 별 하나가 다른 개발자에게 이 프로젝트를 알리는 데 도움이 됩니다.</sub></p>

<p>
<a href="https://github.com/motif-agent/motif-agent"><b>GitHub에서 별 주기</b></a>
&nbsp;&nbsp;·&nbsp;&nbsp;
<a href="https://motif-agent.github.io/motif-doc">문서</a>
&nbsp;&nbsp;·&nbsp;&nbsp;
<a href="https://github.com/motif-agent/motif-viewer">motif-viewer</a>
</p>

</div>
