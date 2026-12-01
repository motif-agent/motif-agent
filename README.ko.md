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
- **정책이 요구하는 검증 없이는 아무것도 나가지 않습니다.** `ctx.release`는 실제로 내보내려는 값을 봅니다. 요구된 검증이 빠졌으면 그때 실행하고, 검증한 뒤 값이 바뀌었으면 다시 검증합니다. 실패하거나 알 수 없는 판정이면 막습니다.
- **송출은 근거(evidence)에 묶입니다.** `ctx.release(값, evidence=...)`는 정확히 그 근거 목록(같은 항목, 같은 순서)으로 검사한 통과만 인정합니다. 항목을 더하거나 빼거나 순서를 바꾼 목록을 포함해 다른 목록이면, 송출의 근거로 검증기를 다시 실행합니다. 이전 근거로 받은 실패나 알 수 없는 판정은 여전히 그 값을 막습니다. 근거 없이 `ctx.release(값)`을 부르면 이 에이전트 호출에서 그 값에 대해 받은 모든 Receipt로 판정하므로, 먼저 `ctx.verify(차원, 값, evidence=...)`를 부르거나 송출에 근거를 넘기십시오. 이때 송출이 직접 실행하는 검증에는 근거가 전달되지 않습니다. 근거를 읽지 않는 검증기는 `@verifier(..., uses_evidence=False)`로 밝힐 수 있습니다. 그런 검증기에는 근거가 전달되지 않고, 그 Receipt는 어떤 근거에도 유효합니다. 밝히지 않은 검증기는 근거를 읽는 것으로 취급합니다.
- **검증은 한도 안에서 병렬로 실행됩니다.** 송출이나 `ctx.verify`가 실행해야 하는 검증기들은 함께 시작합니다. 기다리지 않는 검사는 그 자리에서 끝나고, 모델이나 서비스를 기다리는 검사는 송출 하나당 `max_parallel_verifications`(8)개, 런타임 전체에서 이벤트 루프마다 `max_verifications_in_flight`(64)개까지 겹쳐 실행됩니다. 둘 다 `RuntimeLimits`로 정합니다. 런타임 한도를 넘는 검증은 실패하지 않고 차례를 기다립니다. 요구된 검증기는 모두 실행되며, 예외를 내거나 시간 초과된 검증기는 `unknown`으로 처리됩니다.
- **도구의 부수 효과는 저널에 남습니다.** `ctx.call`은 효과를 디스패치하기 전에 기록하므로, 확정되지 않은 결과는 조용히 재시도되지 않고 알 수 없음(unknown)으로 보고됩니다.
- **모든 결정이 감사 이벤트로 남습니다.** 실행, 연산, 검증, 송출 결정이 사유 코드와 함께 기록되며, 프롬프트·payload·모델 출력은 담지 않습니다. OpenTelemetry 연결은 이와 별개입니다. `observe`로 감싼 함수는 직접 켰을 때만 인자와 반환값을 기록하고, 중재된 호출의 본문은 `record_calls=True`일 때 기록됩니다. 기록되는 본문은 `redact`가 실행되기 전에 디코딩됩니다. 텍스트가 아닌 본문, 작은 허용 목록 밖의 헤더, 자격 증명 query 값은 기록하지 않으며, `redact`가 실패하면 원래 값 대신 `[withheld: redaction failed]`를 남깁니다.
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
<sub>JSON Lines·SQLite 감사 저장소, 로컬에 먼저 쓰는 outbox, OpenTelemetry 연결을 제공합니다. 감사 이벤트에는 프롬프트나 payload가 아니라 사유 코드와 ID가 담깁니다. span에는 요청했을 때만 본문이 담깁니다. `observe(capture_input=True, capture_output=True)`나 `capture_bodies`가 False가 아닌 bridge 문맥이 필요하고, 중재된 호출의 본문은 `record_calls=True`일 때 담기며, 언제나 먼저 디코딩하고 redact합니다.</sub>

</td>
<td valign="top">

**기본은 SECURE, 개발용은 명시적으로**<br>
<sub>`SecurityConfig()`는 SECURE이며 필요한 것이 없으면 시작을 거부합니다. `Runtime.development(...)`는 로컬 작업을 위해 이를 완화하고, `security_report()`가 무엇이 켜졌고 선언되지 않았고 꺼졌는지 정확히 알려 줍니다.</sub>

</td>
</tr>
<tr>
<td valign="top">

**표준 블록 26종**<br>
<sub>`classify`, `extract`, `retrieve`, `rerank`, `chunk`, `pack_context`, `answer`, `text_to_sql`, `query_sql`, `guardrail`, `mask_pii`, `structured_output` 등과 짝 검증기, 프로바이더가 `probe`로 미리 점검할 수 있는 모델·검색·마스터·SQL 규약, 블록 결과를 `ctx.verify`와 `ctx.release`에 넘기는 `json_value`를 제공합니다. 문자열을 받아 문자열을 돌려주는 LLM 함수를 `chat_model`로 감싸면 모델 블록이 지시문과 응답 JSON Schema를 스스로 보냅니다.</sub>

</td>
<td valign="top">

**쓰던 스택 그대로**<br>
<sub>`motif.agent.bridge`는 공급자 SDK를 HTTP·함수·프로세스 경계에서 중재하며 Claude Agent SDK 도구도 포함합니다. 확장으로 LangChain 모델·도구(LangGraph 그래프 안에서도 사용), MCP 서버, OpenAI 호환 공급자를 연결합니다.</sub>

</td>
</tr>
<tr>
<td valign="top">

**개발 도구**<br>
<sub>`motif-agent run`은 개발 구성에서 에이전트를 한 번 실행하고, `trace`는 실행의 OpenTelemetry span 트리를 출력하며, `manifest`는 motif viewer용 구조를 쓰고, `dev`는 실행 버튼이 달린 뷰어를 띄웁니다. `--replay`로 녹화본에서 다시 실행합니다.</sub>

</td>
<td valign="top">

**실행 전 정적 검사**<br>
<sub>`motif.agent.ext.analysis.analyzer`는 에이전트의 호출을 읽어 등록되지 않은 경로, 빠진 송출, `await`하지 않은 호출을 보고하고, 어떤 가정을 했는지 함께 밝힙니다.</sub>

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
from motif.agent.ext.audit.jsonl import JsonlAuditSink
from motif.agent.ext.integrations.otel import OtelBridge, span_file_provider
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
    bridge = OtelBridge(span_file_provider("spans.jsonl"), capture_bodies=False)
    runtime = Runtime.development(
        adapters={ANSWER_ROUTE: answer_model},
        registered=[search_documents],
        agents=[support_agent],
        verifiers=[sources_cited],
        audit=JsonlAuditSink("audit.jsonl"),
        observers=[bridge],
    )
    return AgentApp(
        runtime=runtime,
        agents=[support_agent],
        audit_path="audit.jsonl",
        span_path="spans.jsonl",
    )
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
view the run: motif-agent trace --spans spans.jsonl --run run-1
```

```bash
motif-agent run --app support_app:app --agent support_agent --input '{"question": "Do you sell gift cards?"}' --run-id run-2
```

```text
decision: block
reason: failed:answer.sources_cited
diagnostic: sources_missing
run_id: run-2
view the run: motif-agent trace --spans spans.jsonl --run run-2
```

두 번째 질문은 출처를 찾지 못해 검증기가 실패하고, 게이트가 답변을 막습니다. 마지막 줄은 그 실행을 볼 `trace --spans` 명령을 알려 줍니다. `run`은 런타임 posture가 개발용일 때만 실행됩니다. 예제 앱은 기록용으로 감사 로그를, 추적용으로 span을 씁니다. span은 `OtelBridge`와 `span_file_provider`가 만들며 `pip install 'motif-agent[otel-file]'`이 필요합니다.

### 실행을 OpenTelemetry span 트리로 보기

```bash
motif-agent trace --spans spans.jsonl --run run-2 --format tree
```

```text
run run-2 [ERROR block]
`-- agent.invoke support_app.support_agent [OK]
      * release.decided: decision=block reason_code=failed:answer.sources_cited required_dimensions=answer.sources_cited
    |-- agent.block support_app.retrieve [OK]
    |   `-- agent.operation tool_call:documents.search [OK]
    |-- agent.block support_app.draft [OK]
    |   `-- agent.operation model_call:answer-model.complete [OK]
    `-- agent.verification answer.sources_cited [ERROR sources_missing] verifier_id=sources-cited decision=fail diagnostic_codes=sources_missing
```

run span이 뿌리입니다. 에이전트 호출(`agent.invoke`), 그 블록(`agent.block`), 모델·도구 호출(`agent.operation`), 각 검증(`agent.verification`)이 `parent_operation_id`를 따라 아래에 매달립니다. 송출 결정은 에이전트 span의 `release.decided` 이벤트에 `decision`, `reason_code`, `required_dimensions`로 남고, 차단된 실행은 상태 `ERROR`로 끝납니다. 위임된 실행(`agent.delegate`)은 위임 span 아래에 보이며 span link와 `motif.parent_run`으로 이어집니다. 상태 설명에는 사유 코드만 들어가고 메시지 본문은 넣지 않으며, 예제는 `capture_bodies=False`를 넘기므로 입력·출력 본문을 기록하지 않습니다. `--format mermaid`는 같은 트리를 실패한 span을 표시한 순서도로, 기본값 `--format json`은 JSON으로 출력합니다.

`trace`는 span을 우선 쓰고, span이 없으면(예를 들어 `opentelemetry-sdk`가 없어 span 파일이 없거나 해당 실행의 span이 없을 때) 감사 로그로 폴백합니다. 감사 로그에도 같은 `parent_operation_id` 트리가 있으므로 폴백도 같은 tree, mermaid, json 형태로 출력하고 표준 오류에 `devtools/cli.py: trace: no spans for run <id> in <path>; rebuilt from the audit log <path>`를 남깁니다. `--spans`와 `--audit`을 모두 생략하면 현재 디렉터리와 `.motif/`에서 `spans.jsonl`, `audit.jsonl`을 찾습니다. `trace --audit`만 주면 감사 로그를 직접 읽어 기존의 연산 묶음 json·mermaid 형태로 출력하며 `--format tree`도 지원합니다.

같은 run id가 두 번 이상 실행될 수 있습니다(재시작 뒤나 재시도 등). 모든 감사 이벤트에는 그 실행의 `run_identity`(시작 시각, run id, 순번)가 실리고, `trace`는 두 실행을 한 트리로 합치지 않습니다. 실행 목록을 표준 오류에 보이고 `2`로 끝납니다.

```text
devtools/cli.py: trace: run 'run-2' has 2 executions in the span file spans.jsonl; choose one with --execution <number or run_identity>
  1  20260101T000000.000000Z_run-2_1  started 2026-03-01T09:00:00.120431Z
  2  20260101T000000.000000Z_run-2_1#2  started 2026-03-01T09:05:12.480772Z
```

예제 앱은 시계가 고정된 `Runtime.development`를 쓰므로 두 실행의 `run_identity` 문자열이 같고 뒤의 것이 `#2`로 나열됩니다. `App.development()`나 SECURE 런타임에서는 실제 시작 시각이 들어갑니다. `--execution 2`나 `--execution <run_identity>`로 하나를 고릅니다. 실행이 하나면 옵션이 있든 없든 출력은 이전과 같습니다. `run_identity`가 생기기 전에 쓴 감사 로그는 실행 하나로 읽습니다.

같은 span을 백엔드로 보내려면 `OtelBridge`에, 또는 `App.development(trace=provider)`에 `TracerProvider`(예: OTLP 내보내기를 붙인 것)를 넘깁니다.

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

from motif.agent.core.mediation.kernel import MediationDenied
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
- 호출자의 principal. SECURE run은 기본 principal을 거부하므로 `app.arun`, `runtime.run`, `ExecutionRequest`, `OutputGate.check`에 `principal=PrincipalContext(...)`를 넘깁니다. `motif.agent.ext.integrations.fastapi.install`은 요청마다 principal을 만드는 함수(`principal=`) 없이 SECURE 런타임을 받으면 거부합니다. 개발 posture는 기본 principal을 그대로 씁니다.

기능별로 무엇을 공급해야 하는지는 [개발자 문서](https://motif-agent.github.io/motif-doc)에 있습니다.

### 실행 전에 에이전트 검사하기

```python
from motif.agent.ext.analysis.analyzer import check
from motif.agent.ext.analysis.facts import facts_of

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

### `App`에서 에이전트 호출과 위임 선언하기

`App.agent`(와 `Module.agent`)는 SDK `agent` 데코레이터와 같은 두 선언을 받습니다. `calls_agents`는 이 에이전트가 `ctx`로 직접 부를 수 있는 에이전트를, `delegates_to`는 `ctx.delegate`로 일을 넘길 수 있는 에이전트를 지정합니다.

```python
from motif.agent import App
from motif.agent.sdk import Context, ReleaseResult

app = App.development(banner=False, summary=False)


@app.agent
async def summarize(ctx: Context, text: str) -> ReleaseResult:
    return await ctx.release({"summary": text[:20]})


@app.agent
async def translate(ctx: Context, text: str) -> str:
    return text.upper()


@app.agent(calls_agents=[translate], delegates_to=[summarize])
async def lead(ctx: Context, text: str) -> ReleaseResult:
    loud = await translate(ctx, text)
    summary = await ctx.delegate(summarize, loud)
    return await ctx.release({"lead": summary.value["summary"]})


result = app.run(lead, run_id="report-1", text="quarterly numbers are up")
print(result.decision, result.value)
```

```text
release {'lead': 'QUARTERLY NUMBERS AR'}
```

- `calls_agents`가 없으면 어떤 에이전트든 부를 수 있습니다. 있으면 목록에 없는 에이전트 호출은 `agent_not_declared`로 거부됩니다. 순환과 깊이 제한은 어느 쪽이든 검사합니다.
- `ctx.delegate`는 대상이 `delegates_to`에 없으면 `delegation_not_declared`로 거부됩니다. 위임은 같은 principal로 자식 run을 엽니다. 자식 run id는 `<부모>~<이름>.<N>`이고, 부모는 이를 `agent.delegate` 단위(감사 로그의 `unit=delegate`)로 기록하며, 자식의 `run.started`에는 `parent_run`이 실립니다. 직접 넘기는 run id에는 `~`를 쓸 수 없습니다.
- 위임된 에이전트는 직접 호출한 에이전트처럼 그 위 에이전트와 블록의 `calls` 범위 안에서만 호출합니다. 자식은 부모 run의 정보 흐름 라벨을 이어받아 시작하고, 자식이 읽은 라벨은 돌아올 때 부모 라벨에 더해집니다. 그래서 위임을 거쳐 데이터를 목적지로 보낼 수 없습니다.
- 에이전트 안에서 `app.arun(...)`이나 `app.run(...)`을 부르지 마십시오. 그렇게 시작한 run은 부모와 연결되지 않고, 기본 principal로 돌며, 순환·깊이·`calls_agents` 검사를 건너뛰므로 `SdkError`로 거부됩니다: `app/application.py: arun: run '<id>' is already in progress in this flow ...; call the agent directly with ctx, or use ctx.delegate`. `runtime.run(...)`으로 연 run 안에서도 같습니다(예: `motif_context`를 쓰는 FastAPI 요청). run 밖에서 `asyncio.gather(app.arun(a), app.arun(b))`처럼 서로 다른 task로 도는 독립 run은 허용됩니다.
- run은 자신이 연 provider HTTP 클라이언트(`app.http(name).client(ctx)`)를 끝날 때 닫습니다. `app.arun`, `runtime.run`, `motif_context` 중 무엇으로 시작했든, 실패했든 아니든 같습니다.

### effect id와 도구 key

모든 도구 호출은 effect id로 효과 저널에 기록되고, 같은 effect id의 두 번째 호출은 다시 실행되지 않습니다. 등록된 도구는 `key`로 id를 만듭니다.

| `key_scope` | effect id 접두어 | 같은 key가 같은 효과인 범위 |
|---|---|---|
| `"global"` | `g:` | 저널 하나가 닿는 전체 |
| `"run"`(`key`가 있을 때 기본) | `r:` | run 하나 안 |
| `"call"` | `c:` | 없음: 호출마다 별개의 효과이며 key를 주지 않습니다 |
| `"explicit"` | 없음 | 호출하는 쪽이 `effect_id=`를 직접 넘깁니다 |

- key 값은 해시로 effect id에 들어가므로 사용자 입력이 감사 로그와 span에 남지 않습니다.
- 이전 버전이 기록한 effect id는 형식이 다릅니다. 업그레이드 후에는 옛 id로 기록된 효과를 같은 효과로 인식하지 못합니다.
- 해시는 값을 가릴 뿐 선택지를 가리지는 않습니다. key의 후보가 적으면(예/아니오, 작은 열거형) effect id를 본 사람이 후보를 대입해 값을 알아낼 수 있습니다. 해시된 key를 비밀로 취급하지 마십시오.
- `key_scope="call"`은 호출마다 저널과 감사 로그에서 조회할 수 있는 id를 줍니다. 중복은 막지 않습니다. 재시도는 새 효과입니다.
- `key="query"`로 선언한 도구는 run 하나에서 query마다 한 번만 실행됩니다. 같은 run에서 같은 key로 다시 부르면 `EffectIdConflict`가 납니다. 반복해도 되는, 부작용 없는 조회라면 key 대신 `key_scope="call"`로 선언하십시오. run 범위(`r:`) id의 충돌 메시지는 이 안내를 담습니다. `"global"` key의 메시지에는 없습니다. 부작용이 있는 도구에는 틀린 안내이기 때문입니다.
- 직접 넘기는 `effect_id=`는 예약 접두어(`g:`, `r:`, `c:`)로 시작할 수 없습니다.
- 효과가 결과 불명(`ToolOutcomeUnconfirmed`)으로 끝났다면 도구가 실행됐을 수 있습니다. 다른 key로 재시도하지 마십시오. 한 번 더 실행됩니다. [실패한 효과 처리하기](#실패한-효과-처리하기)를 보십시오. 도구를 디스패치한 뒤 저널이 결과를 기록하지 못한 효과도 같은 방식으로 보고됩니다. 그 기록은 `dispatched`로 남고, 복구가 `unknown`으로 바꿉니다.
- `App`의 SECURE posture는 `key=...`, `key_scope="explicit"`, `key_scope="call"` 중 어느 것도 없는 도구를 거부합니다.
- effect id 충돌(`EffectIdConflict`)은 FastAPI 확장에서 `409`이고, 본문에 `effect_id`, `state`, `certainty`, `retry_safe`를 담습니다.

### 실패한 효과 처리하기

도구 효과에 관한 예외는 모두 `EffectError`(`ToolOutcomeUnconfirmed`, `EffectIdConflict`, 효과 뒤에 일어난 `AuditWriteFailed`)이거나 `JournalUnavailable`이며, 모두 같은 사실을 담습니다. `effect_id`, `state`, `certainty`, `retry_safe`입니다. 다음 단계는 예외 타입만 보고 정하지 말고 `certainty`로 정하십시오.

| `certainty` | 일어난 일 | 다음 단계 |
|---|---|---|
| `not_executed` | 실행되지 않았습니다(`retry_safe`가 참) | 재시도합니다. 같은 key를 다시 받아들입니다 |
| `failed` | 효과가 나지 않았습니다: 디스패치 전 거부, `DefinitelyNotExecuted`, 또는 아무것도 찾지 못한 조회 | 같은 인자로 `await ctx.retry(...)` |
| `confirmed` | 실행됐습니다 | 재시도하지 않습니다 |
| `in_progress` | 지금 다른 호출이 쥐고 있습니다 | 기다렸다가 상태를 다시 읽습니다 |
| `unknown` | 실행됐을 수 있습니다 | 도구가 쓴 시스템에서 확인한 뒤 `await runtime.resolve_effect(effect_id, "confirmed" / "failed" / "human_review", operator=...)`. `RecoveryMode.IDEMPOTENT_KEY`이면 디스패치 기한 뒤에 `ctx.retry(...)`가 같은 key로 다시 보냅니다 |

- 아무것도 보내지 않았음을 아는 도구는 `DefinitelyNotExecuted`를 일으킵니다. 도구에서 나온 그 밖의 예외는 모두 "실행됐을 수 있음"으로 다룹니다. 원래 예외는 로그용으로 `__cause__`에 남고, 메시지와 HTTP 본문에는 그 내용이 들어가지 않습니다.
- `effect_fields(error)`는 그 사실들을 JSON으로 바로 쓸 수 있는 dict로 돌려주므로, 직접 만든 HTTP 핸들러, CLI, 로그 포매터에서 쓸 수 있습니다. FastAPI 확장도 이를 씁니다. 실행됐을 수 있는 결과는 `Retry-After` 없는 `502`이고, 아무것도 실행되지 않았음이 증명된 실패만 `Retry-After`가 붙은 `503`입니다.
- `resolve_effect`는 운영자의 결정을 기록하고 감사 로그에 남깁니다. 아무것도 실행하지 않으며 승인을 주지도 않습니다. `unknown`인 효과만 받습니다.
- 재시도는 effect id를 바꾸지 않으므로, `IDEMPOTENT_KEY` 경로의 어댑터는 매번 같은 `operation.effect_id`를 외부 API에 보냅니다. Motif 혼자서는 외부 호출이 정확히 한 번 일어나게 할 수 없습니다. 외부 쪽이 그 key로 중복을 걸러 내거나 상태 조회가 있어야 합니다.

### 운영 환경에서 실행하기(SECURE)

SECURE posture에 필요한 것은 모두 `motif.agent.app`에서 가져올 수 있습니다(Ed25519에는 `motif-agent[asymmetric]`, `PostgresEffectJournal`에는 `motif-agent[postgres]`가 필요합니다).

```python
from datetime import UTC, datetime, timedelta

from motif.agent.app import (
    App, Ed25519Signer, Ed25519Verifier, FileEffectJournal, JsonlAuditSink, Permission,
    PolicyBundle, PolicyHolder, PolicyLayer, PrincipalRef, SigningKeys, StaticDirectory,
    require_secure_posture, seal,
)
from motif.agent.sdk import MODEL_ACTION

# policy_key and receipt_key: Ed25519 keys from your secret store (private_key_from_pem).
policy = PolicyHolder(Ed25519Verifier("policy", policy_key.public_key()))
now = datetime.now(UTC)
layer = PolicyLayer("prod", required_dimensions=frozenset({"answer.safe"}))
bundle = PolicyBundle("prod", 1, now, now + timedelta(days=1), now + timedelta(days=7), (layer,))
policy.offer(seal(Ed25519Signer("policy", policy_key), bundle))
held = frozenset({Permission("chat-model", MODEL_ACTION)})
service, agent = PrincipalRef("service", "api"), PrincipalRef("agent", "assistant")
app = App.secure(
    policy=policy,
    principals=StaticDirectory(tenants={"acme": {service: held, agent: held}}),
    keys=SigningKeys(Ed25519Signer("receipt", receipt_key), Ed25519Verifier("receipt", receipt_key.public_key())),
    audit=JsonlAuditSink("audit.jsonl"),
    journal=FileEffectJournal("effects.journal"),
)
# ... register models, checks and agents, then at startup:
require_secure_posture(app)  # raises unless the posture is SECURE and nothing is weakened
```

- 정책 번들은 실행 중인 서비스에는 필요 없어야 할 키로 서명합니다. 번들을 작성하는 곳에서 서명하고 서명된 번들을 배포하십시오. 이미 활성인 번들을 다시 제공하면 아무 일도 하지 않으므로, 재시작할 때 다시 제공해도 됩니다.
- `PolicyHolder.offer`는 연결된 어느 런타임에도 검증기가 없는 차원을 지정한 번들을 거부합니다(`BundleRejection.INVALID_POLICY`, 그 차원을 명시). 이전 번들은 활성 상태로 남습니다.
- `StaticDirectory(tenants={...})`는 테넌트를 격리합니다. principal은 요청한 테넌트 아래 나열된 권한과 `SHARED_TENANT` 아래 권한만 가집니다. `StaticDirectory(grants)`와 `permissions_for(ref, tenant_id)`가 없는 디렉터리는 모든 테넌트에 같은 권한을 적용하므로 단일 테넌트 배포에만 맞습니다. 어느 쪽을 쓰는지는 `security_report()`가 알려 줍니다.
- `MOTIF_ENV=production`은 개발용 런타임을 거부합니다. `require_secure_posture(app)`는 환경 변수와 상관없이 거부합니다.

### 정책 범위

`policy_scope`는 송출을 어떤 요구 사항에 비추어 검사할지 정합니다.

- 기본값은 `"agent"`입니다. 각 에이전트의 송출은 그 에이전트 자신의 `requires`(와 정적 정책 레이어)로 검사합니다. `policy_holder`가 있으면 기본값은 `"union"`입니다. 서명된 번들이 모든 에이전트의 송출 정책 하나를 정하며 `"agent"`는 거부됩니다.
- `"agent"` 범위에서 에이전트는 자기 `requires`만 검증합니다. 다른 에이전트만 요구하는 차원은 이 에이전트의 송출을 막지 않습니다.
- `requires`가 있는 에이전트가 자신이 부르거나 위임한 에이전트의 송출 결과를 반환하면, 그 값은 반환하는 에이전트 자신의 정책으로 다시 검증됩니다. 안쪽 송출이 그대로 넘어오지 않습니다. 직접 반환하거나 list, tuple, dict 안에 든 `ReleaseResult`가 대상입니다. 거기서 꺼낸 일반 값(`result.value`)은 검증되지 않으므로, `ReleaseResult`를 반환하거나 직접 `ctx.release`를 부르십시오. 두 번째 검증에는 evidence가 없습니다. 요구된 검증이 evidence를 필요로 하면 반환하는 에이전트에서 `ctx.release(value, evidence=...)`를 부르십시오.
- `require_released_returns=True`(기본은 꺼짐)는 그런 일반 값을 거부합니다. 켜면 `requires`가 있는 에이전트는 `None`, 이 에이전트 호출에서(`"union"` 범위에서는 이 run에서) `ctx.release`가 결정한 `ReleaseResult`, 그리고 그것들만 담은 list, tuple, dict만 반환할 수 있습니다. 그 밖의 값은 `UnreleasedReturn`(`SdkError`)을 일으키고, 에이전트의 `block.failed` 감사 이벤트에 사유 코드 `UnreleasedReturn`이 남습니다. `Runtime.local(require_released_returns=True)`, `Runtime.development(...)`, `App(..., runtime_options={"require_released_returns": True})`로 지정합니다.
- Receipt는 같은 대상에 대해 재사용됩니다. evidence가 필요한 검증기의 Receipt는 evidence까지 같을 때만 재사용됩니다.
- `Runtime.local(policy_scope=...)`, `Runtime.development(policy_scope=...)`, `App(..., runtime_options={"policy_scope": ...})`로 지정합니다.

### 워커나 레플리카를 여러 개 두고 배포하기

커널은 상태를 프로세스 안에 둡니다. 워커 사이에 공유되는 것은 공유 저장소에 둔 것뿐입니다.

| 효과 저널 | 쓸 곳 |
|---|---|
| 메모리(개발용 기본값) | 프로세스 하나. 워커마다 저널이 따로라서 같은 key가 워커마다 한 번씩 실행됩니다. |
| `FileEffectJournal` | writer 하나. 같은 파일을 여는 두 번째 프로세스는 `JournalLocked`를 받습니다. |
| `PostgresEffectJournal` | 워커나 레플리카 여러 개. |

- `"global"` key는 저널 하나의 범위에서 전역입니다. 메모리 저널이면 프로세스 하나이고, 앱이 메모리 저널과 `key_scope="global"` 도구를 함께 쓰면 `motif-agent check`가 경고를 출력합니다.
- `RunIdActive`, 열린 run 상한(`max_open_runs`), 미결 Permit 상한은 프로세스 단위입니다. 두 워커가 같은 run id를 동시에 실행할 수 있으므로, 두 번 일어나면 안 되는 일에는 공유 저널과 `"global"` key를 쓰십시오.
- 승인 원장과 suspended run은 프로세스 메모리에 있습니다. 뒤따르는 요청(승인, 재개, `abandon_suspended`)이 그것을 가진 프로세스로 가도록 고정 라우팅 등을 쓰십시오.
- `PostgresEffectJournal(owner_id=...)`는 레플리카마다 고유해야 합니다. 기본값은 프로세스마다 자동으로 생성됩니다. 직접 지정한다면 레플리카끼리 같은 값을 쓰지 마십시오.
- `gunicorn --preload` 같은 fork 기반 서버에서는 런타임이 fork 전에 만들어집니다. 비동기 감사 sink, SQLite 감사 sink, Postgres 저널, run sequence 영역은 자식마다 상태를 새로 만듭니다. fork 전에 만든 in-memory 저널이나 `FileEffectJournal`로는 자식이 run을 시작하지 못합니다(모델·도구 호출 전에 `JournalUnavailable`). 워커마다 런타임을 만들거나 공유 저널을 쓰십시오.
- `PostgresEffectJournal.unfinished()`는 임대가 끝난 효과만 돌려줍니다(기본 30초). 그래서 재시작한 프로세스는 직전 프로세스의 효과를 바로 복구할 수 없습니다. 임대 시간이 지난 뒤 `recover_interrupted()`를 다시 부르거나 주기적으로 부르십시오. 실행 중으로 표시된 run이 없어도 끝나지 않은 효과를 복구하고, 이 프로세스에서 아직 실행 중인 run은 중단됨으로 표시하지 않습니다. 여러 레플리카가 동시에 복구해도 됩니다. 다른 레플리카가 먼저 닫은 효과는 건너뜁니다.
- `PostgresEffectJournal`은 효과를 디스패치할 때 디스패치 기한을 기록합니다(`max_dispatch_seconds`, 기본값은 `lease_seconds`). 호출은 그 안에 끝나야 하고, 넘으면 `unknown`이 됩니다. 어댑터를 부르기 전에 기한이 지났으면 보내지 않습니다(`failed`). 다른 레플리카는 임대와 기한이 모두 지난 뒤에만 디스패치된 효과를 복구하고, `IDEMPOTENT_KEY` 재시도는 기한까지 기다리며(`RetryNotSafe`), `STATUS_LOOKUP`이 아무것도 찾지 못한 결과는 기한 뒤에만 `failed`로 확정됩니다. 기한을 넘겨 상대편에 도착하는 늦은 요청은 여기서 막을 수 없습니다. `IDEMPOTENT_KEY` 경로의 어댑터는 `operation.effect_id`를 외부 API의 멱등 키로 보내고, 멱등 키가 없는 API의 도구는 결과 불명을 사람 검토로 넘기는 `RecoveryMode.NONE`을 쓰십시오.
- 업그레이드 뒤 `create_schema(dsn)`를 한 번 실행하십시오. `dispatch_deadline` 컬럼을 추가합니다(`ADD COLUMN IF NOT EXISTS`). 실행 전에는 저널이 해결 방법을 담은 `JournalUnavailable`로 fail-closed합니다. 이전에 쓴 행은 임대 규칙을 따르며, 모든 레플리카가 새 버전으로 바뀐 뒤에 보장이 생깁니다.
- `await runtime.aclose()`는 런타임이 받은 감사 sink와 효과 저널을 닫고 이후 run을 거부합니다(`RuntimeClosed`, FastAPI 확장에서는 `Retry-After`가 붙은 `503`). `drain_seconds=`를 주면 새 run은 바로 거부하고, 진행 중인 run에 그 시간만큼 끝날 여유를 준 뒤에야 저널과 감사 sink를 닫습니다. `await app.aclose(drain_seconds=...)`도 같은 일을 한 뒤 앱이 provider용으로 만든 연결 풀을 닫습니다. `app.provider(..., transport=...)`로 넘긴 transport는 호출한 쪽의 것으로 남아 닫히지 않습니다. FastAPI 확장은 서버가 종료될 때 이를 부릅니다.
- `await runtime.health()`는 저널을 한 번 읽고 감사 sink의 상태를 확인합니다. `RuntimeHealth.ready`가 False인 런타임에는 트래픽을 보내지 마십시오. `motif-agent check --live`는 명령줄에서 같은 일을 하며, 저장소가 준비되지 않았으면 `5`로 끝납니다. `--live` 없이는 선언된 구성만 검사합니다.
- `PostgresEffectJournal`은 연결의 `lock_timeout`과 `statement_timeout`을 임대 갱신 주기(기본값은 `lease_seconds`의 3분의 1)로 설정합니다. 다른 세션에 막힌 문장은 쓰기와 임대 갱신을 붙잡지 않고 `JournalUnavailable`로 실패합니다. 커밋에 실패한 전이는 더 이상 갱신하지 않으므로, 임대가 끝나면 다른 레플리카가 그 효과를 복구할 수 있습니다.
- 비동기 감사 sink 가운데 `AsyncJsonlAuditSink`와 `AsyncSqliteAuditSink`는 동시 부하에서 그 순간 대기 중인 이벤트를 한 번의 쓰기와 한 번의 `fsync`로 묶습니다(`max_batch` 기본 256). `AsyncOutboxAuditSink`는 이벤트를 하나씩 씁니다. 각 호출자는 자기 이벤트가 든 묶음이 내구적으로 기록된 뒤에만 깨어납니다. 묶음이 실패하면 그 묶음의 모든 호출자가 `AuditUnavailable`을 받습니다. 오류를 받은 이벤트가 로그에 남아 있을 수는 있어도, 성공한 이벤트가 없는 일은 없습니다.
- `FileEffectJournal`은 동시 쓰기를 체인 레코드 하나로 묶어 `fsync`와 앵커 갱신을 한 번만 합니다(`max_batch` 기본 64). 효과는 여전히 자기 기록이 내구적으로 남은 뒤에만 실행되고, 거부되는 쓰기(이미 기록이 있는 effect id)는 그것만 실패합니다. 묶음 레코드는 새 레코드 형식이라 이전 버전 라이브러리는 그런 저널을 열지 못합니다. 이전 버전과 파일을 공유하거나 되돌릴 가능성이 있으면 `max_batch=1`을 주십시오. 직접 만든 느린 저널도 `blocking = True`를 선언하고 `write_many`를 구현하면 같은 처리를 받습니다.
- 메모리 저널은 run이 끝나면 그 run의 호출별 기록(`c:`)을 지웁니다. `g:`와 `r:` 기록은 반복을 막기 위한 것이라 프로세스가 살아 있는 동안 남습니다. 오래 실행하는 서비스는 영속 저널을 쓰십시오.
- `InMemoryJournal(max_settled=N)`은 그 증가에 상한을 둡니다. 종결된(`confirmed`, `failed`, `abandoned`) 기록이 `N`개를 넘으면 가장 오래 전에 종결된 것부터 버립니다. 진행 중이거나 `unknown`, `human_review`인 기록은 버리지 않습니다. 버려진 effect id는 다시 시작할 수 있으므로 그 id의 중복 방지는 거기서 끝납니다. `N`을 보호가 유지되어야 하는 효과 수보다 크게 잡거나 영속 저널을 쓰십시오. 기본값(`None`)은 모두 보관하며, 이 상한은 `FileEffectJournal`에는 적용되지 않습니다. `App.development(journal=InMemoryJournal(max_settled=N))`로 넘깁니다.
- `App.development()`는 실제 시계를 쓰므로 Permit(30초)과 Receipt(5분)이 운영에서처럼 만료됩니다. 시험에서 시간을 다루려면 `runtime_options={"clock": ...}`를 넘깁니다.
- `MOTIF_ENV=production`이면 DEVELOPMENT posture의 런타임은 만들 때 모두 거부됩니다(`SecurityConfigurationError`, `App.development()`는 `PostureRefused`). `App.development()`, `Runtime.development()`, `Runtime.local(security=SecurityConfig.development())`, `runtime=` 없는 `OutputGate`가 해당합니다. 운영에서는 SECURE 런타임을 만들어 `OutputGate(runtime=...)`로 넘깁니다. 판단 근거는 이 변수뿐이라, 변수를 설정하지 않은 운영 배포는 감지하지 못합니다. 배포 설정에서 직접 지정하십시오.
- 일시중지된 run의 run id는 backend로 재개하거나 `runtime.abandon_suspended(run_id)`로 풀 때까지 `RunIdActive`(FastAPI 확장에서 `409`)로 거부됩니다.

<br>

## 아키텍처

<picture>
  <source media="(prefers-color-scheme: dark)" srcset=".github/assets/architecture-dark.svg">
  <img src=".github/assets/architecture.svg" alt="아키텍처: 일반 async 에이전트가 ctx.invoke, ctx.call, ctx.verify, ctx.release를 부릅니다. 호출은 중재 커널(경로 등록, 정책 레이어 또는 서명된 번들, Permit과 승인, 효과 저널)을 지납니다. 검증기는 pass, fail, unknown, not_applicable 판정의 Receipt를 발급합니다. 송출 게이트는 release, block, revise, abstain, human_review 중 하나를 돌려줍니다. 모든 단계는 감사 로그에 남습니다. 아래에는 core, sdk, blocks, bridge, ext, devtools 패키지와 유일한 필수 의존성 motif.viewer가 있습니다." width="100%">
</picture>

| 패키지 | 책임 |
|---|---|
| `motif.agent.core` | `mediation/`: 중재 커널과 Permit, 권한, 주체와 위임, 승인 장부, 환경, 정보 라벨. `assurance/`: Receipt, 송출 게이트, 보증 등록부. `policy/`: 정책 레이어, 서명된 번들과 그 상태 로그. `runs/`: 실행 식별과 생명주기, fork·offload 지원. 최상위: 감사 이벤트, 값 다이제스트, 효과 저널 계약, 서명. |
| `motif.agent.sdk` | `motif.agent.sdk`에서 가져오는 공개 API: `Runtime`, `Context`, `OutputGate`, `SecurityConfig`와 `SecurityReport`, `agent`·`block`·`register`·`verifier` 데코레이터, 감사 계약, 백엔드, `VerifiedStream`. 내부: `execution/`(런타임, 컨텍스트, 백엔드), `agents/`(데코레이터, 노드, 위임, 도구 키), `release/`(검증, 게이트, 스트리밍), `security/`, `audit/`. |
| `motif.agent.blocks` | 표준 블록 26종. 블록마다 폴더 하나이고, 짝 검증기, `repository`의 프로바이더 규약, `answer`와 `CitationVerifier`가 함께 쓰는 인용 규칙, `json_value`를 둡니다. |
| `motif.agent.recipes` | 블록과 `ctx`만으로 만든 표준 레시피: grounded RAG, 하이브리드 검색, 문서 추출과 비교, 요약, 슬롯 채우기, 안전한 text-to-SQL, 통제된 도구 실행, 반복 수정. [레시피 안내](https://github.com/motif-agent/motif-agent/blob/main/docs/recipes.ko.md)를 보세요. |
| `motif.agent.bridge` | 공급자 SDK와 외부 프로세스를 커널 뒤에 두는 이음새: HTTP 전송, 모델 프록시, Claude Agent SDK 도구, 요청 규칙 집합. |
| `motif.agent.ext` | 확장: `audit/`(JSONL·SQLite·outbox·비동기 감사 저장소), `storage/`(파일·Postgres 효과 저널, 체인·상태 로그), `replay/`(기록·재생, 재생 방지), `analysis/`(정적 분석기), `integrations/`(FastAPI, LangChain, MCP, OpenTelemetry, OpenAI 호환 공급자), `trust/`(Ed25519 서명, 승인·위임 발급, 사람 검증). |
| `motif.agent.devtools` | `AgentApp`, 매니페스트 생성, 슬롯 호환성 진단, span 트리 `trace` 읽기, `motif-agent` CLI. 실행 통제에는 관여하지 않습니다. |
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
- [x] 짝 검증기를 갖춘 표준 블록 26종
- [x] 공급자 SDK, LangChain(LangGraph 그래프 안에서도 사용), MCP 연결
- [x] `motif-agent manifest`·`trace`·`run`·`dev`와 정적 분석기
- [x] Python 3.12·3.13·3.14 CI와 태그로 실행되는 배포 워크플로

**한계**

- 검증하거나 내보내는 값, 근거, 모델 요청과 응답은 JSON이어야 합니다. 키는 문자열이어야 하고 `NaN`이나 날짜 같은 객체는 거부됩니다(`OutputGate`는 `normalize=`를 받습니다).
- Receipt 하나는 진단을 최대 10개, 필드당 200자까지 담고, 감사 이벤트에는 진단 코드만 남습니다.
- SECURE posture에서 감사 기록에 실패하면 송출이 `audit_unavailable`로 막힙니다. 실행이 suspended 상태가 되는 것은 종료 이벤트(`run.completed` 또는 `run.failed`)를 기록하지 못했을 때뿐입니다(최대 1024개, `abandon_suspended`로 정리). `write_timeout`을 쓰면, 제한 시간이 지났을 때 아직 큐에서 기다리던 이벤트는 철회되어 기록되지 않습니다. 이미 쓰는 중이던 한 건은 호출자가 오류를 받은 뒤에도 로그에 남을 수 있습니다. observer나 trace link의 실패는 실행을 막지 않습니다. 횟수는 `runtime.audit.observer_failures`, `runtime.audit.trace_link_failures`, `OtelBridge.failures`에서 읽습니다. 경고는 타입만 싣고 1, 2, 4, 8…번째 실패에만 남습니다. outbox 저장소는 `max_pending_bytes`에 닿으면 새 이벤트를 거부해 같은 결과가 됩니다. 감사 저장소가 가용성 경로에 있습니다.
- 비동기 sink는 기본적으로 쓰기 하나를 최대 30초 기다립니다(`write_timeout`, `None`이면 무제한). JSONL sink도 파일 잠금을 최대 30초 기다립니다. 그래서 감사 저장소가 멈추면 무기한 대기 대신 `audit_unavailable`이 됩니다. 기록하지 못한 `run.completed`, `run.failed` 이벤트도 `audit.unrecorded=true` 속성을 달고 observer에 전달되어 run span이 닫힙니다.
- outbox는 최소 한 번(at-least-once) 전달합니다. 전송과 offset 기록 사이에 프로세스가 죽으면 같은 이벤트를 다시 보내므로, 받는 쪽에서 `event_id`로 중복을 제거해야 합니다.
- bridge 문맥 밖(예: `loop.run_in_executor`)의 `observe`는 `capture_input=True` / `capture_output=True`를 주지 않으면 아무것도 기록하지 않습니다. 주었다면 살아 있는 `OtelBridge` 가운데 가장 엄격한 정책을 따릅니다. 하나라도 `capture_bodies=False`면 본문을 기록하지 않고, 모든 bridge의 `redact`를 적용합니다.
- `OutputGate`는 `GateResult.value`로 검사한 값의 복사본을 돌려줍니다. 검사 중 값이 바뀌었으면 실제로 release된 JSON 값을 돌려줍니다. 복사할 수 없는 값은 그대로 돌려줍니다.
- `HumanReviewVerifier`는 승인을 요청한 요청자·테넌트와 같은 run에서만 승인을 받아들입니다(다르면 `human_review_principal_mismatch`).
- 정책 번들을 쓰면 Receipt에 번들 버전이 실립니다. 번들이 바뀐 뒤에는 이전 번들에서 발급한 Receipt를 믿지 않고 release가 다시 검증합니다.
- 감사 저장소 인터페이스는 동기입니다. 함께 든 저장소는 호출한 스레드에서 이벤트마다 내구성을 확보합니다. JSONL·outbox 저장소는 `fsync`를 부르고, SQLite 저장소는 `synchronous=FULL`로 씁니다.
- `VerifiedStream`은 출력 전체(기본 1 MiB)를 버퍼에 담았다가 송출 뒤에 보냅니다. 토큰 단위로 검증하며 내보내는 스트리밍은 없습니다. 내보내는 청크는 하나하나가 그 자체로 올바른 UTF-8입니다.
- 커널, 열린 실행, Permit은 한 프로세스 안에 있으므로 실행과 Receipt는 프로세스나 호스트 사이에서 공유되지 않습니다. [워커나 레플리카를 여러 개 두고 배포하기](#워커나-레플리카를-여러-개-두고-배포하기)를 보십시오.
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

- **필수 의존성 하나.** `[project] dependencies`는 `motif-viewer`뿐이며 `tests/project/test_packaging.py`가 고정합니다. 나머지는 모두 extra입니다.
- **한 방향 의존.** `motif.agent`는 `motif.viewer`를 가져올 수 있지만 반대는 안 됩니다.
- **공용 네임스페이스.** `motif`는 PEP 420 네임스페이스 패키지이므로 `src/motif/__init__.py`가 없습니다.
- **퀵스타트는 하나.** `tests/project/test_quick_start.py`가 `README.md`와 `README.ko.md`의 퀵스타트를 실행해 `release`를 확인하고, 두 코드가 같은지 검사합니다.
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
| `asymmetric` | `cryptography` | Ed25519 비대칭 서명 `motif.agent.ext.trust.asymmetric` |
| `otel` | `opentelemetry-api` | OpenTelemetry 연결 `motif.agent.ext.integrations.otel` |
| `otel-file` | `opentelemetry-api`, `opentelemetry-sdk` | span 파일 저장 `span_file_provider`, `App.development()`의 기본 `spans.jsonl`, `motif-agent trace --spans` 입력 |
| `postgres` | `psycopg[binary]` | 공유 효과 저널 `motif.agent.ext.storage.postgres` |
| `mcp` | `mcp`, `jsonschema` | 외부 MCP 서버 도구 `motif.agent.ext.integrations.mcp` |
| `langchain` | `langchain-core` | LangChain 확장 `motif.agent.ext.integrations.langchain` |
| `sql` | `sqlglot`(`>=30,<31`) | SQL 블록 `text_to_sql`, `query_sql`, `safe_sql` 레시피 |
| `openai` | `openai`, `httpx2` | OpenAI 호환 공급자 `motif.agent.ext.integrations.providers.openai` |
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
motif-agent trace --run RUN_ID [--spans spans.jsonl] [--audit audit.jsonl] [--execution N|RUN_IDENTITY] [--format json|mermaid|tree]
motif-agent run --app module:function --agent NAME [--input JSON] [--run-id ID] [--replay DIR] [--fail-on-block]
motif-agent run --app module:function --json [--run-id ID] [--replay DIR] < request.json
motif-agent dev --app module:function [--host 127.0.0.1] [--port 8000] [--allow-host HOST ...] [--replay DIR] [--timeout 300]
motif-agent check --app module:function [--posture secure|development] [--forbid-development] [--format text|json]
```

- `--app`은 `AgentApp`을 돌려주는 함수를 가리킵니다. 모듈은 현재 작업 디렉터리에서도 찾습니다.
- 종료 코드: `0` 성공, `2` 사용법 오류, `1` 실패, `3` `run --fail-on-block`에서 송출이 막힘, `4` `check` 실패. 송출이 막혀도 실행 자체는 성공이므로 `--fail-on-block`이 없으면 `0`으로 끝납니다. 실패는 표준 오류에 `devtools/cli.py: <명령>: <예외 타입>: <메시지>` 형식으로 씁니다.
- `run`은 posture가 개발용이 아닌 런타임을 거부합니다. `ReleaseResult`의 결정·사유·내용·진단 코드 또는 에이전트가 돌려준 JSON 값을 출력하고, 이어서 `run_id`를 출력합니다. 기록 전용 송출이면 `unenforced: <결정>` 줄이 더해집니다.
- `run --replay DIR`은 등록된 모든 어댑터를 `FileRecordVault` 디렉터리의 녹화본으로 바꿉니다. 녹화본이 없는 호출은 실제 모델이나 도구로 가지 않고 실패합니다. 녹화본은 경로, payload 다이제스트, 그리고 같은 경로와 다이제스트를 가진 호출 가운데의 순서로 대응시키며, 순서는 각 호출이 시작될 때 셉니다. 그래서 동시 호출도 결정적으로 재생되고, 한 경로의 녹화본이 다른 경로에 응답하는 일은 없습니다. 형식 2 이전에 쓴 녹화본에는 경로가 없어서 `Replayer(legacy_route=...)`로 지정한 경로 하나에서만 재생됩니다. 앱의 경로가 하나뿐이면 `--replay`가 그 경로를 지정합니다.
- `run --fail-on-block`은 실제로 내보내진 결정이 `release`가 아니면 `3`으로 끝납니다. 기록 전용 송출은 `release`로 내보내지므로 `0`이고, 강제했다면 나왔을 결정을 표준 오류의 경고 한 줄로 알립니다.
- `check`는 앱을 불러와 `runtime.security_report()`를 출력합니다. posture, 약화 여부, `DISABLED`나 `NOT_DECLARED`인 보호와 그 detail을 보이며 `--format json`은 같은 내용을 JSON으로 냅니다. `--forbid-development`는 posture가 development면 `4`로 끝납니다. `--posture secure`는 development 런타임이면 부족한 보호 목록과 함께 `4`, 약화된 SECURE 런타임이어도 `4`입니다. `--posture development`는 보고만 합니다. `warnings:` 목록(JSON의 `"warnings"`, 표준 오류의 `warning:` 줄)은 검사를 실패시키지 않는 조합을 알립니다. 예를 들어 메모리 효과 저널에 `key_scope="global"` 도구를 쓰는 경우이며, 경고는 종료 코드를 바꾸지 않습니다.
- `trace --spans`는 `span_file_provider`가 쓴 JSON Lines 파일에서 한 실행의 span 트리(run, `agent.invoke`, `agent.block`, `agent.operation`, `agent.verification`, 송출 결정, `ERROR` 상태)를 재구성하고, 읽지 못한 줄은 표준 오류로 경고합니다. `--format tree`는 들여쓴 트리, `mermaid`는 순서도, `json`은 전체 기록을 출력합니다. `--spans`와 `--audit`을 함께 주면 span이 우선이고, span 파일이 없거나 해당 실행의 span이 없을 때만 감사 로그를 씁니다. 폴백은 표준 오류에 한 줄 안내를 남기고 span과 같은 `json`, `mermaid`, `tree` 형태(에이전트 호출은 `agent.invoke`, 위임은 `agent.delegate`, 실패한 연산·검증은 `ERROR`)로 출력합니다. 둘 다 생략하면 현재 디렉터리와 `.motif/`에서 `spans.jsonl`, `audit.jsonl`을 찾고, 하나도 없으면 찾아본 경로를 나열하며 `1`로 끝납니다.
- `trace --execution`은 같은 run id가 두 번 이상 실행됐을 때 실행 하나를 고릅니다. 목록에 나온 순번이나 `run_identity`를 줍니다. 이 옵션 없이 실행이 여러 개인 run id를 주면 `2`로 끝나며 표준 오류에 목록을 보입니다. span 파일, 감사 로그, 폴백 모두 같습니다. span 파일에서 자식 run은 그 span이 매달리거나 link로 가리키는 실행에 속합니다. `run_identity` 문자열이 같은 두 실행(고정된 시계)도 따로 나열되며 뒤의 것에 `#2`가 붙습니다.
- `trace --audit`만 주는 방식은 폐기되지 않습니다. 한 실행의 감사 이벤트를 `operation_id`로 묶고 기록 전용 송출을 `release.decided:<결정>[unenforced]`로 표시합니다(`--format tree`는 span 형태의 트리를 출력합니다).
- `App.development(...)`는 기본(`trace=True`)으로 감사 로그 옆 `spans.jsonl`에 span을 기록하고(경로, `TracerProvider`, `None`으로 바꿀 수 있음) `run`은 그때 `trace --spans`를 안내합니다. `opentelemetry-sdk`가 없으면 `pip install 'motif-agent[otel-file]'`를 표준 오류에 한 번 안내하고(감사 로그로 `trace`를 볼 수 있다는 문장이 덧붙습니다) span 없이 계속합니다. `App.secure(trace=provider)`는 `TracerProvider`만 받습니다.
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
- `Runtime.development(...)`는 시험의 결정성을 위해 2026-01-01에 고정된 가상 시계를 유지합니다. `App.development()`는 `runtime_options={"clock": ...}`가 없으면 실제 시계를 씁니다.

</details>

<details>
<summary><b>시험과 배포</b></summary>

<br>

- `tests/`는 SDK·core 강화 시험, 표준 블록, bridge, 확장, devtools, 패키지 구성, README 퀵스타트를 다룹니다.
- `.github/workflows/ci.yml`은 모든 풀 리퀘스트와 `main` 푸시에서 Python 3.12, 3.13, 3.14로 `uv sync --frozen` 뒤 `make quality`와 `make dist-check`를 실행합니다. 세 번째 작업은 `postgres:16` 서비스 컨테이너를 상대로 `tests/ext/test_ext_effects_postgres_live.py`를 실행합니다.
- `tests/ext/test_ext_effects_postgres_live.py`는 실제 데이터베이스로 `PostgresEffectJournal`을 검사합니다. 연결을 바꿔도 남는 기록, 임대 소유, 임대가 끝난 뒤의 복구, 동시에 복구하는 레플리카, 끊긴 연결, 다른 세션이 잠근 행을 다룹니다. `MOTIF_TEST_POSTGRES_DSN`이 스키마를 만들 수 있는 데이터베이스를 가리킬 때만 실행됩니다. 예: `MOTIF_TEST_POSTGRES_DSN=postgresql://postgres@localhost/postgres uv run pytest tests/ext/test_ext_effects_postgres_live.py`. 시험마다 자기 스키마를 만들고 끝나면 지웁니다.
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
