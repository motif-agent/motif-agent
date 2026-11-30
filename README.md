<div align="center">

<img src=".github/assets/banner.svg" alt="motif-agent: Trust is not a prompt. It is a runtime property. 개발자 문서와 가이드 사이트" width="100%">

<br>
<br>

<p>
<a href="https://github.com/motif-agent/motif-agent">motif-agent</a>의 개발자 문서와 가이드 사이트입니다.<br>
튜토리얼부터 보안 계약, 표준 블록, SECURE 구성 배포까지 이 저장소 한 곳에 있습니다.<br>
<sub>The documentation below is in Korean. The <a href="https://motif-agent.github.io/motif-doc">guide site</a> can switch to English.</sub>
</p>

<p>
<a href="https://motif-agent.github.io/motif-doc"><img src="https://img.shields.io/github/actions/workflow/status/motif-agent/motif-doc/pages.yml?branch=main&style=flat-square&label=guide%20site&labelColor=0B0B0B" alt="가이드 사이트 배포 상태"></a>
<a href="https://pypi.org/project/motif-agent/0.1.0/"><img src="https://img.shields.io/badge/motif--agent-0.1.0-292929?style=flat-square&labelColor=0B0B0B" alt="문서 기준 motif-agent 0.1.0 (PyPI)"></a>
<a href="https://motif-agent.github.io/motif-doc"><img src="https://img.shields.io/badge/guide-ko%20%7C%20en-292929?style=flat-square&labelColor=0B0B0B" alt="가이드 사이트 언어: 한국어, 영어"></a>
<a href="https://github.com/motif-agent/motif-doc/commits/main"><img src="https://img.shields.io/github/last-commit/motif-agent/motif-doc?style=flat-square&label=updated&labelColor=0B0B0B&color=292929" alt="마지막 커밋"></a>
<a href="LICENSE"><img src="https://img.shields.io/github/license/motif-agent/motif-doc?style=flat-square&label=license&labelColor=0B0B0B&color=292929" alt="라이선스"></a>
</p>

<p>
<a href="https://motif-agent.github.io/motif-doc"><b>가이드 사이트</b></a>
&nbsp;&nbsp;·&nbsp;&nbsp;
<a href="#3-설치와-quick-start"><b>설치와 Quick Start</b></a>
&nbsp;&nbsp;·&nbsp;&nbsp;
<a href="https://github.com/motif-agent/motif-agent"><b>motif-agent</b></a>
&nbsp;&nbsp;·&nbsp;&nbsp;
<a href="https://github.com/motif-agent/examples"><b>examples</b></a>
&nbsp;&nbsp;·&nbsp;&nbsp;
<a href="https://github.com/motif-agent/motif-viewer"><b>motif-viewer</b></a>
&nbsp;&nbsp;·&nbsp;&nbsp;
<a href="https://github.com/motif-agent/motif-evaluation"><b>motif-evaluation</b></a>
</p>

<br>

<img src=".github/assets/demo.gif" alt="가이드 사이트 화면: 홈페이지의 런타임 실행 모델에서 정상·호출 거부·송출 차단 시나리오를 전환하고, 시작하기와 런타임 작동 원리, 보장 범위와 경계, 문서 검색, 영어로 전환한 감사 이벤트 페이지를 차례로 여는 모습" width="100%">
<br>
<sub>가이드 사이트를 브라우저에서 실제로 조작한 화면입니다. 홈페이지의 런타임 다이어그램에서 시나리오를 바꾸고, 문서의 런타임 영역과 검색, 영어 화면을 차례로 엽니다.</sub>

<br>
<br>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset=".github/assets/architecture-dark.svg">
  <img src=".github/assets/architecture.svg" alt="motif 저장소 지도: motif-doc이 motif-agent, motif-viewer, motif-evaluation을 문서화하고 가이드 생성기가 examples의 퀵스타트를 읽는다. examples는 motif-agent에, motif-agent는 motif-viewer에 의존한다. motif-evaluation은 motif-* 패키지에 의존하지 않는 별도 패키지다." width="100%">
</picture>
<br>
<sub>motif 저장소 지도. 실선은 <code>pyproject.toml</code>의 패키지 의존, 점선은 문서화 또는 생성기 입력입니다.</sub>

</div>

<br>

| 저장소 | 이 문서에서 찾을 곳 |
|---|---|
| [motif-agent](https://github.com/motif-agent/motif-agent) | 이 README 전체, 가이드 사이트의 `배우기`·`런타임`·`레퍼런스` |
| [examples](https://github.com/motif-agent/examples) | [4. 예제](#4-예제), 가이드 사이트의 `예제 모음`과 `Docker Compose로 보안 구성 실행하기` |
| [motif-viewer](https://github.com/motif-agent/motif-viewer) | [구조 뷰어: motif-viewer](#구조-뷰어-motif-viewer), 가이드 사이트의 `뷰어로 구조 보고 실행해 보기` |
| [motif-evaluation](https://github.com/motif-agent/motif-evaluation) | 가이드 사이트의 `실행 평가와 회귀 확인하기`(`motif-evaluation` CLI 기준) |

<br>

# motif-doc

[motif-agent](https://github.com/motif-agent/motif-agent)(`motif.agent`) 개발자 문서다. 일반 Python으로 작성한 에이전트의 모델·도구 호출을 중재하고, 정책이 요구하는 검증을 통과한 결과만 내보내는 계약 기반 실행 런타임의 사용법·구성·보안 계약·표준 블록·개발 도구를 설명한다.

## 이 문서를 읽는 법

- **기준 버전:** PyPI에 게시된 [motif-agent 0.1.0](https://pypi.org/project/motif-agent/0.1.0/)과 [motif-viewer 0.1.0](https://pypi.org/project/motif-viewer/0.1.0/)을 기준으로 쓴다. motif-evaluation은 PyPI에 게시되지 않아 저장소에서 설치한다.
- **설치와 퀵스타트:** 3절에 있다. 패키지 빌드와 PyPI 배포는 "저장소에서 개발하기"의 `패키지 빌드`·`PyPI 배포`에 있다. PyPI 배포본 안내는 [motif-agent README](https://github.com/motif-agent/motif-agent#readme)다.
- **예제 경로:** `examples/...`는 [motif-agent/examples](https://github.com/motif-agent/examples) 저장소 안의 경로다.
- **소스 경로:** `src/motif/agent/...`와 `motif/agent/...`는 [motif-agent](https://github.com/motif-agent/motif-agent) 저장소의 경로다. 오류 메시지 안의 경로(`sdk/development.py: ...`, `core/registry.py: ...`)는 `motif/agent` 아래의 상대 경로다.
- **시험 경로:** `tests/...`는 원본 [agent-base-code](https://github.com/mihye126/agent-base-code) 저장소에 남아 있는 시험이다. motif-agent에는 전부 옮기지 않았고, motif-agent의 `tests/`에는 퀵스타트·패키지 구성 시험과 core·sdk·bridge·ext·blocks 회귀 시험이 있다. 예제를 실행하는 시험은 examples 저장소로 옮긴다.
- **구조 뷰어:** 표시용 데코레이터, 뷰어 CLI, 매니페스트 계약은 [motif-viewer README](https://github.com/motif-agent/motif-viewer#readme)에 있다.
- **개발자 가이드 사이트:** `guide/index.html`(아래 [가이드 사이트](#가이드-사이트) 절).

일반 Python으로 작성한 에이전트의 모델·도구 호출을 중재하고, 정책이 요구하는 검증을 통과한 결과만 내보내는 계약 기반 실행 런타임이다. 코어는 표준 라이브러리만 사용하며, 비대칭 서명 확장(`motif.agent.ext.asymmetric`)은 선택 의존성 `cryptography`, OpenTelemetry 확장(`motif.agent.ext.otel`)은 선택 의존성 `opentelemetry-api`를(span 파일 저장 `span_file_provider`는 `opentelemetry-sdk`까지, `pip install 'motif-agent[otel-file]'`), Postgres 공유 효과 저널(`motif.agent.ext.effects_postgres`)은 선택 의존성 `psycopg`(`pip install 'motif-agent[postgres]'`)를, LangChain 확장(`motif.agent.ext.langchain`)은 선택 의존성 `langchain-core`(`pip install 'motif-agent[langchain]'`)를, OpenAI 호환 모델 공급자 연동(`motif.agent.ext.providers.openai`)은 선택 의존성 `[openai]`를, 제품별 참고 코드(`examples/providers`·`examples/seams`)는 공급자별 선택 의존성(`[anthropic]`, `[gemini]`, `[mistral]`, `[cohere]`, `[bedrock]`, `[ollama]`)을, SDK 이음새의 OpenAI Agents SDK 사용은 선택 의존성 `openai-agents`(`[openai-agents]`)를, Claude Agent SDK 사용은 `claude-agent-sdk`(`[claude-agent-sdk]`)를, Ollama 다리는 `httpx`(`[ollama]`에 포함)와 Bedrock boto3 훅(`MediatedBoto`)은 `botocore`(`[bedrock]`)를, SQL 블록(`motif.agent.blocks.text_to_sql`, `motif.agent.blocks.query_sql`)은 선택 의존성 `sqlglot`(`pip install 'motif-agent[sql]'`, 검증 범위 `>=30,<31`)을 쓴다. `text_to_sql`의 정책 판정이 의존하는 sqlglot AST 인자 키는 `service.py`의 `*_KEY` 상수 한 곳에 모여 있고, `tests/blocks/test_text_to_sql_sqlglot_contract.py`가 여러 방언의 실제 파서 출력에서 그 키가 기대한 자리에 있음을 고정한다.
## 1. 목적과 현재 정체성

**목적:** 개발자가 원하는 방식(일반 Python, 표준 블록, 공급자 SDK, LangChain)으로 에이전트를 만들고, 그 안의 모든 외부 호출과 결과 송출에 같은 정책·검증을 꽂는다. 통제 계약은 `motif.agent.core` 한 곳에 두고, 연결 방식은 목적마다 하나씩 둔다.

| 만들고 싶은 것 | 연결 방식 | 통제가 꽂히는 곳 |
|---|---|---|
| 빠른 시작·시험용 모델 함수 | `Runtime.development(models={이름: 함수})` | 모델 호출(`MODEL_CALL`) |
| 표준 블록에 모델·검색·마스터·SQL 붙이기 | `motif.agent.blocks.repository`의 프로바이더, 모델은 `motif.agent.ext.providers`(OpenAI 호환 단순 호출). 다른 공급자는 `examples/providers`를 참고해 앱이 둔다 | 모델·조회 호출 |
| 공급자 SDK를 원래 방식 그대로(Claude tool runner·PTC, OpenAI Agents SDK, Gemini 자동 함수 호출, 서버 도구 등) | `motif.agent.bridge`(전송·프록시·도구 이음새와 `rules` 도우미)와 `examples/seams`(제품별 요청 검사기 참고 코드) | SDK의 HTTP 요청, 도구 실행, 송출 |
| LangChain·LangGraph 에이전트 | `motif.agent.ext.langchain` | 모델 호출, 도구 실행, 송출 |
| 우리 도구 | `@register`(`ctx.call`), 모델이 고른 이름으로 도구·블록·에이전트를 실행할 때는 `dispatch_tool` 블록 | 도구 실행(효과 저널·승인·노드 호출 범위) |
| 에이전트 loop | 에이전트 함수 안의 일반 Python 코드, 또는 SDK·LangGraph의 loop | loop 안의 각 호출 |

- 확장(`motif.agent.ext.*`)과 `motif.agent.bridge`는 `motif.agent.sdk`를 가져오지 않으므로 컨텍스트를 `motif.agent.core.effects.MediatedContext`(`run_id`·`invoke`·`call`)로 받고, 확정되지 않은 도구 결과는 모두 `motif.agent.core.effects.ToolOutcomeUnconfirmed` 하나로 잡힌다(`motif.agent.sdk.ToolOutcomeUnconfirmed`는 그 하위 클래스이자 `SdkError`). 어댑터의 JSON 인코딩은 `motif.agent.core.kernel.json_bytes` 하나이고, 도구 호출의 효과 ID 순번(`<run_id>:<이름>:<순번>`, 1부터)은 `motif.agent.core.effects.EffectIds` 하나이며, `bridge/tools.py`와 `ext/langchain.py`는 컨텍스트·이름마다 카운터를 하나 공유하는 `effect_ids_for(context, label)`로 얻는다. 확장이 이 계약을 다시 정의하면 `tests/conformance/test_architecture_fitness.py`가 실패한다.

- 에이전트는 평범한 `async` 함수다. 전용 클래스나 데이터 래퍼가 필요 없고, 데코레이터(`@agent`, `@block`, `@register`, `@verifier`)는 선택이다. 데코레이터 없이 `Context`를 직접 써도 같은 통제를 받는다.
- 프레임워크는 세 가지를 맡는다.
  - **계약:** 정책 레이어, 검증 차원 레지스트리, 경로 등록으로 무엇을 허용하고 무엇을 검증해야 하는지 선언한다.
  - **정적 분석(선택):** `motif.agent.ext.analyzer_facts`가 에이전트 코드의 호출을 읽고 `motif.agent.ext.analyzer`가 검증·송출 누락을 실행 전에 보고한다.
  - **런타임 강제:** 모든 관리 대상 호출이 중재 커널을 지나고, 송출은 송출 게이트가 Receipt로 다시 확인한다.
- 장기 설계 목표(Compiler, 범용 계약 모델 등)는 이 저장소에 구현되어 있지 않다. 이 문서는 현재 코드만 설명한다.

## 2. 지원 기능과 미지원 기능

| 지원 | 미지원 |
|---|---|
| 일반 Chat, 검증형 RAG, 승인 기반 외부 업무 실행 | OpenAI 호환 외 모델 공급자 연결의 유지보수(Claude·Gemini·Mistral·Cohere·Bedrock·Ollama는 `examples/providers` 참고 코드), 검색·벡터 저장소 구현(어댑터는 앱이 공급) |
| 검증기 교체·추가, 정책 레이어 결합, 실패 진단 | 주장 단위 부분 송출의 프레임워크 기능(예제의 앱 전략으로만 제공) |
| 효과 저널과 재시작 후 미확정 효과 처리(`ctx.call`) | 분산 실행, 다중 호스트, 격리 서명 서비스 |
| 서명된 정책 번들, 승인, 위임 증명, 정보 라벨, 환경 증적(선언 시) | API 서버, 세션, 오케스트레이션, 운영용 CLI, 배포 구성 |
| 정적 분석기와 런타임 구성 스냅숏 | 실모델 품질·비용 측정, 격리 통합 시험 |
| 감사 이벤트(JSONL·SQLite 저장소, OpenTelemetry 연결) | 감사 기록의 위변조 방지, 원격 감사 저장소 |
| 표준 블록(`motif.agent.blocks`) 22종과 짝·공용 검증기, 모델·검색·마스터·SQL 프로바이더 규약 | 공급자별 모델·검색·DB 구현, 기본 프롬프트·금칙어·패턴, 세션 저장소, 쓰기 SQL 실행, 실모델 정확도 측정 |
| 어댑터 안에서 만든 span의 연산 span 연결, 연산 ID로 찾는 요청·응답 녹화본(메모리·파일) | HTTP 클라이언트 계측 패키지, 녹화본 암호화 |
| LangChain 채팅 모델·도구의 경로 등록(`LangChainModel`·`LangChainTool` 값 객체 포함), 중재를 지나는 LangChain 모델·도구(LangGraph 그래프에서 사용) | LangGraph 전용 노드 포장, 토큰 단위 스트리밍, 표준 블록용 LangChain 프로바이더 |

## 3. 설치와 Quick Start

Python 3.12 이상이 필요하며 Linux·macOS에서 쓴다(`motif.agent.ext.fileio`가 POSIX 전용 모듈을 쓴다). 필수 의존성은 구조 뷰어 [motif-viewer](https://github.com/motif-agent/motif-viewer)(`motif.viewer`) 하나이고, 의존 방향은 `motif.agent → motif.viewer` 한쪽뿐이다.

### 설치

```bash
pip install motif-agent
```

```bash
uv add motif-agent
```

선택 기능은 extra로 설치한다. 여러 개는 쉼표로 잇는다(`pip install 'motif-agent[sql,otel]'`).

| extra | 설치되는 패키지 | 쓰는 곳 |
|---|---|---|
| `asymmetric` | `cryptography` | Ed25519 비대칭 서명 확장 `motif.agent.ext.asymmetric` |
| `otel` | `opentelemetry-api` | OpenTelemetry 확장 `motif.agent.ext.otel` |
| `otel-file` | `opentelemetry-api`, `opentelemetry-sdk` | span 파일 저장 `span_file_provider` |
| `postgres` | `psycopg[binary]` | Postgres 공유 효과 저널 `motif.agent.ext.effects_postgres` |
| `mcp` | `mcp`, `jsonschema` | 외부 MCP 서버 도구 `motif.agent.ext.mcp` |
| `langchain` | `langchain-core` | LangChain 확장 `motif.agent.ext.langchain` |
| `sql` | `sqlglot`(`>=30,<31`) | SQL 블록 `motif.agent.blocks.text_to_sql`, `motif.agent.blocks.query_sql` |
| `openai` | `openai`(`>=3.0`), `httpx2` | OpenAI 호환 모델 공급자 `motif.agent.ext.providers.openai` |
| `openai-agents` | `openai-agents`, `httpx2` | SDK 이음새로 OpenAI Agents SDK 사용 |
| `claude-agent-sdk` | `claude-agent-sdk`, `httpx2` | SDK 이음새로 Claude Agent SDK 사용 |
| `anthropic`, `gemini`, `mistral`, `cohere`, `bedrock`, `ollama` | 각 공급자 SDK(`anthropic>=1.0`, `google-genai>=3.0`)와 `httpx2`(`bedrock` 제외) | 공급자별 연결(`cohere`·`ollama`는 `httpx`도 설치, Bedrock 훅은 `botocore` 포함) |
| `pymupdf`, `docling` | `pymupdf`, `docling` | 문서 파싱 블록 `parse_document` |

설치를 확인한다.

```bash
python -c "import motif.agent.sdk, motif.viewer; print('ok')"
```

```bash
motif-agent --help
```

### Quick Start

아래 코드는 패키지만 설치된 환경에서 그대로 실행되며 `release`를 출력한다.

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

- 에이전트는 평범한 `async` 함수다. 모든 모델 호출은 `ctx.invoke`로 중재 커널을 지나고, 결과는 `ctx.release`가 송출 게이트에서 확인한 뒤 내보낸다.
- `Runtime.development(models={이름: 함수})`는 개발용 기본값(`SecurityConfig.development()`, 정책 계층 `development`)을 채워 `Runtime.local`을 부르는 진입 경로다. 모델 함수는 `(OperationKind.MODEL_CALL, 이름, MODEL_ACTION)` 경로에 등록된다. `runtime.security_report()`는 이 구성을 `SecurityPosture.DEVELOPMENT`로 보고하며 운영 보호 수준이 아니다.
- 실행은 `async with runtime.run(external_id) as ctx:`로만 연다. 블록이 끝난 실행의 `ctx`로 `invoke`·`call`·`verify`·`release`를 부르면 `RunNotActive`로 거부된다.

## 4. 예제

예제 에이전트, 공급자 연결 참고 코드(`examples/providers`·`examples/seams`), 배포(`examples/deploy`)와 docker compose 퀵스타트(`examples/quickstart`), 예제별 시험의 설명은 [examples 저장소 README](https://github.com/motif-agent/examples)에 있다. 이 절은 예제에 쓰인 SDK 사용법을 설명한다.

### 사용법 요약

- **모델 호출:** `ctx.invoke(OperationKind.MODEL_CALL, ...)`. 권한·정책·승인·송출 통제를 거치지만 효과 저널에는 기록하지 않는다.
- **도구 호출:** `ctx.call(resource, action, value, effect_id=...)`. 효과 저널에 기록되고 재시작 후 미확정 효과로 처리된다. `ctx.invoke`는 `TOOL_CALL`을 인가 전에 거부한다. 효과 ID는 같은 런타임 안에서 고유해야 한다. `Runtime.run`과 `NativeBackend`는 효과 ID를 실행별로 나누지 않으므로 실행마다 다른 값을 앱이 에이전트에 넘겨야 하고, `JournaledBackend`만 실행별로 나눠 준다. `examples/verified_rag_agent.py`는 효과 ID를 `f"{ctx.run_id}:search"`(실행 ID와 고정 단계 이름)로 만든다. 확실히 실행되지 않은 경우(`DefinitelyNotExecuted`, 디스패치 전 거부와 승인 거절 `DeniedBeforeDispatch`)만 FAILED이고, 어댑터 안에서 난 그 밖의 예외(`MediationDenied` 포함)는 UNKNOWN이다. 도구 호출이 취소되면 효과는 UNKNOWN으로 남고 감사에는 `operation.failed`(`cancelled`)가 남는다. 실행마다 다르고 같은 실행을 `JournaledBackend`로 재개하면 같은 값이 된다. 효과 ID는 감사 기록과 span 속성에 그대로 남으므로 앱이 고른 식별자에 데이터를 넣지 않는다는 감사 규칙을 따라 사용자 입력에서 만들지 않는다(짧은 입력은 해시해도 사전 대입으로 복원된다). 같은 `run_id`로 다시 실행하면 효과 저널이 이미 기록된 같은 효과 ID의 호출을 거부한다.
- **검증:** `await ctx.verify(dimension, value)`는 `Verdict`를 돌려준다. 검증기는 `async def verify(self, calls, subject, evidence)`를 구현하고 `Verdict` 또는 `VerificationResult(verdict, diagnostics)`를 돌려준다. 검증기가 예외를 던지면 `UNKNOWN`으로 기록하며, 취소(`asyncio.CancelledError`)는 Receipt 없이 그대로 전파된다.
- **검증기의 모델 호출:** LLM 판정기 같은 검증기는 인자로 받은 `calls.invoke(resource, action, value)`로 외부 모델을 부른다. 이 호출은 `ctx.invoke(OperationKind.MODEL_CALL, ...)`와 같은 경로로 커널을 지나므로 경로 등록·정책 규칙·권한·라벨·승인이 모두 적용되고, 등록되지 않은 경로는 거부된다. `calls.lookup(resource, action, value)`는 같은 방식으로 조회 경로(`OperationKind.INVOKE`)를 부른다. 마스터 조회처럼 읽기만 하는 확인에 쓴다. `calls`는 이 두 종류만 만들 수 있어 도구 호출(`TOOL_CALL`)이나 다른 종류는 할 수 없다. 조회 경로에 외부 변경 효과를 등록하면 저널 없이 실행되므로(10절) 조회 경로에는 읽기 전용 어댑터만 둔다. 규약은 `motif.agent.sdk.VerificationCalls`다.
- **송출:** `await ctx.release(value)`는 정책이 요구하는 검증을 송출 대상에 대해 다시 확인한다. 에이전트가 `verify`를 빼먹거나 검증 뒤 값을 바꾸면 송출 시점의 값이 다시 검증되며, 이때 빠진 Receipt도 같은 중재 `calls`를 받은 검증기를 기다려 발급한다. 실패는 답변 전체를 막는다(BLOCK, 정책이 허용하면 REVISE). FAIL과 UNKNOWN Receipt는 수명(5분)이 지나도 같은 실행·같은 값의 송출을 계속 막으며, 나중에 받은 PASS로 풀리지 않는다. 값을 고치면 새 값으로 다시 검증된다. 한 차원에 검증기가 둘 이상이면 FAIL과 UNKNOWN은 다른 검증기의 PASS로 덮이지 않는다. UNKNOWN(검증기 예외 포함)이 하나라도 있으면 그 차원은 `unknown:<차원>`으로 보류(ABSTAIN)되고, 사람 검토를 선언한 차원이면 HUMAN_REVIEW가 된다. 검증기를 기다린 뒤에는 송출 근거(정책·거부 사유)와 `policy_version`을 다시 읽는다. 그 사이 번들이 폐기·만료되면 그 사유로 BLOCK하고, 정책 버전이 바뀌면 새 정책으로 다시 판단해 새로 요구된 차원의 Receipt를 발급한다. 판단은 최대 3번(처음 1번과 다시 2번)이며 그래도 바뀌면 `policy_changed`로 BLOCK한다. Receipt는 대상 값에 대한 검증기 판정이고 어떤 차원을 요구할지는 송출 시점 정책이 정하므로, 번들 런타임의 Receipt는 번들 버전이 아니라 런타임 버전(`local-policy`)에 묶여 번들이 바뀌어도 다시 쓰인다.
- **시계:** `Runtime.local(clock=...)`은 시간대가 있는 `datetime`을 돌려주는 호출 가능 객체(`motif.agent.core.clock.Clock`)를 받는다. 넘기지 않으면 SECURE posture에서는 실제 UTC 시각(`wall_clock`)이고, 개발 posture(`Runtime.development` 포함)에서는 2026-01-01에 멈춘 `VirtualClock`이다. 결정적 시험이 필요하면 `clock=VirtualClock()`을 명시한다. 시간대가 없는 값을 돌려주는 시계는 `sdk/runtime.py: clock: ...`으로 거부한다. 장애 주입(`faults`)의 호출 거부·응답 유실과 `fidelity="remote"`의 결과 직렬화 검사는 어떤 시계에서도 동작한다. 지연(`FaultProfile.latency`)은 `fidelity="remote"`에서 `VirtualClock`을 앞으로 돌려 흉내 내므로, 그 조합에 다른 시계를 주면 `sdk/development.py: faults: latency ...`로 거부한다.
- **스트림 송출:** `VerifiedStream.for_context(sink, ctx)`는 조각을 모아 두었다가 `finish()`에서 `ctx.release`를 거친 내용만 내보낸다. 내보내는 것은 넣은 텍스트 그대로이며 JSON 인코딩이 아니다. 요구 차원이 없는 정책에서도 같은 경로를 지나므로 번들 만료·폐기, 감사 기록 실패가 그대로 적용되고 `release.decided`가 남는다. 게이트 없이 그대로 흘려보내려면 `VerifiedStream(sink, release_fn, requires_assurance=False)`를 직접 만든다.
- **연산 ID와 범위:** 관리 대상 연산(`ctx.invoke`, `ctx.call`, 검증기의 `calls.invoke`)마다 `Operation.operation_id`에 새 uuid4 hex가 붙고, `Operation.parent_operation_id`는 컨텍스트의 현재 범위 ID다(최상위는 `None`). 두 필드는 실어 나르기만 하며 payload 다이제스트·Permit 바인딩·승인 결속에 쓰이지 않는다. 모든 어댑터는 `async def (content: bytes, operation: Operation) -> bytes` 하나의 시그니처로 호출되므로(`motif.agent.core.kernel.Adapter`, `motif.agent.sdk.Adapter`) 커널에 직접 등록한 어댑터와 `Runtime.local(adapters=...)`의 어댑터가 모두 승인된 그 `Operation`을 받는다. `operation`이 필요 없는 어댑터는 쓰지 않고 무시한다. `json_adapter`가 만든 어댑터도 같은 시그니처이며 함수에는 JSON 값만 넘긴다. 검증기 실행마다 별도 검증 연산 ID가 생기고 그 부모는 컨텍스트 범위이며, 검증기의 모델 호출은 그 검증 연산을 부모로 갖는다.
- **범위 컨텍스트:** `ctx.scoped(operation_id)`는 같은 런타임·`run_id`·`principal`·Receipt 저장소를 공유하고 범위 ID만 다른 자식 컨텍스트를 돌려준다. 자식에서 발급한 Receipt는 부모의 `release`가 그대로 인정하며(실패 Receipt도 빠지지 않는다), 백엔드가 만든 컨텍스트의 자식도 같은 곳에 효과를 추적한다. 읽기 전용 속성 `ctx.run_id`, `ctx.principal`, `ctx.scope_operation_id`를 제공한다.
- **실패 진단:** 송출을 막은 차원의 진단이 `ReleaseResult.diagnostics`에 담긴다. `code`는 사용자에게 보여도 되고, `detail`은 검증기가 쓴 그대로이므로 운영자 전용이다. 진단은 Receipt 밖에 있으며 어떤 결정에도 쓰이지 않는다. 최대 10개, 필드당 200자로 자른다.
- **진단 보존:** 진단은 기본적으로 발급기 메모리에만 있다. `Runtime.local(diagnostic_records=...)`에 `put(key, value)`/`get(key)`를 가진 저장소(예: `motif.agent.ext.persistence.JsonRecordStore(디렉터리)`, 파일 권한 0600)를 주면 진단이 있는 Receipt마다 `code`·`target`·`detail`을 한 기록으로 남긴다. 기록 키는 Receipt 태그(감사 이벤트 `verification.completed`의 `receipt_id`)의 SHA-256 hex이며 진단이 없는 Receipt는 기록하지 않는다. 기록은 Receipt를 원장에 올리기 전에 쓰므로 쓰기가 실패하면 그 예외가 검증·송출 호출 밖으로 나오고 Receipt는 발급되지 않는다. `runtime.recall_diagnostics(receipt_id)`는 메모리, 그다음 저장소 순으로 찾아 재시작 뒤나 메모리 만료 뒤에도 감사 기록의 `receipt_id`로 상세를 돌려주고, 기록 형식이 어긋나면 `ValueError`(`core/receipt.py: diagnostic_records: ...`)를 낸다. `runtime.diagnostics_of(receipt)`와 `ReleaseResult.diagnostics`는 지금처럼 메모리만 본다. 저장소는 감사 기록과 별개인 운영자 전용 기록이라 감사 기록의 데이터 최소화 규칙은 그대로이며, 보존 기간과 삭제는 앱 책임이다. 보존 여부는 어떤 결정도 바꾸지 않는다.

### 데코레이터

`motif.agent.sdk`의 네 데코레이터는 얇은 포장이다. 새 정책 저장소·레지스트리를 만들지 않고, 꾸민 객체에 `NodeSpec`(`__agent_node__`, `node_id`는 `모듈.정규이름`)을 붙이며 `__wrapped__`로 원래 함수를 남긴다.

```python
@register("documents", "search")
async def search_documents(query: str) -> dict[str, Any]: ...


@block(role="retrieve")
async def draft_answer(ctx: Context, question: str) -> dict[str, Any]:
    found = await search_documents(ctx, f"{ctx.run_id}:search", question)
    ...


@agent(requires=["rag.citation_grounding"])
async def rag_agent(ctx: Context, question: str) -> ReleaseResult: ...


runtime = Runtime.local(..., agents=[rag_agent], registered=[search_documents], verifiers=[...])
```

- **`@agent(requires=[...])`(또는 `@agent`):** `Runtime.local(agents=[...])`가 `requires`를 `PolicyLayer(f"agent:{node_id}", required_dimensions=...)` 하나로 바꿔 호스트 레이어와 결합한다. 실행 시 컨텍스트의 유효 송출 정책이 `requires`를 포함하지 않으면 `SdkError`(`sdk/decorators.py: requires: ...`)로 거부한다. 정책은 런타임 전체에 적용되므로 `__wrapped__`로 본문을 직접 불러도 송출은 같은 정책으로 검증된다. 정책 번들을 쓰는 런타임에는 레이어를 결합하지 않으며(번들이 곧 정책) 실행 시 검사만 한다. `run.started`는 `runtime.run`에 들어갈 때, `run.completed`/`run.failed`는 `runtime.run` 블록을 나갈 때 남으며, `@agent`는 이미 열린 실행에 `run.started`를 다시 남기지 않는다.
- **`@block(grants=[...], role=None)`(또는 `@block`):** 새 연산 ID로 `ctx.scoped(...)`한 컨텍스트에서 본문을 실행하고 `block.started`/`completed`/`failed`를 남긴다. 그 뒤 `grants`의 차원마다 결과를 검증하며 PASS가 아니면(FAIL, 검증기 예외로 인한 UNKNOWN, 정책이 허용하더라도 NOT_APPLICABLE) `VerificationFailed(dimension, verdict, reason_codes)`를 던진다. `reason_codes`는 진단 코드뿐이다. Receipt는 공유 저장소에 남아 같은 값의 송출에 다시 쓰인다. `role`은 종류를 나타내는 짧은 문자열이며 프레임워크는 값을 해석하지 않는다. 블록 본문에서 `ctx.annotate(name, value)`를 부르면 그 블록의 `block.completed`/`block.failed` 이벤트 속성에 실린다. 이름과 값은 소문자로 시작하는 64자 이내의 코드(`[a-z][a-z0-9_.-]*`)만 되고 블록당 8개까지이며 `role`은 쓸 수 없다. 자유 문장이나 사용자 데이터가 감사 로그에 들어가지 않게 하려는 제한이다. 블록 밖에서 부르면 `SdkError`다.
- **`@register(resource, action, *, encode=None, decode=None, recovery=None)`:** 꾸민 `async` 함수 본문이 도구 구현이다. `Runtime.local(registered=[...])`가 `(TOOL_CALL, resource, action)` 경로의 어댑터로 등록한다(인자 이름→값의 JSON 바이트를 받아 `encode(결과)`의 JSON 바이트를 돌려준다). 공개 호출 형태는 `await 도구(ctx, effect_id, /, *args, **kwargs) -> R`이며 `mypy --strict`가 업무 인자와 반환 타입을 검사한다. 효과 ID는 반드시 넘겨야 한다. 내부적으로 `ctx.call`을 쓰므로 효과 저널을 거치고, CONFIRMED면 `decode`(없으면 JSON 값)를 돌려주고 아니면 `ToolOutcomeUnconfirmed(effect_id, state)`를 던진다. 인자가 구현과 맞지 않는 요청은 실행 전에 실패(FAILED)한다. 원래 구현은 `도구.implementation`이다. 같은 경로를 `adapters`와 `registered`에 함께 주면 거부된다.
- **`@register`를 `@agent`·`@block` 위에 겹치기:** `@register(resource, action)`을 `@agent`나 `@block`으로 꾸민 함수의 바깥에 쓰면 그 노드가 정책의 `Permission(resource, action)`을 갖는다. 호출 자체는 코드에서 리터럴로 하고, 노드에 들어가는 순간 래퍼가 유효 정책에 `Permission`을 물어 금지되었거나 `allowed_permissions` 밖이면 본문을 실행하기 전에 `MediationDenied("policy_denied")`로 거부한다. 정책 번들을 쓰는 런타임에서 번들이 없거나 유효하지 않으면 `no_policy_bundle`로 닫힌다. 감사에는 `operation.denied`가 남고 `target`은 `permission:<resource>.<action>`, `reason_code`는 거부 사유다. 같은 `(resource, action)`을 정책 레이어가 허용·금지로 선언하므로 `PolicyLayer`·번들의 병합 규칙(허용은 교집합, 금지는 합집합)이 그대로 적용된다. 허용 목록을 선언하지 않은 정책에서는 막지 않는다. 이 검사는 정책(`PolicyLayer`·번들)만 보고 주체별 권한 디렉터리·승인·효과 저널은 거치지 않는다. 도구 구현에 쓰는 `encode`·`decode`·`recovery`·`description`은 노드에 줄 수 없고(`SdkError`), 데코레이터 순서는 `@register`가 바깥이다. `NodeSpec.permission`에 실리고, 데코레이터 순서가 반대(`@register`가 안쪽)여서 도구가 `@agent`·`@block`에 들어오면 `SdkError`(`sdk/decorators.py: agent: ...`·`block: ...`)로 거부한다. 정적 분석기는 이 노드를 도구 호출로 읽지 않고 본문을 따라간다. 정책은 `calls`(노드가 부를 수 있는 연산 경로)와 별개로 노드 자체의 호출 가능 여부를 통제한다.
- **동기 함수 거부:** `@agent`·`@block`·`@register`는 `async def` 함수만 받는다. 동기 함수는 꾸밀 때 `SdkError`(`sdk/decorators.py: <데코레이터>: '<이름>' must be an async function (async def)`)로 거부한다.
- **`@verifier(dimension, *, verifier_id=None, version="1")`:** 함수를 `Verifier` 규약으로 맞춘다. `async def (calls, subject, evidence)`(중재 모델 호출 가능)와 규칙 기반 `def (subject, evidence)`를 모두 받는다. `verifier_id` 기본값은 함수 이름이다. 지금처럼 `verifiers=[...]`로 넘긴다.
- **호출 범위 `calls`:** `@agent`와 `@block`은 `calls=[(OperationKind, resource, action), ...]`로 그 노드가 부를 수 있는 경로를 선언한다. 선언하지 않으면(`None`) 제한하지 않는다. 빈 목록이면 어떤 경로도 부를 수 없다. 노드에 들어갈 때마다 범위가 컨텍스트에 쌓이고, `ctx.invoke`(모델·조회)와 `ctx.call`(도구, `@register` 포함)은 쌓인 범위를 **모두** 만족해야 한다. 그래서 안쪽 노드가 바깥 범위를 넓힐 수 없고, 범위를 선언하지 않은 블록(표준 블록 등)은 자신을 부른 노드의 범위를 그대로 따른다. 범위 밖 호출은 커널 인가 전에 `MediationDenied("node_scope")`로 거부되며 어댑터는 실행되지 않고, 도구 호출은 효과 저널에 기록되지 않는다. 감사에는 `operation.denied`(`reason_code`가 `node_scope`)가 남는다. 검증기의 `calls.invoke`/`calls.lookup`은 블록 결과를 판정하는 별도 주체라 노드 범위를 받지 않는다. 선언은 `NodeSpec.calls`(`frozenset[Route] | None`)에 실린다. 경로가 `(OperationKind, 비어 있지 않은 resource, 비어 있지 않은 action)`가 아니면 꾸밀 때 `SdkError`(`sdk/decorators.py: calls: ...`)다. 이 검사는 SDK 컨텍스트에서 하므로 앱 코드가 커널이나 어댑터를 직접 부르는 경우는 막지 못한다(7절의 신뢰 경계와 같다).
- **범위 상속:** 범위는 교집합으로 쌓인다.
  - 범위를 선언하지 않은 노드는 범위를 더하지 않아 바깥 범위를 그대로 따른다. 그래서 같은 미선언 블록이 부르는 곳에 따라 허용되거나 거부될 수 있다.
  - 안쪽 노드의 선언 중 바깥 범위 밖의 경로는 그 경로로 실행하면 쓸 수 없다. 바깥과 겹치는 경로가 없으면 아무것도 부를 수 없다. 매니페스트가 이를 `scope_conflict`로 알린다.
  - 범위는 노드마다 만든 컨텍스트 사본에만 쌓인다. 같은 `ctx`로 여러 블록을 동시에 실행해도 서로 섞이지 않고, 블록이 끝난 뒤의 `ctx`에는 블록 범위가 남지 않는다. 블록 안 컨텍스트를 잡아 둔 클로저는 블록 밖에서 실행해도 그 범위를 유지한다.
  - **한계:** `__wrapped__`로 원래 본문을 직접 부르면 그 노드 자신의 범위는 적용되지 않는다. 바깥 노드의 범위는 그대로 적용된다(`requires`와 같은 구조). `tests/sdk_nodes/test_call_scope.py`가 이 동작을 고정한다.
- **`description`:** 네 데코레이터 모두 `description="..."`을 받는다. 사람이 읽는 설명이며 `NodeSpec.description`과 매니페스트 노드의 `description`에 실리고 뷰어의 노드 상세에 보인다. 감사 이벤트에는 싣지 않는다. 내용은 검증하지 않는다. 표준 블록을 감싼 앱 블록에 `role`을 표준 블록과 같게 두고 `description`에 바꾼 내용을 적으면, 매니페스트의 연결선(앱 블록 → 표준 블록)과 함께 어떤 블록의 변형인지 볼 수 있다.
- **정책이 다른 에이전트:** 유효 정책이 다른 에이전트는 별도 `Runtime`으로 실행한다. 정적 레이어로 만든 런타임의 `runtime.policy_version`은 `local-policy:<레이어 구성 digest 16자>`(레이어가 없으면 `local-policy`)이고 레이어 순서와 무관하다. Receipt는 이 버전에 묶이므로 구성이 다른 런타임의 Receipt는 `POLICY_MISMATCH`로 거부된다. 정책 번들을 쓰면 감사 이벤트의 버전은 번들 라벨을 따른다. 영속 저장소(효과 저널, 상태 로그, 승인 장부, 재생방지 로그)는 배타 `flock`을 잡으므로 런타임마다 다른 파일을 써야 하며, 다른 런타임이 연 파일을 열면 `JournalLocked` 등으로 거부된다.
- `runtime.components`는 어댑터(도구 포함), 검증기, 정책 레이어(에이전트 레이어 포함), 에이전트, `@register`로 등록한 도구 함수(`components.registered`)를 담는다. 정적 분석기는 `@register` 호출을 해당 경로의 `ctx.call`로 읽는다.

### 감사 이벤트

모든 발행은 `motif.agent.sdk.audit.AuditEmitter` 한 곳을 지난다. 이벤트마다 순서는 (1) `trace_link`가 있으면 trace/span ID 연결(예외는 무시하고 ID 없이 진행), (2) `AuditSink.append`, (3) `observers` 통지(예외는 무시)다. `Runtime.local(audit=..., observers=..., trace_link=...)`로 공급한다.

- **필드:** `event_id`(uuid4 hex), `timestamp`(UTC 실제 시계. 런타임의 가상 시계와 별개이며 `Runtime.local(audit_clock=...)`으로 바꿀 수 있다), `event_type`, `run_id`, `agent_id`(에이전트 함수 이름 또는 백엔드 등록 이름), `principal_id`(요청자 ID), `node_id`, `operation_id`, `parent_operation_id`, `target`(경로 `kind:resource.action`, 차원, `release`, `policy`), `policy_version`(`runtime.policy_version`), `decision`, `reason_code`, `trace_id`/`span_id`, `replayed`, `attributes`.
- **데이터 최소화:** payload, 프롬프트, 모델 응답, 도구 인자, 자격 증명, 예외 메시지, 진단 `detail`과 진단 `target`은 담지 않는다. 실패 사유는 거부 사유 코드, 예외 클래스 이름, 진단 `code`뿐이다. 단 앱이 고른 식별자(`run_id`, `effect_id`, 노드 이름)는 그대로 기록되므로 여기에 데이터를 넣지 않는다.

| 이벤트 | 발행 시점 | SECURE에서 기록 실패 시 |
|---|---|---|
| `run.started` | `runtime.run` 진입 시(컨텍스트마다 한 번), 백엔드는 에이전트 실행 직전에 발행 | `runtime.run` 진입이 `AuditWriteFailed`로 실패해 실행이 열리지 않는다. 백엔드는 에이전트를 실행하지 않고 FAILED |
| `operation.authorized` | 커널 실행 가드(디스패치 직전, 다른 가드 뒤). `ctx.invoke`·`ctx.call`·검증기 모델 호출 모두. `ctx.call`에서는 효과 저널이 `dispatched`를 먼저 기록한 뒤(실행 직전 선기록) 이 이벤트가 남으므로 타임라인에서 `effect.transitioned:dispatched`가 앞선다 | 가드가 `audit_unavailable`로 거부. `ctx.call`은 FAILED(확실히 미실행) |
| `operation.denied` / `completed` / `failed` | 인가·실행이 `MediationDenied`로 거부되면 denied(사유 코드), 어댑터 반환 후 completed, 예외면 failed(예외 클래스, 취소는 `cancelled`). `ctx.call`은 결과 상태로 판단(FAILED→`effect_failed`, UNKNOWN→`unknown_outcome`) | 결과가 확정된 뒤 `AuditWriteFailed`를 던진다. 성공으로 바뀌거나 재시도되지 않는다 |
| `effect.transitioned` | 효과 저널 전이마다(`decision`=새 상태, `effect_id`) | `intent_recorded`·`authorized`는 예외로 디스패치를 막는다. 이후 상태는 결과 확정 뒤 `ctx.call`이 `AuditWriteFailed`를 던진다. 실행 문맥 밖의 전이(`reconcile`, `recover`, `JournaledBackend.recover_interrupted`)는 저널 전이를 기록한 뒤 호출자에게 `AuditWriteFailed`를 던진다. `recover`는 미완료 효과를 모두 전이한 뒤 첫 실패를, `recover_interrupted`는 실행을 INTERRUPTED로 표시한 뒤 그 실패를 던진다 |
| `approval.consumed` | 승인 장부 소비 직후, 실제 어댑터 디스패치 전 | 디스패치하지 않는다(FAILED). 소비한 승인은 소비된 채로 남는다 |
| `verification.completed` | Receipt 발급마다(`target`=차원, `decision`=판정, `verifier_id`·`verifier_version`·`receipt_id`, `diagnostic_codes`=진단 `code`를 발급 순서대로 쉼표로 이은 값이며 진단이 없으면 빈 문자열). 연산 ID는 검증 연산, 부모는 범위 | `AuditWriteFailed`. 그 Receipt는 저장소에 들어가지 않는다 |
| `release.decided` | `release`가 돌려주기 전(결정, 사유, 요구 차원 목록). `policy_version`은 판단에 쓴 정책 버전 | `ReleaseResult(BLOCK, None, "audit_unavailable")` |
| `policy.changed` | 정책 번들 라벨이 바뀔 때(시작 시 포함, `run_id`는 `runtime`) | 기록될 때까지 새 디스패치 거부. 디스패치 직전 가드가 현재 정책의 `policy.changed`를 다시 기록해 보고, 성공하면 새 번들 없이도 풀린다 |
| `block.*`, `run.completed`/`run.failed` | `@block`, `runtime.run` 종료, `NativeBackend`·`JournaledBackend`. `run.completed`의 결정은 `runtime.run`에서는 마지막 `ctx.release` 결과의 결정(송출이 없으면 `completed`), 백엔드에서는 에이전트 반환값이 `ReleaseResult`면 그 결정, 아니면 `completed`. `run.failed`의 `reason_code`는 예외 타입 이름이고, 취소(`asyncio.CancelledError`)는 `cancelled`다 | 결과가 확정된 뒤 `AuditWriteFailed`. `JournaledBackend`는 종료 이벤트를 먼저 기록한 뒤 실행 기록을 끝난 상태로 저장한다. 기록이 실패하면 실행을 INTERRUPTED로 저장하고 던지므로 같은 요청은 끝난 결과 대신 `RunNotFinished`를 받고, `resume`이 에이전트를 다시 실행해(효과는 재생) 종료 이벤트를 다시 기록한다. `NativeBackend`는 결과를 저장하지 않으므로 저장된 결과를 돌려주는 경로가 없다 |

- **posture별 실패 정책(추가 `allow_*` 없음):** SECURE는 `AuditSink`가 필수이고(없으면 `sdk/security.py: audit: required ...`) 위 표대로 닫힌다. DEVELOPMENT는 저장소가 선택이며 실패해도 막지 않는다. `security_report()`의 `Protection.AUDIT`는 저장소가 있으면 ACTIVE, 없으면 NOT_DECLARED, DEVELOPMENT에서 기록이 실패한 뒤에는 DISABLED(`audit_write_failed`)다. SECURE에서 실패가 있었으면 ACTIVE에 `audit_write_failed` 설명이 붙으며, 기록이 실패한 단계는 모두 거부되었거나 호출자에게 예외로 알려졌다는 뜻이다. `AuditWriteFailed`는 `SdkError`이자 `AuditUnavailable`이다.
- **백엔드 결과:** `NativeBackend`·`JournaledBackend`는 `ReleaseResult`를 돌려주는 에이전트를 받는다. 송출되면 출력은 송출된 내용이고, 보류되면 출력 없이 FAILED(`HUMAN_REVIEW`면 REVIEW_REQUIRED)이며 오류는 `release withheld: <결정>: <사유>`다. 결과가 확정되지 않은 효과가 남았거나 재생할 확정 결과를 잃은 실행은 예외로 끝나도 REVIEW_REQUIRED다. `JournaledBackend`도 노드(`@agent`·`@block`)의 `calls=` 범위를 강제한다.
- **재생:** `JournaledBackend`가 재개 실행에서 저널의 결과를 재생한 효과는 `replayed=True`인 `operation.completed`/`failed`로 남고 `operation.authorized`는 없다. 재개한 실행의 `run.started`에는 `resumed=true` 속성이 붙는다. 실행 문맥 밖의 저널 전이(`recover_interrupted`, `reconcile`)는 `run_id` `runtime`으로 남는다.
- **저장소:** `motif.agent.ext.audit_jsonl.JsonlAuditSink`(추가 전용 JSONL, `flock`, 기본 `fsync`; `read_audit_log`·`events_for_run`으로 읽는다. ID가 uuid4라 중복 `event_id`를 검사하지 않는다)와 `motif.agent.ext.audit_sqlite.SqliteAuditSink`(SQLite WAL, `event_id` 유일 제약).
- **OpenTelemetry:** `motif.agent.ext.otel.OtelBridge`를 `trace_link`와 `observers`에 함께 넘기면 감사 기록의 `trace_id`/`span_id`가 내보낸 span과 일치한다. 감사 기록과 결정은 브리지에 의존하지 않으며 브리지가 예외를 던져도 바뀌지 않는다. `Runtime.local`에 등록한 어댑터와 `@register` 본문이 실행되는 동안에는 그 연산의 span이, `@block` 본문이 실행되는 동안에는 그 블록의 span이, `@agent` 본문이 실행되는 동안에는 실행 루트 span(`agent.run`)이 현재 span이 된다. 활성화는 `AuditEmitter.trace_scope(run_id, unit_id)` 한 곳에서 한다. 그래서 어댑터 안에서 쓰는 HTTP 클라이언트에 OpenTelemetry 계측을 붙이면 URL·상태 코드·응답 시간을 담은 HTTP span이 `agent.operation` span의 자식으로 이어진다. HTTP 계측 자체는 앱이 설치하며 이 저장소는 제공하지 않는다(`opentelemetry-instrumentation-httpx`로 연결되는 것을 `tests/otel/test_http_instrumentation.py`가 확인한다). 어댑터가 던진 예외의 메시지는 이 활성화로 span에 기록되지 않는다. `trace_link`에 `activate(run_id, operation_id)`가 없거나 예외를 던지면 어댑터와 블록·에이전트 본문은 span 없이 그대로 실행된다(규약은 `motif.agent.core.audit.TraceScope`).
- **콜트리(앱 함수·프롬프트):** 감사 로그는 관리 대상 경계(실행·블록·모델·도구 호출·검증·송출)만 남기고, 일반 Python 함수와 프롬프트는 남기지 않는다. 이것들을 콜트리에 남기려면 함수에 `motif.agent.ext.otel.observe`를 붙인다. `@observe(name=None, *, attributes=None, capture_input=True, capture_output=True, redact=None, max_chars=4096, tracer_provider=None)`는 동기·비동기 함수를 하나의 span으로 감싼다. 이름은 기본값이 함수 이름이고, `attributes`는 고정 속성(예: `prompt.name`, `prompt.version`)이다. 인자는 `ctx` 매개변수를 뺀 이름→값 JSON으로 `input.value`에, 반환값은 `output.value`에 넣는다. JSON이 아닌 값은 `repr`로 바꾸고, `redact`(문자열→문자열)를 거친 뒤 `max_chars`자(끝은 `…`)까지만 남긴다. 기록에 실패하면 경고만 남기고 함수는 그대로 실행한다. 함수가 예외를 던지면 span을 오류로 표시하되 설명에는 예외 이름만 쓰고 메시지는 남기지 않는다. `tracer_provider`를 주지 않으면 블록·에이전트·어댑터 본문 안에서는 그 본문을 활성화한 `OtelBridge`의 tracer를 쓰고(그래서 프레임워크 span과 같은 곳에 같은 trace로 저장된다), 밖에서는 OpenTelemetry 전역 tracer를 쓴다. **`observe`가 남기는 값은 암호화하지 않으며 span을 내보내는 곳으로 그대로 나간다.** 민감한 함수는 `capture_input=False`·`capture_output=False`나 `redact`를 쓴다. 운영에서 한꺼번에 끄려면 `OtelBridge(capture_bodies=False)`를 쓴다: 그 브리지가 활성화한 본문 안의 `observe`는 `tracer_provider`를 따로 줬어도 입력·출력을 남기지 않고 이름·시간·고정 속성만 남긴다.
- **관리 대상 호출의 본문(`record_calls`):** `@agent`·`@block`·`@register`·`ctx.invoke`·`ctx.call`은 따로 표시하지 않아도 감사 이벤트로 span이 된다. `@observe`는 그 밖의 일반 함수에만 붙인다. 모델 호출과 `@register` 도구 호출의 요청·응답 본문까지 콜트리에 남기려면 `OtelBridge(record_calls=True, redact=None, max_value_chars=4096)`를 쓴다. 런타임은 `trace_link`가 `motif.agent.core.audit.TraceExchange`(`record_exchange(run_id, operation_id, request, response, failure)`)를 구현하면, 어댑터를 부를 때마다 그 연산의 span이 현재인 상태에서 어댑터가 받은 요청 바이트(호출 값의 정규 JSON)와 돌려준 응답 바이트를 넘긴다. 브리지는 이것을 그 연산의 span(`agent.operation <경로>`)에 `input.value`·`output.value`로 붙이고, `redact`를 거친 뒤 `max_value_chars`자까지만 남긴다. 어댑터가 예외를 던지면 요청과 예외 이름(`agent.call.failure`)만 남기고 메시지는 남기지 않는다. 기본값은 꺼져 있고, `capture_bodies=False`면 `record_calls=True`여도 남기지 않는다. 기록이 실패해도 경고만 남기고 호출 결과는 바뀌지 않는다. 감사 이벤트에는 여전히 본문이 없다. 저널이 재생한 도구 호출처럼 어댑터를 부르지 않은 호출은 본문이 없다.
- **감사 로그와 콜트리를 따로 저장:** 감사 로그는 감사 저장소(`JsonlAuditSink` 등)에, 콜트리는 OpenTelemetry span으로 따로 남긴다. 파일로 남기려면 `OtelBridge(tracer_provider=span_file_provider("spans.jsonl"))`를 쓴다. `span_file_provider(path)`는 span이 끝날 때마다 `SpanFileExporter`로 한 줄에 span 하나(OpenTelemetry SDK의 `ReadableSpan.to_json`에서 `trace_id`·`span_id`·`parent_id`·링크 ID 앞의 `0x`를 뗀 JSON, `span_line`)를 덧붙이는 `TracerProvider`를 돌려준다. 파일은 0600으로 만들고, 그룹·다른 사용자에게 열린 파일이나 쓰기 실패는 경고와 함께 그 span을 버린다(실행은 계속된다). 콜트리는 버려도 되는 관측 기록이라 감사 로그처럼 fail-closed가 아니고, fsync·위변조 탐지도 하지 않는다. 감사 이벤트의 `trace_id`·`span_id`가 span 파일의 `context.trace_id`·`context.span_id`와 문자열 그대로 같아서 두 파일을 `grep` 하나로 이어 볼 수 있다. Langfuse·Tempo 같은 백엔드로 보내려면 이 대신 앱이 OTLP 내보내기를 단 `TracerProvider`를 넘긴다.
- **공유 효과 저널(`motif.agent.ext.effects_postgres`, `[postgres]`):** `PostgresEffectJournal(dsn, *, owner_id, lease_seconds=30, max_listed=1000, renew_interval_seconds=None)`는 `EffectJournal` 계약(`begin`·`append`·`state_of`·`meta_of`·`history`·`unfinished`)을 Postgres 두 테이블(`agent_effects`: 효과마다 한 행, `agent_effect_transitions`: 전이 기록)로 구현해 여러 프로세스·Pod가 함께 쓴다. `begin`은 기본 키 충돌로 전역에서 한 번만 성공하고(나머지는 `IllegalTransition`), `append`는 그 행을 `SELECT ... FOR UPDATE`로 잠근 한 트랜잭션 안에서 `LEGAL_TRANSITIONS`를 검사해 동시에 두 결과를 쓰면 하나만 남긴다. 미완료 상태(`intent_recorded`·`authorized`·`dispatched`)의 효과는 마지막으로 쓴 소유자와 lease 만료 시각(DB의 `now()` 기준이라 Pod 시계 차와 무관)을 가진다. 다른 소유자의 lease가 살아 있으면 `append`를 `IllegalTransition`(`... is held by <소유자> ...`)으로 거부하고, `unfinished()`는 자기 것과 lease가 끝난 것만 최대 `max_listed`개 돌려준다. 그래서 한 Pod의 `recover()`가 다른 Pod의 진행 중 효과를 건드리지 않는다. 끝난 상태로 가면 소유자를 비우므로, lease가 끝난 뒤 다른 Pod가 `unknown`으로 정리한 효과에 원래 Pod가 늦게 `confirmed`를 쓰는 것은 허용된다(사실 그대로이고 허용된 전이다). 반면 다른 Pod가 이미 다시 잡았으면 거부한다. `renew_leases()`는 자기 미완료 효과의 lease를 늘린다. 미완료 효과가 있는 동안에는 백그라운드 스레드가 `renew_interval_seconds`(기본 `lease_seconds / 3`, `lease_seconds`보다 작아야 한다)마다 이를 불러 lease를 유지하고, 미완료 효과가 없어지면 멈춘다. DB 오류는 `JournalUnavailable`(`ext/effects_postgres.py: <오류 종류>`)이다. 연결 하나를 락으로 직렬화하는 동기 호출이다. 파일 저널의 앵커처럼 롤백을 막는 장치는 없으므로, DB를 PITR로 되돌리면 복원 시점 뒤에 확정된 효과를 처음 보는 것으로 다시 실행할 수 있다. 복원 뒤에는 그 기간의 요청 ID를 다시 받지 않도록 운영 절차로 막아야 한다. `tests/persistence/test_effect_journal_contract.py`가 메모리·파일·Postgres 저널에 같은 계약 시험을 돌린다. Postgres 시험은 `AGENT_TEST_POSTGRES_DSN`이 있을 때만 돈다.
- **감사 outbox(`motif.agent.ext.audit_outbox`):** 원격 감사 저장소가 느리거나 내려가도 실행이 그 왕복을 기다리지 않게 한다. `OutboxAuditSink(log, max_pending_bytes=...)`는 경로를 가진 로컬 감사 저장소(`JsonlAuditSink`)를 감싸, 기록 전에 미전송 바이트(파일 크기 − 옮긴 위치)가 상한 이상이면 쓰지 않고 `AuditUnavailable`(`ext/audit_outbox.py: append: ...`)로 거부한다. 로컬 기록은 감싼 저장소가 fsync하므로 fail-closed는 그대로다. `OutboxShipper(path, insert, batch_size=500, rotate_bytes=16MiB, max_read_bytes=8MiB)`의 `ship_once()`는 옮긴 위치(`<파일>.shipped`)부터 완성된 줄만 최대 `batch_size`개 읽어 `insert(records)`(감사 레코드 dict 목록)에 넘기고, 성공한 뒤에만 위치를 옮긴다. 그래서 `insert` 실패나 위치 기록 전 장애 뒤에는 같은 배치를 다시 보내며, 받는 쪽은 `event_id`로 중복을 버려야 한다. 끝나지 않은 마지막 줄은 기다리고, JSON이 아닌 줄은 경고와 함께 격리 파일(`<파일>.quarantine`)로 옮긴다. `ship_once()`는 잠금 파일(`<파일>.ship-lock`)로 한 번에 하나만 돌고, 기록된 위치가 줄 경계가 아니면 `AuditUnavailable`로 멈춘다. 다 옮긴 파일이 `rotate_bytes` 이상이면 로컬 기록과 같은 잠금을 잡고 위치를 0으로 먼저 기록한 뒤 파일을 자른다. 이 순서라서 회전 중 장애가 나도 다시 보낼 뿐 뒤 기록을 건너뛰지 않는다. 기록된 위치가 파일보다 크면 처음부터 보낸다.
- **요청·응답 본문:** 감사 이벤트에는 본문도 다이제스트도 없다. 본문이 필요하면 `motif.agent.ext.replay.Recorder`로 어댑터를 감싼다. `Recorder(vault, ledger, clock, label=..., call_id=current_operation_id)`로 만들면 녹화본의 `call_id`가 감사 이벤트의 `operation_id`와 같아져 `vault.read(reader, operation_id)`로 그 호출의 요청·응답 바이트를 찾는다. `motif.agent.sdk.current_operation_id()`는 관리 대상 호출 안에서만 값을 돌려주고 밖에서는 `None`이며, 이때 녹화본은 `<label>-<순번>`으로 남는다. 금고는 메모리(`RecordVault`)와 디렉터리(`FileRecordVault(directory, clock, retention, readers)`) 두 가지다. 둘 다 보존 기간이 지나면 읽히지 않고 허용된 `reader`만 읽는다. 파일 금고는 디렉터리를 0700, 녹화본 파일을 0600으로 만들고, `purge_expired()`를 불러야 만료된 파일이 지워진다. 파일 이름에는 `call_id`가 들어가지 않으며, 내용이 다이제스트와 맞지 않는 파일은 `RecordingCorrupt`로 거부한다. 조회는 디렉터리 전체를 읽으므로 대량 보관용이 아니다. 대신 `FileRecordVault(max_recordings=10000, max_recording_bytes=8MiB)`가 개수와 한 건의 크기를 묶는다. 한 건이 크면 쓰기 전에 거부하고, 가득 차면 만료된 파일을 지운 뒤에도 자리가 없을 때 `VaultCapacityExceeded`로 거부한다. `store`와 `purge_expired`는 락으로 직렬화되지만 같은 디렉터리를 여러 프로세스가 동시에 쓰는 경우는 막지 않는다. **본문은 암호화하지 않는다.** 사용자 입력이 그대로 들어 있으므로 금고의 위치·독자·보존 기간은 앱이 정한다.

### 결과 관측(`result_observers`)

감사 이벤트에는 값이 없다. 평가처럼 블록이 실제로 돌려준 값과 송출 후보가 필요한 곳은 `Runtime.local(result_observers=[...])`에 관찰자를 넣는다. 관찰자는 `observe_result(observation: ResultObservation) -> None`을 가진 객체이며 `motif.agent.sdk`의 `ResultObserver`(Protocol), `ResultObservation`, `ResultKind`로 공개된다.

| 관측 지점 | `kind` | 시점 | 채워지는 필드 |
|---|---|---|---|
| `@block` 본문이 값을 돌려줌 | `block` | `block.completed` 직후, `grants` 검증 전 | `value`(블록 반환값), `operation_id`·`parent_operation_id`(`block.*` 이벤트와 같다), `node_id`, `agent_id`, `run_id` |
| `ctx.release(value)` | `release` | 송출 결정이 `release.decided`로 기록된 뒤 | `value`(송출 후보), `decision`, `reason_code`, `diagnostic_codes`(송출을 막은 차원의 진단 `code`), `parent_operation_id`, `node_id`, `agent_id`, `run_id` |

- **복사본:** 관찰자마다 `copy.deepcopy`한 값을 받는다. 관찰자가 값을 바꿔도 블록의 반환값이나 송출 결과는 바뀌지 않고 다른 관찰자의 값에도 영향이 없다. 복사할 수 없는 값(예: 잠금 객체)은 그 관찰자에게 전달되지 않는다.
- **격리:** 관찰자가 예외를 던져도 무시하며 실행 결과와 다른 관찰자에는 영향이 없다. 블록이 예외를 던지면 관측하지 않는다(`block.failed` 이벤트로 알 수 있다). `grants` 검증에서 거부된 블록의 값도 검증 전에 관측된다.
- **값 형식:** 값은 `Decimal`, 날짜, 데이터클래스 같은 원래 파이썬 객체이며 JSON으로 바꾸지 않는다. 변환은 관찰자가 한다.
- **SECURE에서는 거부:** 블록 반환값과 송출 후보가 중재 경계 밖으로 나가므로 SECURE 구성에서 `result_observers`를 넘기면 `SecurityConfigurationError`(`sdk/runtime.py: result_observers: ...`)다. 개발용 구성에서만 쓴다. `security_report()`에는 항목이 없다. 관찰자에서 예외가 발생하면 실행은 계속되고, 관찰 값이나 예외 내용을 포함하지 않는 경고를 남긴다.
- **데이터 최소화와 별개:** 감사 이벤트의 데이터 최소화는 이 기능과 무관하게 유지된다. 관찰자가 받은 값을 어디에 두는지는 앱이 책임진다.
- 같은 감사 이벤트의 `operation_id`로 요청·응답 녹화본(`motif.agent.ext.replay.Recorder`)과 관측값을 묶을 수 있다.

### LangChain·LangGraph 연결(`motif.agent.ext.langchain`)

LangChain 모델·도구를 런타임 경로에 등록하는 쪽과, LangChain·LangGraph 코드 안에서 중재를 지나는 모델·도구를 쓰는 쪽을 함께 제공한다. LangGraph는 이 모듈이 가져오지 않으며, 아래 중재 모델·도구를 노드 안에서 그대로 쓴다.

```python
from motif.agent.ext.langchain import LangChainModel, LangChainTool, MediatedChatModel

HANDBOOK = LangChainTool(search_handbook, "handbook", "search")


@agent(requires=["langgraph.no_secrets"])
async def handbook_agent(ctx: Context, question: str) -> ReleaseResult:
    search = HANDBOOK.mediated(ctx)
    model = MediatedChatModel(ctx, "chat-model").bind_tools([search])
    ...  # StateGraph에 model과 ToolNode([search])를 노드로 둔다
    return await ctx.release({"answer": final_text})


runtime = Runtime.development(
    agents=[handbook_agent],
    verifiers=[no_secrets],
    providers=[LangChainModel("chat-model", ChatOpenAI(...)), HANDBOOK],
)
```

- **`LangChainModel(resource, model)`:** `route`(`(OperationKind.MODEL_CALL, resource, "complete")`)와 `adapter`(`chat_model_adapter(model)`)를 가진 값 객체다. `Runtime.development(providers=[...])`에 넣거나 `Runtime.local(adapters={p.route: p.adapter for p in ...})`로 등록한다. 컨텍스트 쪽은 같은 `resource`로 `MediatedChatModel(ctx, resource)`를 만든다.
- **`LangChainTool(tool, resource, action)`:** `route`(`(OperationKind.TOOL_CALL, resource, action)`)와 `adapter`(`tool_adapter(tool)`)를 가지며, `mediated(ctx)`가 같은 도구·경로로 `mediated_tool(ctx, tool, resource, action)`을 돌려준다. 등록과 컨텍스트 쪽 포장이 한 값에서 나오므로 경로 문자열을 두 곳에 적지 않는다. 효과 ID 규칙은 `mediated_tool`과 같다.
- 두 값 객체는 아래 함수를 묶을 뿐이며, 경로를 직접 적는 등록(`adapters={(OperationKind.MODEL_CALL, "chat-model", "complete"): chat_model_adapter(...)}`)과 아래 함수도 그대로 쓸 수 있다.
- **`chat_model_adapter(model)`:** LangChain `BaseChatModel`을 모델 경로 어댑터로 바꾼다. 요청 내용은 OpenAI 형식 메시지 목록(`messages`)이고 선택적으로 `tools`(함수 스키마), `tool_choice`, `stop`을 담는다. 응답은 OpenAI 형식 assistant 메시지 하나이며 도구 호출이 그대로 왕복한다. 토큰 사용량 같은 응답 메타데이터는 담지 않는다.
- **`tool_adapter(tool)`:** LangChain `BaseTool`을 도구 경로(`TOOL_CALL`) 어댑터로 바꾼다. 요청이 JSON 객체가 아니거나 인자 스키마에 없는 이름이 있거나 스키마 검증에 실패하면 실행 전에 `DefinitelyNotExecuted`로 거부되어 효과가 FAILED로 끝난다. 결과는 JSON으로 바꿀 수 있어야 한다.
- **`MediatedChatModel(ctx, resource)`:** LangChain 채팅 모델 규약을 따르며 호출마다 `ctx.invoke(OperationKind.MODEL_CALL, resource, "complete", ...)`를 지난다. 따라서 경로 등록·정책·권한·라벨·승인·감사가 모두 적용되고 등록되지 않은 경로는 모델 실행 전에 거부된다. 비동기 인터페이스만 중재하며 동기 `invoke`는 `NotImplementedError`다. `astream`은 중재된 응답 하나를 한 조각으로 돌려준다. `bind_tools(tools, tool_choice=...)`는 도구 스키마를 요청에 싣고, 그 밖의 바인딩 옵션(`bind(temperature=...)`, `parallel_tool_calls` 등)은 실어 나를 수 없으므로 `TypeError`로 거부한다. 모델 설정은 어댑터에 넘기는 LangChain 모델에서 정한다.
- **`mediated_tool(ctx, tool, resource, action)`:** 원래 도구의 이름·설명·인자 스키마를 가진 LangChain 도구를 돌려주며 호출마다 `ctx.call`로 효과 저널을 지난다. 효과 ID는 `<run_id>:<도구 이름>:<순번>`이고 순번은 컨텍스트와 도구 이름마다 1부터 세며(`effect_ids_for`), 같은 실행에서 같은 도구를 두 번 감싸도 카운터를 공유해 ID가 겹치지 않는다. `JournaledBackend`로 재개하면 호출 순서가 같을 때만 같은 ID가 되어 재생된다. 결과가 CONFIRMED가 아니면 `ToolOutcomeUnconfirmed(effect_id, state)`를 던진다.
- **컨텍스트 규약:** `ctx`는 core의 `MediatedContext`로 받고, 확정되지 않은 도구 결과는 core의 `ToolOutcomeUnconfirmed`(메시지는 `ext/langchain.py: tool: ...`)를 던진다(1절).
- **송출:** LangGraph 그래프의 결과는 `ctx.release`를 거쳐야 검증된다. 그래프가 만든 중간 메시지는 송출 게이트를 지나지 않는다.
- `tests/langchain/test_langgraph_agent.py`가 `LangChainModel`·`LangChainTool`을 `Runtime.development(providers=...)`에 등록하고 `StateGraph`·`ToolNode`로 만든 그래프에서 모델 호출 두 번과 도구 호출 한 번이 모두 감사 이벤트로 남고, 검증에 실패한 답은 막히는 것을 확인한다.

### 모델 공급자 연동(`motif.agent.ext.providers`, `examples/providers`)

프레임워크가 유지하는 것은 공통 규약 `motif.agent.ext.providers.contract`와 OpenAI 호환 호출·임베딩 `motif.agent.ext.providers.openai`뿐이다. OpenAI 호환 API는 Azure OpenAI·vLLM·Ollama의 `/v1` 등도 함께 받는다. Anthropic·Gemini·Mistral·Cohere·Bedrock·Ollama 네이티브 모듈은 `examples/providers/`의 참고 코드이며 같은 규약(`contract.py`)을 쓴다. 제품·SDK 변경에 맞춘 갱신은 약속하지 않는다.

공급자 연동은 **단순 LLM API 호출(요청 하나 → 응답 하나)만** 맡는다. 공급자 SDK가 제공하는 그 밖의 기능(tool calling, 에이전트 loop, PTC, 서버 쪽 도구·검색·코드 실행, MCP, 스트리밍, 여러 후보 응답, 캐시·배치 등)은 이 계층에 들이지 않는다. 이 목록은 예시이며, 기준은 "한 번의 요청과 한 번의 응답을 바꾸지 않는 생성 설정인가"다.

연결 방식 선택은 1절의 표를 따른다.

- **허용 목록 방식:** 각 공급자 모듈은 단순 호출의 생성 설정만 `PLAIN_COMPLETION_OPTIONS`·`PLAIN_EMBEDDING_OPTIONS`로 연다(예: 온도, 최대 토큰, 정지 문자열, 시드, 응답 형식, 추론 강도, 안전 설정, 임베딩 차원). 그 밖의 키는 SDK에 있더라도 `TypeError`(`<모듈 경로>: options: [...] are not settings of a plain model call; ...`)로 거부한다. 막을 기능을 나열하지 않으므로 SDK에 새 기능이 생겨도 저절로 열리지 않는다.
- **시험:** `tests/providers/test_provider_boundary.py`가 설치된 SDK의 실제 인자 목록(메서드 시그니처, Gemini 설정 모델 필드, Bedrock 서비스 모델)을 읽어, 허용 목록이 실제 인자인지와 나머지 인자가 모두 거부되는지를 7개 공급자의 호출·임베딩마다 확인한다. 스트리밍·후보 수·도구·서버 도구·`extra_body` 같은 알려진 부가 기능이 허용 목록에 들어가면 실패한다.

모든 공급자를 한 방향으로 연결한다: **공식 SDK 클라이언트(직접 만들거나 `<공급자>_client(...)`) → `<공급자>_completion(client, model, options=None)` → `ModelProvider(이름, complete)` → `Runtime.development(providers=[...])`**(직접 구성은 `Runtime.local(adapters={p.route: p.adapter})`). 모델을 쓰는 표준 블록에는 이 `ModelProvider`를 `model=`로 넘긴다. 호출은 프로바이더 경로를 지나므로 경로 등록·정책·권한·감사가 그대로 적용된다.

```python
from anthropic import AsyncAnthropic
from openai import AsyncOpenAI

from motif.agent.blocks.repository.model import ModelProvider
from examples.providers.anthropic import anthropic_completion
from motif.agent.ext.providers.openai import openai_completion, openai_embedding

claude = ModelProvider("support-llm", anthropic_completion(AsyncAnthropic(), "claude-opus-5-5"))
gpt = ModelProvider("draft-llm", openai_completion(AsyncOpenAI(), "gpt-5"))
embedder = ModelProvider("embedder", openai_embedding(AsyncOpenAI(), "text-embedding-3-small"))
runtime = Runtime.development(providers=[claude, gpt, embedder])
```

| 모듈 | 진입점 | 선택 의존성 |
|---|---|---|
| `motif.agent.ext.providers.openai` | `openai_completion(AsyncOpenAI, model, options=None)`, `openai_embedding(...)`, `openai_client(...)` | `[openai]` |
| `examples.providers.anthropic` | `anthropic_completion(AsyncAnthropic, model, max_tokens=16000, options=None)`, `anthropic_client(...)` | `[anthropic]` |
| `examples.providers.gemini` | `gemini_completion(genai.Client, model, options=None)`, `gemini_embedding(...)`, `gemini_client(...)` | `[gemini]` (`google-genai`) |
| `examples.providers.mistral` | `mistral_completion(Mistral, model, options=None)`, `mistral_embedding(...)`, `mistral_client(...)` | `[mistral]` (`mistralai>=3.9`) |
| `examples.providers.cohere` | `cohere_completion(AsyncClientV2, model, options=None)`, `cohere_embedding(...)`, `cohere_client(...)` | `[cohere]` |
| `examples.providers.bedrock` | `bedrock_completion(bedrock-runtime 클라이언트, model, options=None)`, `bedrock_client(...)` | `[bedrock]` (`boto3`) |
| `examples.providers.ollama` | `ollama_completion(AsyncClient, model, options=None)`, `ollama_embedding(...)`, `ollama_client(...)` | `[ollama]` |

- **같은 모양:** 모든 공급자 모듈은 `<공급자>_completion`과 선택적으로 `<공급자>_embedding`만 공개하고, 둘 다 `(client, model, *, options=None, ...)`를 받아 `Completion`을 돌려준다. 여기에 더해 모든 모듈은 클라이언트 팩토리 `<공급자>_client(*, base_url=None, api_key=None, timeout_seconds=60)`를 공개한다. 키워드 전용 인자 세 개만 받아 그 공급자의 공식 SDK 클라이언트를 돌려주므로, 앱은 설정값(주소·키·제한 시간)만으로 클라이언트를 만들고 SDK를 직접 가져오지 않아도 된다. `timeout_seconds`가 0 이하이면 `<모듈 경로>: timeout_seconds: must be positive`(`contract.py`의 `positive_timeout` 한 곳)로 거부한다. `base_url`이 없으면 SDK 기본 주소, `api_key`가 없으면 SDK 기본 동작(환경 변수 등)을 따른다. 공급자마다 SDK 인자로 옮기는 방식은 다음과 같다: OpenAI·Anthropic·Cohere는 `base_url`·`api_key`·`timeout`(초), Gemini는 `HttpOptions(base_url, timeout=밀리초)`, Mistral은 `server_url`·`timeout_ms`(밀리초), Ollama는 `host`와 `api_key`가 있을 때만 `Authorization: Bearer <키>` 헤더, Bedrock은 `bedrock-runtime` 클라이언트의 `endpoint_url`과 연결·읽기 제한 시간이다. Bedrock은 AWS 자격 증명으로 서명하므로 `api_key`를 주면 `examples/providers/bedrock.py: api_key: ...`로 거부하고, 리전과 자격 증명은 AWS 환경 설정을 따른다. `tests/providers/test_provider_boundary.py`가 7개 모듈 모두에 이 모양과 아래 경계를 확인한다. OpenAI 호환 모듈은 `ext/providers/`에, 나머지 여섯은 `examples/providers/`에 있고, 둘 밖에는 공급자 모듈을 두지 않는다.
- **공통 규약(`providers/contract.py`):** 요청·응답 처리를 한 곳에서 한다. `instruction`은 시스템 프롬프트가 되고(비어 있으면 보내지 않는다), 사용자 메시지는 `{"input": ..., "parameters": ...}` JSON 문자열이다. 블록이 `parameters`에 싣는 라벨·스키마 같은 정보를 모델이 함께 본다. 응답 문자열이 JSON 객체이면(```` ```json ```` 울타리 허용) 그 객체를, 아니면 `{"text": 응답}`을 돌려준다. 따라서 `generate`는 산문 응답을 그대로 쓰고, JSON을 기대하는 블록은 계약 밖 응답을 자기 예외로 거부해 `attempts`만큼 다시 묻는다. 공급자가 토큰 수를 주면 선택 키 `usage`(`input_tokens`·`output_tokens`)를 채운다. `contract.py`는 표준 라이브러리만 쓰고, 공급자 모듈은 SDK 호출만 맡아 JSON 직렬화와 옵션 검사를 직접 하지 않는다.
- **임베딩:** OpenAI·Gemini·Mistral·Cohere·Ollama는 `embed_texts`의 요청(문자열 목록)을 받아 `{"vectors": [...]}`를 입력 순서대로 돌려준다. 문자열 목록이 아니면 호출 전에 `ValueError`다. Claude는 임베딩 API가 없고, Bedrock은 모델마다 요청 형식이 달라 제공하지 않는다.
- **거절:** 공급자가 거절·안전 차단·가드레일 개입을 알리면 답으로 돌려주지 않고 `ModelRefused`(`<모듈 경로>: reply: ...`, `contract.py`의 한 클래스)를 던진다. OpenAI는 `message.refusal`, Claude는 `stop_reason == "refusal"`, Gemini는 프롬프트 차단과 안전 계열 종료 사유, Cohere는 `ERROR`·`TIMEOUT`, Bedrock은 `guardrail_intervened`·`content_filtered`다. Mistral은 SDK에 차단 종료 사유가 없고 Ollama 연동은 종료 사유를 해석하지 않아, 둘은 거절을 던지지 않는다.
- **추가 옵션:** 허용 목록 안의 `options`만 SDK 호출에 그대로 넘긴다(`{"response_format": {"type": "json_object"}}`, `{"output_config": {"effort": "low"}}` 등). 프로바이더가 정하는 키(`model`, `messages`, Claude의 `system`·`max_tokens` 등)는 `TypeError`(`<모듈 경로>: options: reserved keys ...`)로 거부한다. Mistral SDK 메서드는 알 수 없는 인자를 받지 않으므로 `options` 키가 SDK 인자 이름과 같아야 한다.
- **Bedrock:** boto3는 동기라 `asyncio.to_thread`로 Converse API를 부른다. 자격 증명과 리전은 넘기는 클라이언트에서 정한다.
- **경계:** 공급자 모듈은 `motif.agent.sdk`·`motif.agent.blocks`를 가져오지 않으며 요청을 `instruction`·`input`·`parameters`를 가진 구조적 타입(`ModelRequestLike`)으로 받는다. SDK를 가져오는 모듈은 해당 공급자 하나뿐이고, SDK가 없으면 설치 안내가 담긴 `ImportError`(`<모듈 경로>: <패키지>: package is not installed; ...`)다. 시험(`tests/providers/`)은 SDK에 가짜 HTTP 전송(Bedrock은 `botocore` Stubber)을 끼워 네트워크 없이 요청 본문과 응답 처리를 확인한다.
- **LangChain과의 관계:** 이미 LangChain 모델 객체를 쓰는 앱은 위 `motif.agent.ext.langchain`의 `LangChainModel`로 연결한다. LangChain 없이 공급자 SDK를 직접 쓰는 경우는 이 절의 방식 하나다.

### SDK 이음새(`motif.agent.bridge`, `examples/seams`)

`motif.agent.bridge`는 외부 SDK·프로세스의 실행 경계를 중재 커널에 잇는 장치를 모은 패키지다. 의존은 `motif.agent.core`와 표준 라이브러리(와 전송 라이브러리 `httpx2`·`httpx`·`botocore`)뿐이고 `motif.agent.sdk`·`motif.agent.blocks`·`motif.agent.ext`를 가져오지 않는다(`tests/bridge/test_bridge_boundary.py`). 경계는 세 종류다: 함수 경계(`tools.py`), 통신 경계(`transport.py`·`transport_httpx.py`·`bedrock_boto.py`), 프로세스 경계(`proxy.py`·`claude_agent.py`). 제품에 묶이지 않는 기계 장치만 유지한다: 모델 이음새 `transport.py`(`MediatedHttp`)·`transport_httpx.py`, 도구 이음새 `tools.py`, 요청 검사 공통 규칙 `rules.py`, Claude Agent SDK용 `proxy.py`·`claude_agent.py`, boto3 훅 `bedrock_boto.py`(`MediatedBoto`), 제품을 모르는 규칙 엔진 `ruleset.py`·`ruleset_json.py`·`ruleset_recorder.py`, 공통 계약 `contract.py`(`RequestRefused`·`Inspect`·`HTTP_ACTION`). 제품별 요청 검사기(`anthropic_requests`·`openai_requests`·`azure_requests`·`vllm_requests`·`gemini_requests`·`ollama_requests`·`bedrock_requests`·`converse_requests`)는 `examples/seams/`의 참고 코드이며 유지보수를 약속하지 않는다. 새 제품·새 SDK 기능을 위한 요청 규칙은 프레임워크가 아니라 앱이 선언한다. 앱은 `motif.agent.bridge.rules`의 `check_fields`·`check_server_tools`·`checked_body`·`require_fields`·`allowed`·`refusal`로 `Inspect` 함수를 짜서 `MediatedHttp(origins=..., inspect=...)`에 넘기며, 예제 검사기는 그 작성 예다. 아래 설명 중 검사기 항목은 모두 이 참고 코드의 현재 동작이다.

공급자 SDK를 감싸지 않고 원래 방식 그대로 쓰면서, SDK가 열어 둔 이음새에 우리 정책과 검증을 꽂는다. SDK가 loop와 기능을 쥐고, 우리는 세 군데에만 들어간다.

```python
from anthropic import AsyncAnthropic, beta_async_tool

from examples.seams.anthropic import ANTHROPIC_ORIGINS, anthropic_requests
from motif.agent.bridge.rules import require_fields
from motif.agent.bridge.tools import mediated_function
from motif.agent.bridge.transport import HTTP_ACTION, MediatedHttp

CLAUDE = MediatedHttp(
    "support-llm",
    origins=ANTHROPIC_ORIGINS,
    inspect=anthropic_requests(
        server_tools={"web_search": require_fields("allowed_domains")},
        betas=frozenset({"message-threads-2026-08-12"}),
        fields=frozenset({"thread"}),
    ),
)


@agent(requires=[NO_PHONE], calls=[CLAUDE.route, (OperationKind.TOOL_CALL, "weather", "lookup")])
async def weather_agent(ctx: Context, question: str) -> ReleaseResult:
    client = AsyncAnthropic(http_client=CLAUDE.client(ctx))  # 모델 이음새
    lookup = beta_async_tool(mediated_function(ctx, weather))  # 도구 이음새
    runner = client.beta.messages.tool_runner(
        model=MODEL,
        max_tokens=512,
        tools=[lookup],
        messages=[{"role": "user", "content": question}],
    )
    final = await runner.until_done()  # loop는 SDK가 돈다
    return await ctx.release({"answer": text_of(final)})  # 출력 이음새


runtime = Runtime.development(
    providers=[CLAUDE], registered=[weather], agents=[weather_agent], verifiers=[no_phone]
)
```

| 수준 | 해당 기능 | 이음새 | 통제 |
|---|---|---|---|
| 행동 단위 | 클라이언트 도구, tool runner·PTC·Agents SDK `Runner`·Gemini 자동 함수 호출이 부르는 도구 | 도구 이음새 | 호출마다 인가·노드 호출 범위·승인·효과 저널·라벨·감사 |
| 요청 단위 | 서버 도구(웹 검색·페치, 코드 실행, MCP 커넥터), 베타 기능, Files·배치 같은 다른 엔드포인트 | 모델 이음새의 요청 검사기 | 요청에 켠 기능을 허용 목록으로 허용·거부. 공급자 안의 개별 행동은 통제하지 못한다 |
| 결과 단위 | 모든 기능의 최종 답 | 출력 이음새(`ctx.release`) | 요구 검증 차원, BLOCK·REVISE·사람 검토, 송출 라벨 |

- **모델 이음새 `MediatedHttp(resource, *, origins, transport=None, inspect=None)`:** `client(ctx)`가 돌려주는 `httpx2.AsyncClient`를 SDK의 `http_client`로 넘긴다. SDK가 보내는 요청(재시도 포함)은 하나하나 `ctx.invoke(MODEL_CALL, resource, "http")`를 지나므로 인가·정책·노드 호출 범위·라벨·승인·감사가 적용된다. 경로는 `route`, 어댑터는 `adapter`이며 `Runtime.development(providers=[...])`로 등록한다. `origins`(필수)는 보낼 수 있는 상류 목록(`scheme://host[:port]`, 경로 없음, 기본 포트는 정규화)이며, 그 밖의 scheme·호스트·포트로 가는 요청은 어댑터 안에서 보내기 전에 `RequestRefused`(`bridge/transport.py: origin: … is not an allowed upstream`)로 거부한다. `seam.allows(url)`로 확인할 수 있다. 예제의 `examples/seams/*`에 `ANTHROPIC_ORIGINS`·`OPENAI_ORIGINS`·`GEMINI_ORIGINS`·`OLLAMA_ORIGINS`·`bedrock_origins(region)`이 있다. 중재 payload에는 요청 식별자·origin(`scheme://host:port`)·메서드·경로(쿼리를 뺀, 인코딩이 유지된 원래 경로이며 `bedrock_boto`와 같다. 검사기는 필요하면 모델 이름 구간만 `unquote`한다)·베타 헤더 값·JSON 본문·쿼리 파라미터(`query`: 보낸 순서대로의 `[이름, 값]` 목록, 같은 이름의 반복과 빈 값 포함)만 들어가고, API 키가 든 헤더는 들어가지 않는다. 실제 전송은 커널이 부르는 어댑터가 원래 요청을 꺼내 `transport`(기본은 `HTTPS_PROXY`·`NO_PROXY` 환경 변수를 따르는 `httpx2` 전송)로 보낸다. JSON이 아닌 본문(파일 업로드 등)과 키가 중복되거나 `NaN` 같은 상수가 든 JSON 본문은 `RequestRefused`(`bridge/transport.py: body: ...`)로 보내지 않는다. 응답 본문은 다 받은 뒤 SDK에 돌려주므로 스트리밍 요청도 한 번에 도착한다.
- **요청 검사기 `anthropic_requests(server_tools=..., paths=..., betas=..., fields=...)`:** 어댑터 안(중재 경계 안)에서 본문을 보내기 전에 검사한다. 허용 목록 방식이라 모르는 것은 모두 거부한다.
  - 경로는 `/v1/messages`만 허용(`paths`로 넓힌다).
  - `anthropic-beta` 헤더 값은 `betas`에 선언한 것만 허용한다.
  - 쿼리 파라미터는 이름이 `beta`인 것만 허용한다(Claude Code CLI가 `/v1/messages?beta=true`로 보낸다). 값은 검사하지 않는다.
  - 본문 필드는 기본 필드와 단순 호출 계층의 허용 목록, `fields`로 선언한 것만 허용한다.
  - 서버 도구(이름에 버전이 붙은 `type`)는 `server_tools`에 이름(버전 제외)으로 선언한 것만 허용하고, 선언한 검사 함수(`require_fields(...)`, `allowed()`)를 통과해야 한다. 검사 함수와 경로·쿼리·본문·서버 도구 검사의 공통 규칙은 `bridge/rules.py` 한 곳에 있고 공급자 검사기가 함께 쓴다. `checked_body(module, described, path_allowed, *, query_keys=frozenset())`는 경로 다음에 `check_query`로 쿼리 파라미터 이름을 검사하므로, `query_keys`에 선언하지 않은 이름이 하나라도 있으면 `<module>: query: [...] are not allowed query parameters`로 거부한다. 쿼리가 없는 요청은 그대로 통과한다. `require_fields`의 거부 메시지는 `bridge/rules.py: tools: ...`다. `code_execution`을 허용하면 `container`가, `mcp`를 허용하면 `mcp_servers`가 열리고 MCP 서버마다 검사 함수를 부른다.
  - 거부는 `RequestRefused`(`examples/seams/anthropic.py: <대상>: ...`)이며 공급자에게 보내지 않고 감사에 `operation.failed`(`RequestRefused`)로 남는다. Anthropic SDK에는 연결 오류(`APIConnectionError`)로 보인다.
  - 예: SDK 2.14의 `tool_runner`는 베타 헤더 `message-threads-2026-08-12`와 본문 필드 `thread`를 쓰므로, 선언하지 않으면 거부된다. 새 SDK 기능은 선언해야 쓸 수 있다.
- **도구 이음새 `mediated_function(ctx, tool)`:** `@register` 도구의 원래 함수 시그니처·설명을 그대로 가진 `async` 함수를 돌려준다. SDK(`beta_async_tool` 등)가 스키마를 그대로 읽고, 호출은 `tool(ctx, effect_id, ...)`로 `ctx.call`을 지난다. 효과 ID는 `<run_id>:<resource>.<action>:<순번>`이고 순번은 컨텍스트와 도구마다 1부터 세며, 같은 도구로 함수를 여러 번 만들어도 카운터를 공유해 겹치지 않는다. 결과가 문자열이 아니면 JSON 문자열로 돌려준다. 노드 호출 범위 밖 도구는 실행되지 않으며, SDK가 그 예외를 도구 오류 결과로 바꿔 loop를 이어 가도 감사에는 `operation.denied`(`node_scope`)가 남는다.
- **OpenAI 요청 검사기 `openai_requests(server_tools=..., paths=..., fields=...)`:** OpenAI 클라이언트 SDK와 OpenAI Agents SDK(`openai-agents`, 선택 의존성 `[openai-agents]`)가 보내는 요청을 같은 방식으로 검사한다.
  - 경로는 `/v1/responses`와 `/v1/chat/completions`만 허용한다(`paths`로 바꾼다). JSON 본문이 있는 다른 엔드포인트(임베딩, Files 등)는 경로에서 거부된다.
  - 본문 필드는 엔드포인트마다 따로 본다. Responses는 생성 설정(`max_output_tokens`, `reasoning`, `text` 등)과 도구·스트리밍·메타데이터 필드, Chat Completions는 단순 호출 계층의 허용 목록(`providers.openai.PLAIN_COMPLETION_OPTIONS`)과 `messages`다. 서버 쪽 상태나 실행을 쓰는 필드(`previous_response_id`, `conversation`, `background`, 저장된 `prompt` 등)와 후보 수 `n`은 기본으로 거부하며, 쓰려면 `fields`에 선언한다.
  - `function`·`custom` 도구는 클라이언트에서 실행되어 도구 이음새가 통제하므로 검사하지 않는다. 그 밖의 도구(`web_search`, `file_search`, `code_interpreter`, `mcp`, `image_generation`과 로컬 기기에서 실행되는 `computer_use_preview`·`local_shell`·`shell`·`apply_patch` 등)는 `server_tools`에 선언해야 한다. 날짜가 붙은 `type`(`web_search_preview_2025_03_11`)은 날짜를 뺀 이름으로 선언한다. Chat Completions의 `web_search_options`는 `web_search`를 허용해야 열린다.
  - OpenAI SDK는 `RequestRefused`를 연결 오류로 바꾸지 않고 그대로 올린다. 그래서 재시도하지 않는다.

```python
from agents import Agent, OpenAIResponsesModel, RunConfig, Runner, function_tool
from openai import AsyncOpenAI

from examples.seams.openai import OPENAI_ORIGINS, openai_requests
from motif.agent.bridge.rules import require_fields

GPT = MediatedHttp(
    "support-llm",
    origins=OPENAI_ORIGINS,
    inspect=openai_requests(server_tools={"mcp": require_fields("allowed_tools")}),
)


@agent(requires=[NO_PHONE], calls=[GPT.route, (OperationKind.TOOL_CALL, "weather", "lookup")])
async def weather_agent(ctx: Context, question: str) -> ReleaseResult:
    model = OpenAIResponsesModel("gpt-5", AsyncOpenAI(http_client=GPT.client(ctx)))  # 모델 이음새
    lookup = function_tool(mediated_function(ctx, weather))  # 도구 이음새
    assistant = Agent(name="weather", instructions=PROMPT, model=model, tools=[lookup])
    result = await Runner.run(assistant, question, run_config=RunConfig(tracing_disabled=True))
    return await ctx.release({"answer": str(result.final_output)})  # 출력 이음새
```

- **Gemini 요청 검사기 `gemini_requests(server_tools=..., methods=..., fields=...)`:** `google-genai` SDK(`[gemini]`)가 보내는 요청을 검사한다. 이음새 클라이언트는 `genai.Client(http_options=types.HttpOptions(httpx_async_client=SEAM.client(ctx)))`로 넘긴다.
  - 경로는 모델 이름이 들어간 생성 엔드포인트만 허용한다. Gemini API(`/v1`·`/v1beta`·`/v1alpha` + `/models/<모델>:<메서드>`)와 Vertex AI(`/v1/projects/…/locations/…/publishers/google/models/<모델>:<메서드>`) 형식이고, 메서드는 `generateContent`·`streamGenerateContent`다(`methods`로 넓힌다). `countTokens`·`embedContent`·캐시·파일 엔드포인트는 거부된다.
  - 쿼리 파라미터는 `alt`만 허용한다(SDK가 스트리밍을 `:streamGenerateContent?alt=sse`로 요청한다). 값은 검사하지 않는다.
  - 본문 필드는 `contents`·`systemInstruction`·`tools`·`toolConfig`·`generationConfig`·`safetySettings`만 허용한다. `cachedContent`·`labels` 같은 필드는 `fields`에 선언해야 한다.
  - `generationConfig` 안의 키도 검사한다. 단순 호출 계층의 허용 목록(`examples.providers.gemini.PLAIN_COMPLETION_OPTIONS`)을 camelCase로 바꾼 것만 허용하고, 후보 수(`candidateCount`)·출력 형식(`responseModalities`)·음성(`speechConfig`) 같은 설정은 `fields`에 선언해야 한다. 이름은 SDK가 보내는 camelCase로 적는다.
  - 도구 항목의 `functionDeclarations`는 클라이언트에서 실행되어 도구 이음새가 통제하므로 검사하지 않는다. 그 밖의 키(`googleSearch`·`codeExecution`·`urlContext`·`fileSearch`·`googleMaps`·`computerUse` 등)는 Python 필드 이름(`google_search`, `code_execution`, `url_context` 등)으로 `server_tools`에 선언해야 한다. 한 항목에 여러 서버 도구가 있으면 모두 선언해야 하고, `mcpServers`는 `mcp`로 선언하며 서버마다 검사 함수를 부른다. 검사 함수에는 SDK가 보내는 camelCase 값이 그대로 간다(`require_fields("timeRangeFilter")`).
  - Google GenAI SDK도 `RequestRefused`를 바꾸지 않고 그대로 올린다.

```python
from google import genai
from google.genai import types

from examples.seams.gemini import GEMINI_ORIGINS, gemini_requests
from motif.agent.bridge.rules import allowed

GEMINI = MediatedHttp(
    "support-llm",
    origins=GEMINI_ORIGINS,
    inspect=gemini_requests(server_tools={"google_search": allowed()}),
)


@agent(requires=[NO_PHONE], calls=[GEMINI.route, (OperationKind.TOOL_CALL, "weather", "lookup")])
async def weather_agent(ctx: Context, question: str) -> ReleaseResult:
    client = genai.Client(
        http_options=types.HttpOptions(httpx_async_client=GEMINI.client(ctx))
    )  # 모델 이음새
    config = types.GenerateContentConfig(tools=[mediated_function(ctx, weather)])  # 도구 이음새
    reply = await client.aio.chats.create(model="gemini-2.5-flash", config=config).send_message(
        question
    )
    return await ctx.release({"answer": reply.text or ""})  # 출력 이음새
```

- **Gemini에서 지킬 것:** 이음새는 비동기 클라이언트만 넘기므로 `client.aio`로만 부른다. 동기 호출(`client.models.generate_content` 등)은 SDK가 자기 HTTP 클라이언트를 따로 만들어 중재를 지나지 않는다. Live API(`client.aio.live.connect`)는 웹소켓이라 이음새가 닿지 않는다. 파일 업로드는 JSON 본문이 아니므로 모델 이음새가 거부한다.
- **Agents SDK에서 지킬 것:**
  - 모든 `Agent`(핸드오프 대상 포함)에 이음새 클라이언트로 만든 모델 객체(`OpenAIResponsesModel`·`OpenAIChatCompletionsModel`)를 넘긴다. 모델 이름 문자열을 넘기거나 모델을 생략하면 SDK가 기본 클라이언트를 직접 만들어 중재를 지나지 않는다.
  - 트레이싱을 끈다(`RunConfig(tracing_disabled=True)` 또는 `set_tracing_disabled(True)`). Agents SDK의 트레이스 내보내기는 자기 `httpx2.Client`로 `api.openai.com/v1/traces/ingest`에 직접 보낸다. 그래서 환경에 `OPENAI_API_KEY`가 있으면 모델 입출력과 도구 결과가 이음새를 거치지 않고 나간다.
  - Agents SDK의 가드레일·세션(`SQLiteSession` 등)은 이음새가 다루지 않는다. 송출 판단은 `ctx.release`의 검증 차원으로, 상태 기록은 앱의 `@register`로 한다.
- **Azure OpenAI·vLLM 검사기:** `AsyncAzureOpenAI`와 `AsyncOpenAI(base_url=<vLLM 서버>)`도 OpenAI와 같은 방식으로 `http_client=MediatedHttp(...).client(ctx)`를 넘긴다. 두 검사기는 `openai.py`의 본문 키 표와 서버 도구 판별(`server_tools_of`)을 가져다 쓴다.

```python
AZURE = MediatedHttp(
    "llm",
    origins=["https://my-resource.openai.azure.com"],
    inspect=azure_requests(deployments=frozenset({"gpt-prod"})),
)
client = AsyncAzureOpenAI(
    azure_endpoint=..., api_version=..., api_key=..., http_client=AZURE.client(ctx)
)

VLLM = MediatedHttp(
    "llm", origins=["http://vllm:8000"], inspect=vllm_requests(models=frozenset({"Qwen/Qwen3-8B"}))
)
client = AsyncOpenAI(base_url="http://vllm:8000/v1", api_key="EMPTY", http_client=VLLM.client(ctx))
```

  - `azure_requests(server_tools=, deployments=, fields=)`는 `/openai/deployments/<배포>/chat/completions`, `/openai/responses`와 `/openai/v1/` 변형만 허용한다. 임베딩·completions·파일·어시스턴트 등은 경로에서 거부한다. `deployments`를 주면 배포 이름(chat은 경로, responses는 본문 `model`)이 목록에 있어야 한다. 호스티드 도구는 `server_tools`로, `previous_response_id`·`conversation`·`background`·`prompt`·`data_sources` 같은 서버 상태·검색 필드는 `fields`로 선언해야 통과한다.
  - `vllm_requests(server_tools=, models=, prefix=, fields=)`는 `/v1/chat/completions`·`/v1/completions`·`/v1/responses`만 허용한다. `tokenize`, 임베딩, `/v1/load_lora_adapter`, `/v1/unload_lora_adapter`, `/reset_prefix_cache` 같은 관리 엔드포인트는 경로에서 거부한다. `top_k`·`min_p`·`repetition_penalty`·`min_tokens`·`stop_token_ids`·`guided_json`·`guided_choice` 같은 일반 생성 설정은 기본 허용하고, 비용을 키우는 필드(`n`, `best_of`, `use_beam_search`), 프롬프트·템플릿을 바꾸는 필드(`chat_template`, `chat_template_kwargs`, `add_generation_prompt`, `continue_final_message`, `echo`), 문법·정규식 필드(`guided_regex`, `guided_grammar`, `guided_decoding_backend`, `structured_outputs`), 서버 상태 필드(`priority`, `cache_salt`, `request_id`, `kv_transfer_params`, `logits_processors`, `vllm_xargs`)는 `fields`로 선언해야 한다. vLLM은 LoRA 어댑터를 모델 이름으로 고르므로 `models`가 어댑터 선택 통제를 겸한다. 게이트웨이 접두사가 있으면 `prefix`로 준다.
  - `azure_requests`는 쿼리 파라미터 `api-version`만 허용한다(Azure SDK가 항상 붙인다). 이름만 검사하고 값(API 버전)은 검사하지 않는다.
  - **한계:** 검사기는 호스트를 보지 않는다. 보낼 호스트는 이음새의 `origins`로 제한한다. vLLM 필드 분류는 OpenAI 호환 서버 API를 기준으로 한다. 목록에 없는 필드는 기본 거부다. `motif.agent.ext.providers.openai.openai_completion`도 두 클라이언트와 코드 변경 없이 동작하지만 `options`는 단순 호출 설정만 받으므로 `top_k` 같은 vLLM 전용 옵션은 클라이언트를 직접 불러야 한다.
- **Bedrock:** 두 SDK 경로를 같은 통제 아래 둔다.
  - **Anthropic SDK 경로(`examples/seams/bedrock.py`):** `AsyncAnthropicBedrock`에 `MediatedHttp(..., origins=bedrock_origins(region)).client(ctx)`를 `http_client`로 넘긴다. `bedrock_requests(models=, server_tools=, betas=, fields=)`는 `/model/<id>/invoke`와 `/invoke-with-response-stream`의 POST만 허용하고, 본문 `anthropic_beta`와 헤더 베타를 함께 선언과 대조한다. 본문에 `model`·`stream`이 있으면 거부한다. 서버 도구·본문 필드 규칙은 `anthropic_requests`를 그대로 재사용한다(Anthropic 규칙 위반은 `examples/seams/anthropic.py: ...`로 나온다). SigV4 서명은 SDK가 붙인 그대로 업스트림에 가고 중재 페이로드와 감사에는 실리지 않는다.
  - **boto3 경로(훅은 프레임워크의 `bridge/bedrock_boto.py`, 검사기는 `examples/seams/bedrock_converse.py`):** boto3는 동기이고 `httpx2`를 쓰지 않아 `http_client`를 넘길 수 없다. `MediatedBoto(resource, send=, inspect=)`가 botocore의 `before-send.bedrock-runtime` 훅을 설치하고(`seam.install(boto3.client("bedrock-runtime"), ctx)`), 워커 스레드(`asyncio.to_thread(client.converse, ...)`)에서 호출하면 훅이 이벤트 루프의 `ctx.invoke(MODEL_CALL, resource, "http")`로 중재한다. 서명된 실제 전송은 어댑터가 boto 클라이언트 자신의 HTTP 세션(`send`를 주면 그것)으로 한다. 페이로드에는 메서드·호스트·경로·본문·쿼리, 빈 `betas` 목록과 `x-amzn-bedrock-*` 헤더 이름만 실리고 자격 증명과 서명은 실리지 않는다. 이벤트 루프 스레드에서 동기로 부르면 교착하므로 `bridge/bedrock_boto.py: thread: ...`로 거부한다.
  - `converse_requests(models=, fields=, system_tools=, headers=, invoke=)`(`examples/seams/bedrock_converse.py`, 거부는 `examples/seams/bedrock_converse.py: <대상>: ...`)는 `bedrock-runtime` 호스트의 `/model/<id>/converse`·`converse-stream`만 허용하고 쿼리 파라미터는 모두 거부한다(`MediatedBoto`의 중재 payload에도 `query`가 있다). 기본 허용 본문 키는 `messages`·`system`·`inferenceConfig`·`toolConfig`이고 `guardrailConfig`·`additionalModelRequestFields`·`performanceConfig`·`promptVariables`·`requestMetadata`·`serviceTier`·`outputConfig`·`projectIdentifier`는 `fields`로 선언해야 한다. `toolConfig`의 클라이언트 도구(`toolSpec`, `cachePoint`)는 기본 허용이고 `systemTool`은 `system_tools={"이름": 조건}`을 선언해야 한다. InvokeModel은 `invoke=bedrock_requests(...)`처럼 검사기를 줬을 때만 통과하고, Agents·RetrieveAndGenerate·지식 베이스는 호스트와 경로 모두에서 거부된다. 재시도는 시도마다 서명된 새 요청이 만들어져 한 번씩 중재된다.
  - **한계:** 스트리밍 응답은 다 받은 뒤 재생한다. 기본 전송은 클라이언트 자신의 HTTP 세션이라 클라이언트별 `Config`(타임아웃·프록시)를 따른다. Converse 콘텐츠 블록의 `s3Location`은 검사하지 않는다. Anthropic SDK 경로에서 `extra_headers`로 보내는 `x-amzn-bedrock-*` 헤더는 중재 페이로드에 없어 검사하지 못한다.
- **Ollama:** 공식 SDK(`ollama.AsyncClient`)는 `httpx2`가 아니라 `httpx`를 쓰므로 `bridge/transport_httpx.py`의 `httpx_transport`가 `httpx` 요청을 `MediatedHttp`로 넘기는 다리가 된다. 중재 로직은 `MediatedHttp` 한 곳에만 있다. `httpx` 요청의 `extensions`(SDK가 정한 요청별 timeout)는 `httpx2` 요청으로 그대로 넘기고, `extensions`에 timeout이 없는 요청만 `DEFAULT_TIMEOUT_SECONDS`(600초)를 쓴다. httpx 클라이언트가 만든 요청에는 늘 그 클라이언트의 timeout이 실리므로(`timeout=None`이면 제한 없음) SDK 쪽 timeout이 그대로 적용된다. `httpx`가 없으면 `bridge/transport_httpx.py: httpx: package is not installed; ...`, `httpx2`가 없으면 먼저 가져오는 `transport.py`의 `bridge/transport.py: httpx2: package is not installed; ...` 안내와 함께 `ImportError`다.

```python
OLLAMA = MediatedHttp("local-llm", origins=OLLAMA_ORIGINS, inspect=ollama_requests())
client = AsyncClient(host="http://localhost:11434", transport=httpx_transport(OLLAMA, ctx))
reply = await client.chat(
    model="llama3.2", messages=messages, tools=[mediated_function(ctx, weather)]
)
```

  - `ollama_requests(server_tools=, paths=, fields=, settings=)`는 기본으로 `/api/chat`과 `/api/generate`만 허용한다. 임베딩(`/api/embed`)은 `paths`로 선언해야 열리고, `pull`·`push`·`create`·`delete`·`copy`·`show`·`blobs`·`ps`·`tags` 같은 모델 관리·서버 상태 엔드포인트는 거부한다. `format`·`keep_alive`·`think`·`images`·클라이언트 함수 도구는 기본 허용이다. `options`는 `temperature`·`top_p`·`top_k`·`seed`·`num_predict`·`num_ctx`·`stop` 같은 일반 생성 설정만 허용하고 `num_gpu`처럼 서버 자원에 영향을 주는 설정은 `settings`로, 그 밖의 본문 키(`raw`·`template` 등)는 `fields`로 선언해야 한다.
  - `ollama` SDK의 `timeout` 인자는 httpx 요청의 `extensions`로 실려 이 다리를 지나 그대로 적용되므로 SDK 쪽에서 준다. `httpx_transport(..., timeout=...)`로 준 클라이언트 timeout은 요청의 `extensions`에 덮인다. 응답은 본문이 모인 뒤 돌려주므로 `stream=True`도 한 번에 파싱된다.
  - 이미 OpenAI 코드를 쓰고 있다면 `AsyncOpenAI(base_url="http://localhost:11434/v1", http_client=...)`와 `openai_requests()`로도 같은 통제를 받는다. 다만 `options` 같은 Ollama 고유 키는 통제하지 못하므로 고유 기능을 쓰려면 네이티브 경로를 권한다.
- **규칙 엔진과 기록 모드(`motif.agent.bridge.ruleset`: 규칙 모델과 검사, `ruleset_json`: JSON 직렬화, `ruleset_recorder`: 기록기):** 제품을 모르는 요청 검사 장치다. 제품별 허용 목록 코드를 두는 대신, 모델 호출 이음새가 보낼 수 있는 요청을 JSON 데이터(`Ruleset`)로 선언하고 `ruleset_inspector(ruleset)`을 `MediatedHttp(resource, origins=..., inspect=...)`에 넘긴다.
  - **선언 대상:** 허용 (method, path)(리터럴 또는 `fullmatch` 정규식), 항목별 최상위 본문 키, 이름 있는 객체 값(예: `options`, `generationConfig`)의 2단계 키, `anthropic-beta` 형 헤더 값(`described["betas"]`), 쿼리 파라미터 이름(`query_keys`, `described["query"]`의 이름과 대조), 도구 선언(`tools` 등 설정 가능한 키 아래의 항목이 클라이언트 도구 종류인지, 종류 필드와 접미사 제거 정규식으로 읽은 서버 도구 종류와 그 필수 필드인지). 본문 없는 요청은 `bodyless`로 따로 선언한다. 선언되지 않은 것은 모두 `RequestRefused`(`bridge/ruleset.py: ...`)로 거부한다. 같은 method·경로에 여러 항목이 맞으면 하나라도 통과하면 허용한다.
  - **JSON:** `ruleset_to_json(ruleset)`/`ruleset_from_json(text)`(`motif.agent.bridge.ruleset_json`)은 정렬이 안정적이고 `"version": 1`(정수)이며, 알 수 없는 키·중복된 JSON 키·`/`로 시작하지 않는 리터럴 경로·잘못된 형식·잘못된 정규식·중복 항목을 `ValueError`로 거부한다(형식·키 오류는 `bridge/ruleset_json.py: <경로>: 이유`, 정규식·중복 항목 오류는 `bridge/ruleset.py: <경로>: 이유`). `old.diff(new)`는 추가·삭제된 경로, 키, beta, 도구 종류를 정렬된 문자열로 돌려주므로 SDK를 올린 뒤 무엇이 바뀌었는지 사람이 검토할 수 있다.
  - **기록 모드:** `ruleset_recorder.RuleRecorder(allows_everything=True)`는 모든 요청을 허용하면서 구조 지문(method, 경로, 본문 키, 객체의 2단계 키, beta 값, 쿼리 파라미터 이름, 도구 종류와 선언에 있는 필드 이름)만 기록한다. 본문의 문자열·숫자 값(프롬프트, 메시지, 키, 인자)은 읽지도 보관하지도 않으며 256자를 넘는 이름은 거부한다. **모든 요청을 허용하는 개발 도구**이므로 `allows_everything=True`를 명시해야 하고 운영에 쓰면 안 된다. 서로 다른 사실이 `max_entries`(기본 1000)를 넘으면 조용히 멈추지 않고 `RequestRefused`로 중단한다.
  - **내보내기:** `export(generalize=...)`는 경로를 리터럴로 내보내며, 호출자가 준 정규식(경로 전체) 또는 `SegmentRule(find, replace_with)`(세그먼트 치환, 예: 모델 id 구간을 `[^/]+`로)으로 일반화한다. 내보낸 규칙은 사람이 검토·수정(서버 도구 필수 필드 추가 등)한 뒤 파일로 보관해 `ruleset_from_json`으로 불러 쓴다.
  - **한계:** 서버 도구의 필수 필드는 기록기가 알 수 없어 비어 있게 내보낸다. 객체의 키가 사용자 데이터인 경우(예: `logit_bias`)는 기록 시 상한에 걸린다. 이름 있는 객체(`nested_keys`)만 2단계 검사하고, 헤더 중 검사되는 것은 `described["betas"]`뿐이다. 쿼리는 이름만 검사하고 값은 검사하지 않는다. 도구 키는 항목당 하나(`tools`)라서 별도 키(예: Anthropic `mcp_servers`)의 항목 검사는 표현하지 못한다.
- **정적 진단:** 매니페스트가 노드 본문에서 아래를 경고한다. 노드 밖(모듈 수준)에서 만든 클라이언트는 보지 않는다.
  - `unmediated_client`: `Anthropic`·`AsyncAnthropic`·`OpenAI`·`AsyncOpenAI`를 `http_client` 없이 만드는 곳. 제품별 진단은 프레임워크에 두지 않는다.
- **한계:** 공급자 서버 안의 실행은 요청 단위로만 통제된다. `http_client`를 넘기지 않으면 통제가 빠지므로 정적 진단(`unmediated_client`)과 운영 환경의 네트워크 출구 제한이 함께 필요하다. 참고 코드의 요청 검사기는 Anthropic·OpenAI·Azure OpenAI·vLLM·Gemini·Bedrock(Anthropic SDK·boto3)·Ollama다. Claude Agent SDK처럼 별도 프로세스에서 모델을 부르는 SDK는 이 이음새를 직접 쓸 수 없어 아래 "Claude Agent SDK" 절의 프록시와 관문을 쓴다. Gemini의 동기 호출과 Live API(웹소켓)는 닿지 않는다. 응답은 모두 한 번에 도착한다(스트리밍 없음). 이음새는 상류 응답의 `content-encoding`·`content-length`·`transfer-encoding` 헤더를 지우고 이미 풀린 본문만 돌려주어, 압축 응답을 SDK가 두 번 풀지 않게 한다.
- **경계와 시험:** `motif.agent.bridge`는 `motif.agent.sdk`·`motif.agent.blocks`·`motif.agent.ext`를 가져오지 않으며, 공급자 라이브러리(`httpx`·`botocore`)는 전송 모듈 세 개(`transport.py`·`transport_httpx.py`·`bedrock_boto.py`)만 가져온다. 발급 코드(`motif.agent.sdk.authoring`·`motif.agent.ext.authoring`)도 가져오지 않고, 늘어날 수 있는 컨테이너는 상한 분류표에 올려야 한다. `tests/bridge/test_ruleset.py`·`test_ruleset_flow.py`가 규칙 엔진과 기록 모드를 `MediatedHttp`와 가짜 상류로 확인한다(기록한 요청은 내보낸 규칙으로 통과하고, 새 필드·도구 종류·beta·경로는 거부되며 비밀은 기록기와 내보낸 JSON 어디에도 없다). 도구 이음새는 표준 라이브러리와 `motif.agent.core`만, 모델 이음새는 `motif.agent.core`와 `httpx2`만 쓴다. `bridge`의 나머지 모듈(`contract`·`rules`·`ruleset`·`proxy`·`claude_agent` 등)은 표준 라이브러리, `motif.agent.core`, `motif.agent.bridge`만 쓰며 `motif.agent.ext.*`는 가져오지 않는다(시험은 `motif.agent.core`와 `motif.agent.bridge` 접두사만 허용한다). 전송 라이브러리 예외는 이름으로 못박은 모듈뿐이다: `transport`(`httpx2`), `transport_httpx`(`httpx`·`httpx2`), `bedrock_boto`(`botocore`). `RequestRefused`·`Inspect`·`HTTP_ACTION`은 의존성이 없는 `bridge/contract.py`에 있어 `rules`·`ruleset`·`bedrock_boto`는 `httpx2` 없이도 가져와지고(`bedrock` extra는 boto3만 설치한다), 시험이 `httpx2`를 막은 하위 프로세스로 이를 확인한다. `examples/seams`의 검사기도 표준 라이브러리, `motif.agent.ext.*`, 다른 예제만 쓰고 제품 SDK는 가져오지 않는다(`tests/bridge/test_bridge_boundary.py`). `tests/bridge/test_anthropic_native.py`가 Anthropic의 원래 `tool_runner`로 모델·도구·송출 통제, 노드 범위, 서버 도구·MCP·모르는 필드·다른 경로 거부를 가짜 HTTP 전송으로 확인한다. `tests/bridge/test_openai_native.py`가 OpenAI Agents SDK의 원래 `Runner`로 같은 통제와 호스티드 도구(`WebSearchTool`·`CodeInterpreterTool`·`HostedMCPTool`)·모르는 필드·다른 엔드포인트 거부, Chat Completions 모델 중재를 확인한다. `tests/bridge/test_gemini_native.py`가 Gemini의 자동 함수 호출(`chats.send_message`)로 같은 통제와 서버 도구(`google_search`·`code_execution`·`url_context`·`mcp`)·생성 설정·다른 엔드포인트 거부를 확인한다. `tests/bridge/test_azure_native.py`·`test_vllm_native.py`·`test_bedrock_native.py`·`test_bedrock_boto_native.py`·`test_ollama_native.py`가 각 SDK의 원래 사용법(Agents SDK `Runner`, Bedrock tool runner, boto3 Converse, Ollama 도구 루프)으로 같은 통제와 거부를 가짜 전송으로 확인한다. `tests/bridge/test_live_*_native.py`는 `ANTHROPIC_API_KEY`·`OPENAI_API_KEY`·`GEMINI_API_KEY`가 있을 때만 실제 API로 돈다.

### Claude Agent SDK(`motif.agent.bridge.claude_agent`, `motif.agent.bridge.proxy`)

Claude Agent SDK(`claude_agent_sdk`)는 번들된 `claude` CLI를 하위 프로세스로 띄우고 CLI가 모델을 부르며 내장 도구를 직접 실행한다. 그래서 `http_client`를 넘기는 이음새를 쓸 수 없고, 모델 호출과 도구 단계에 각각 다른 방식으로 통제를 꽂는다. 두 가지를 모두 써야 통제가 닫힌다.

| 단계 | 방법 | 통제 |
|---|---|---|
| 모델 호출 | `model_proxy`(로컬 중재 프록시) | CLI의 모델 요청마다 인가·정책·노드 호출 범위·검사기·감사 |
| 우리 도구 | `claude_tools`(SDK 내 MCP 도구) | `ctx.call`: 효과 저널·승인·호출 범위·라벨·감사 |
| CLI 내장 도구(Bash·Read·Write 등) | `tool_gate`(PreToolUse 훅) | 도구 호출마다 커널 인가(`ctx.invoke`)와 도구별 입력 검사. 실행 결과는 저널에 남지 않는다 |

#### 모델 호출 프록시 `model_proxy(seam, ctx, *, api_key, upstream="https://api.anthropic.com", timeout=600.0, read_timeout=30.0, max_connections=64)`

실행(컨텍스트) 하나 동안만 `127.0.0.1`의 임시 포트에 HTTP 서버를 열고, CLI가 보낸 요청을 `seam.client(ctx)`로 다시 보낸다. 그래서 CLI의 모델 요청 하나하나가 앱 안의 Anthropic 이음새와 똑같이 `ctx.invoke(MODEL_CALL, resource, "http")`를 지난다. 비동기 컨텍스트 관리자이며 `ProxyEndpoint(base_url, token)`을 돌려주고, `endpoint.environment`(`ANTHROPIC_BASE_URL`, `ANTHROPIC_API_KEY`)를 `ClaudeAgentOptions(env=...)`에 넘긴다.

- **자격 증명:** CLI에는 실제 API 키를 주지 않는다. 프록시마다 새로 만든 무작위 토큰만 `ANTHROPIC_API_KEY`로 준다. `x-api-key`가 이 토큰과 정확히 같지 않은 요청은 본문을 읽기 전에 401(`authentication_error`)로 거절한다. 상류로 보낼 때 토큰과 `authorization` 헤더를 지우고 설정의 실제 키를 `x-api-key`로 넣으며, `accept-encoding`은 `identity`로 고정한다. 부모 환경에 OAuth 토큰 같은 다른 Claude 자격 증명이 있으면 CLI가 그것을 보내고 프록시가 거절하므로, 자격 증명이 없는 환경에서 CLI를 띄운다.
- **거부와 오류:** 검사기나 커널이 거부하면 상류로 보내지 않고 403 `permission_error`(`bridge/proxy.py: request: refused by mediation: <사유>`)로 답한다. 감사에는 `operation.failed`(`RequestRefused`)나 `operation.denied`(`node_scope` 등)가 남는다. CLI 쪽에서는 `ResultError`로 보인다. 상류 연결 실패는 502다.
- **연결 상한과 읽기 시간 제한:** 동시 연결은 `max_connections`(기본 `DEFAULT_MAX_CONNECTIONS`=64)개까지이며, 넘는 연결은 헤드를 읽기 전에 503(`bridge/proxy.py: connection: ...`)으로 거절하고 닫는다. 요청 헤드와 본문 읽기는 각각 `read_timeout`(기본 `DEFAULT_READ_TIMEOUT`=30초, `asyncio.timeout`)을 넘기면 408로 거절하므로 헤드를 보내지 않고 버티는 loopback 연결도 슬롯을 계속 쥘 수 없다. 다음 요청의 첫 바이트를 그 시간 안에 받지 못한 keep-alive 연결은 408 없이 조용히 닫는다. `max_connections`가 1 미만이거나 `read_timeout`이 0 이하이면 `ValueError`(`bridge/proxy.py: max_connections: ...`·`read_timeout: ...`)다. 연결 집합 `_connections`는 상한 분류표에서 CAPPED다.
- **HTTP 범위:** HTTP/1.1, `/`로 시작하는 origin-form 대상(예: `/v1/messages`), `Content-Length` 또는 chunked 본문, keep-alive만 받는다. HTTP/1.0, 절대 URL 대상, `Transfer-Encoding`과 `Content-Length` 동시 사용(요청 밀반입 방지), chunked가 아닌 전송 코딩, 압축된 요청 본문, `Expect`, 64KiB를 넘는 헤더, 32MiB를 넘는 본문은 4xx/5xx로 거절한다. `upstream`은 경로·쿼리가 없는 http(s) 절대 URL이고 이음새의 `origins`에 있어야 하며, 어기면 시작할 때 `ValueError`(`bridge/proxy.py: upstream: ...`)다.
- **검사기:** CLI가 보내는 베타 헤더와 본문 필드(`context_management` 등)는 CLI 버전마다 달라질 수 있으므로 `anthropic_requests(betas=..., fields=...)`에 명시해야 한다. 버전이 바뀌면 e2e 시험이 사유와 함께 실패한다.

#### 외부 MCP 서버의 도구(`motif.agent.ext.mcp`)

우리 에이전트가 외부 MCP 서버의 도구를 부를 때는 그 도구를 `@register` 도구 경로로 등록해, 다른 도구와 같은 통제(권한·노드 호출 범위·효과 저널·감사·콜트리)를 거치게 한다. 모듈은 MCP SDK를 가져오지 않고 세션의 모양(`list_tools(*, cursor, cache_mode)`, `call_tool(name, arguments)`, 선택 `listen(tools_list_changed=True)`, 결과의 `tools`·`next_cursor`·`is_error`·`content`·`structured_content`)만 쓰며, 입력 검증에 `jsonschema`를 쓴다(`pip install 'motif-agent[mcp]'`: `mcp>=2.3,<3`, `jsonschema>=4.20`).

```python
from mcp.client.client import Client

from motif.agent.ext.mcp import McpConnection, follow_tool_changes, mcp_toolset
from motif.agent.sdk import register

async with McpConnection(lambda: Client("http://crm.internal/mcp")) as crm:
    toolset = await mcp_toolset(crm, "crm", {"search_customers": None, "delete_customer": only_test})
    registered = {
        t.action: register(t.resource, t.action, description=t.description)(t.call)
        for t in toolset.tools
    }
    watching = asyncio.create_task(follow_tool_changes(toolset, crm))
    runtime = Runtime.local(..., registered=list(registered.values()))
    async with runtime.run("req-1") as ctx:
        found = await registered["search_customers"](ctx, "req-1:search", query="kim")
```

- **등록:** `await mcp_toolset(session, resource, allow, *, max_result_bytes=1MiB)`는 `list_tools()`를 목록 캐시를 거치지 않고(`cache_mode="refresh"`, `refresh()`도 같다) 모든 페이지(최대 50쪽) 읽고 `allow`(도구 이름 → 입력 검사 함수 또는 `None`)에 있는 도구만 이름순 `McpTool(resource, action, description, input_schema, call)`로 만든 `McpToolset`을 돌려준다(`mcp_tools(...)`는 그 `tools`만 돌려준다). 서버가 내놓지 않은 이름이 `allow`에 있으면 `ext/mcp.py: allow: [...] are not offered by <resource>`로 거부한다. 경로는 `(TOOL_CALL, resource, 도구 이름)`, 권한은 `McpTool.permission`이며 `resource`는 `[A-Za-z][A-Za-z0-9_-]`, 도구 이름은 `[A-Za-z][A-Za-z0-9_.-]{0,63}`이어야 한다.
- **인자와 검증:** `call`의 시그니처는 입력 스키마에서 만든 키워드 전용 인자다(`required`는 필수, 나머지는 기본값 `None`이고 `None`이면 보내지 않아 서버 기본값이 적용된다). 스키마가 객체가 아니거나 JSON Schema(Draft 2020-12)로 올바르지 않거나 인자 이름이 Python 식별자가 아니면 등록할 때 거부한다. 호출 전에 스키마 전체(중첩 객체, `enum`, `minLength`, `additionalProperties` 등)로 검증하고 입력 검사 함수를 돌린다. 거부하면 서버를 부르지 않고 `DefinitelyNotExecuted`로 효과가 `failed`가 되며, 메시지에는 값 없이 위치(`$.filters.region`)와 규칙 이름만 쓴다.
- **결과:** 서버가 `is_error`를 돌려주거나 결과가 `max_result_bytes`를 넘으면 `McpToolFailed`이고, 서버에서 이미 실행됐을 수 있으므로 효과는 `unknown`이다. 결과는 `{"content": [...], "structured": ...}`이다. `OtelBridge(record_calls=True)`면 보낸 인자와 받은 결과가 그 도구 호출 span에 남는다.
- **도구 변경 따라가기:** 경로는 런타임을 만들 때 정해지므로 서버가 도구를 바꿔도 새 도구를 저절로 등록하지 않는다. 대신 `await toolset.refresh()`가 목록을 다시 읽어, 등록한 도구가 사라졌거나 입력 스키마가 바뀌었으면 그 도구를 막는다(`toolset.stale`). 막힌 도구는 호출하면 보내지 않고 `failed`(`... the tool changed on the server; restart to register it`)이고, 스키마가 원래대로 돌아오면 다시 열린다. 새 도구나 바뀐 스키마로 쓰려면 다시 시작해 등록한다. `follow_tool_changes(toolset, session, *, poll_seconds=60)`는 세션이 `listen`을 지원하면 도구 변경 알림을 받을 때마다, 그리고 알림과 별개로 `poll_seconds`마다 `refresh()`를 부른다(알리지 않는 서버를 위한 안전망). 새로 읽기 실패는 경고만 남긴다.
- **연결(`McpConnection(open_session, *, connect_timeout_seconds=10, reconnect_delay_seconds=1)`):** `open_session`(예: `lambda: Client(url)`)이 돌려주는 비동기 컨텍스트를 전용 작업 하나가 열고 닫는다. MCP 클라이언트는 연 작업과 같은 작업에서 닫아야 하므로, 앱이 어느 작업에서 들어가고 나와도 된다. `McpConnection`은 그 자체로 세션 모양을 가지므로 `mcp_toolset`·`follow_tool_changes`에 그대로 넘긴다. 호출이 연결 오류로 끝나면 그 세션을 버리고 곧바로 새로 연다. 도구 수준의 MCP 오류(`MCPError`, 세션 소실 코드 -32000·-32001 제외)는 연결을 유지한다. 실패한 호출은 다시 보내지 않는다(이미 실행됐을 수 있어 `unknown`). 열기에 실패하면 `reconnect_delay_seconds` 간격으로 다시 시도한다. 연결되지 않은 동안의 호출은 `connect_timeout_seconds`까지 기다린 뒤 보내지 않고 `DefinitelyNotExecuted`(`... is not connected; nothing was sent`, 효과 `failed`)다. 처음 들어갈 때 그 시간 안에 열리지 않으면 `ConnectionError`다. 세션 하나를 여러 호출이 함께 쓴다.

#### 도구 단계 `claude_tools`·`tool_gate`·`ExternalTools`

- **`claude_tools(ctx, [weather], SdkMcpTool)`:** `@register` 도구를 SDK의 프로세스 내 MCP 도구로 바꾼다. 처리기는 `mediated_function`을 거쳐 `ctx.call`을 지나고, 입력 스키마는 원래 함수 시그니처에서 만들며(기본값이 있는 인자는 선택) 설명은 docstring이다. CLI가 보는 이름은 `mcp__<서버>__<함수 이름>`이며 `mcp_names(서버, 도구들)`로 얻는다. 효과 ID 카운터는 컨텍스트·도구마다 하나라 `claude_tools`를 여러 번 불러도 ID가 겹치지 않는다.
- **`ExternalTools(resource, {도구 이름: 입력 검사})`와 `tool_gate(ctx, builtins, mediated=...)`:** 허용할 내장 도구마다 `(INVOKE, resource, 도구 이름)` 경로를 만들고, 등록된 경로가 곧 허용 목록이다. 게이트는 PreToolUse 훅으로 꽂아 도구 호출마다 `ctx.invoke`로 커널 인가를 받으므로 노드 `calls`·정책·감사가 적용되고 도구별 입력 검사도 그 안에서 돈다. 등록되지 않은 도구, 범위 밖 도구, 다른 MCP 서버의 도구는 거부한다. `mediated`에 넣은 우리 MCP 도구는 `ctx.call`이 통제하므로 통과시킨다.
- **예외도 거부로 답한다:** 번들 CLI에서 PreToolUse 훅이 예외를 내면 CLI가 실패를 무시하고 도구를 그대로 실행하는 것을 확인했다(`bypassPermissions` 모드에서 Bash가 실행됨). 그래서 게이트는 인가 중 나는 모든 `Exception`을 던지지 않고 deny로 돌려준다.
- **입력 검사:** `paths_inside(root, "file_path")`는 경로를 정규화하고 심볼릭 링크를 해석한 뒤 root 밖, 상대 경로, 필드 누락을 거부한다(그래서 `path`가 선택 인자인 Glob·Grep은 모델이 `path`를 꼭 넘겨야 한다). `matching("command", 정규식)`은 전체 일치를 요구한다. 단순 허용은 `allowed()`다.

```python
SEAM = MediatedHttp(
    "claude-agent",
    origins=ANTHROPIC_ORIGINS,
    inspect=anthropic_requests(betas=CLI_BETAS, fields=frozenset({"context_management"})),
)
BUILTINS = ExternalTools("claude-code", {"Read": paths_inside(WORK, "file_path")})


@agent(calls=[SEAM.route, WEATHER_ROUTE, BUILTINS.route("Read")])
async def coding_agent(ctx: Context, prompt: str) -> ReleaseResult:
    tools = claude_tools(ctx, [weather], SdkMcpTool)
    async with model_proxy(SEAM, ctx, api_key=REAL_KEY) as endpoint:
        options = ClaudeAgentOptions(
            env=endpoint.environment,
            mcp_servers={"app": create_sdk_mcp_server("app", tools=tools)},
            hooks={
                "PreToolUse": [
                    HookMatcher(
                        hooks=[tool_gate(ctx, BUILTINS, mediated=mcp_names("app", [weather]))]
                    )
                ]
            },
        )
        ...


runtime = Runtime.development(
    providers=[SEAM, *BUILTINS.providers], registered=[weather], agents=[coding_agent]
)
```

- **한계:**
  - 내장 도구는 인가만 받는다. 실행 여부와 결과는 효과 저널에 남지 않는다.
  - 훅과 프록시를 등록하는 것은 앱의 몫이다. 빠지면 내장 도구는 CLI 자체 권한 설정만, 모델 호출은 CLI가 직접 보내는 대로 따른다(정적 진단은 이를 잡지 않는다).
  - `CancelledError`와 훅 시간 초과(기본 60초)는 거부가 아니라 실행으로 이어질 수 있다.
  - 서브에이전트(`Agent`, 이전 이름 `Task`) 안의 도구 호출이 같은 훅을 지난다는 보장이 없으므로 `Agent`는 허용하지 않는 것을 권한다.
  - 경로 이름이 CLI 도구 이름 그대로라서 CLI 버전이 바뀌면 다시 확인한다.
  - `mediated`는 그 서버의 도구가 모두 `claude_tools`로 만들어졌다는 앱의 약속에 기댄다.
  - SECURE 구성에서 목적지 허용 등급을 쓰면 `INVOKE` 경로는 출처 경로라서 `source_labels`(예: `PUBLIC`)나 `allow_unlabeled_sources`가 필요하다.
  - 프록시 응답은 한 번에 도착해 토큰이 실시간으로 흐르지 않는다. 번들 CLI는 이를 정상 처리하지만, 생성이 길면 CLI의 스트림 유휴 감시에 걸릴 수 있다.
- **시험:** `tests/bridge/test_model_proxy.py`는 가짜 상류로 전달·키 주입·토큰 거절·검사기와 노드 범위 거부·HTTP 경계 사례를 확인하고, `test_claude_agent_proxy.py`와 `test_claude_agent_native.py`는 번들 CLI를 `claude_agent_sdk.query`로 오프라인 가짜 상류에 실제로 실행해 통과·거부, 우리 도구의 `ctx.call` 실행, 허용 목록 밖 Bash와 root 밖 Write가 실행되지 않음을 확인한다. `test_live_claude_agent_proxy.py`는 `ANTHROPIC_API_KEY`가 있을 때만 실제 API로 돈다.

### 사람 검증(`motif.agent.ext.human_review`)

사람은 런타임을 우회해 승인하지 않고, `method=HUMAN`으로 등록된 검증기 `HumanReviewVerifier`를 거쳐 다른 검증기와 같은 Receipt를 받는다. 송출 게이트의 판정 규칙은 바꾸지 않는다. 사람의 결정은 이미 있는 승인 장부(`ApprovalLedger`)에 기록한다. 그래서 검토자 허용 목록, 만료, 서명, 1회 소비, 살아 있는 요청 수 상한, 상태 로그를 통한 재시작 후 복원을 승인 장부가 그대로 맡는다. 검증기는 늘어나는 상태를 갖지 않는다.

```python
ledger = ApprovalLedger(
    verifier=HmacVerifier(key), clock=clock, policy_version="review-1",
    requirements=ApprovalRequirements(
        {review_route(ENTAILMENT): ApprovalRequirement(frozenset({REVIEWER}), timedelta(hours=24))}
    ),
)
reviewer_desk = ApprovalIssuer("review-desk", HmacSigner(key), ledger)
human = HumanReviewVerifier(ledger, ENTAILMENT, ENTAILMENT_CLAIM)
layer = PolicyLayer(
    "org",
    requirements=frozenset({Requirement(ENTAILMENT, frozenset({VerificationMethod.HUMAN}))}),
    human_review_dimensions=frozenset({ENTAILMENT}),
)

async with runtime.run("draft-run", principal) as ctx:
    answer, result = await draft_for_review(ctx, question)
request = human.request_review(principal, answer)
reviewer_desk.decide(request, REVIEWER, Decision.APPROVED)
async with runtime.run("release-run", principal) as ctx:
    result = await release_reviewed(ctx, answer, request.request_id)
```

- **두 실행:** 첫 실행은 보류 결정(`HUMAN_REVIEW`)을 받고 정상 종료하며, 앱이 원문을 보관하고 검토를 요청한다. 검토자의 결정은 몇 분에서 며칠 뒤에 온다. 실행을 열어 둔 채 기다리지 않으므로 Receipt 수명(5분)과 실행 범위 상태 규칙에 걸리지 않는다. 재개(`JournaledBackend`)는 모델을 다시 불러 원문이 달라지므로 쓰지 않는다. 송출 전용 실행은 앱이 보관한 원문을 받아 `ctx.verify(차원, 원문, evidence=[review_evidence(request_id, ctx.principal)])`로 사람 Receipt를 먼저 발급하고 `ctx.release`를 부른다. `ctx.release`는 같은 다이제스트에 이미 발급된 검증기 신원의 Receipt를 다시 쓰고 빠진 검증기만 증거 없이 실행한다.
- **결속:** 검토 대상은 `{차원, 보장 문장(claim), 원문 다이제스트}`의 다이제스트이고 경로는 `review_route(차원)` = `(RELEASE, 차원, "human_review")`다. 승인 장부는 여기에 요청자, 테넌트, 장부의 정책 버전을 더 묶는다. 원문이나 보장 문장이 바뀌거나 다른 요청자가 쓰면 PASS가 나오지 않는다.
- **판정:** 승인되고 아직 쓰이지 않은 판정이 있으면 PASS를 내고 소비한다. 반려는 FAIL(`human_review_rejected`)이다. 증거가 없으면 `human_review_missing`, 결정 전이면 `human_review_pending`, 증거 형식이 틀리면 `human_review_malformed`, 증거가 둘 이상이면 `human_review_ambiguous`로 UNKNOWN을 낸다. 승인 장부가 소비를 거부하면 그 사유 코드(`approval_missing`·`approval_consumed`·`approval_expired`·`approval_requester_mismatch` 등)로 UNKNOWN을 낸다. NOT_APPLICABLE은 내지 않으므로 `accepted_not_applicable`로 사람 판정 없이 통과할 수 없다.
- **게이트와의 관계:** 자동 검증기의 FAIL은 모든 차원에 걸쳐 먼저 확인되므로 사람 PASS로 뒤집히지 않는다. 자동 검증의 UNKNOWN을 사람 판정으로 메우려면 게이트를 바꾸지 않고 `AnyOf((Requirement(자동 차원), Requirement(사람 차원, frozenset({HUMAN}))))`처럼 정책으로 표현한다.
- **구성 검사:** 보장 문장이 비었거나 장부에 `review_route(차원)` 요구사항이 없으면 `HumanReviewVerifier`가 `ext/human_review.py: ...`로 거부한다.

## 5. 개발용 구성과 SECURE 구성

기본 `SecurityConfig()`는 SECURE다. `posture`는 `SecurityPosture` 멤버여야 하며 값이 같은 문자열(`"secure"`)은 `sdk/security.py: posture: ...`로 거부된다. 키와 저장소를 자동 생성하지 않으며, 무엇을 공급해야 하는지는 사용하는 기능이 정한다. 누락은 구성 단계에서 `SecurityConfigurationError`(`sdk/security.py: 항목: 이유`)로 거부된다. SECURE 구성 요소는 공개 SDK 밖에 있다: 정책 번들·권한 디렉터리·승인 장부는 `motif.agent.core.*`, 효과 저널·상태 로그·앵커는 `motif.agent.ext.persistence`/`state_log`, Ed25519 서명은 `motif.agent.ext.asymmetric`, `HmacSigner`·`ReceiptIssuer`·`LabelIssuer`는 `motif.agent.sdk.authoring`, 승인·위임·환경 증적 발급기는 `motif.agent.ext.authoring`에서 가져온다.

`SecurityConfig.development()`는 `allow_static_policy`, `allow_volatile_effect_journal`, `allow_development_keys`를 켠다.

- `allow_development_keys`는 DEVELOPMENT에서 키를 공급하지 않은 서명 경로(Receipt, 라벨)에 공개 개발 키를 쓰도록 허용한다. SECURE에서는 거부되고, 쓰는 서명 경로마다 자기 키나 서명자를 공급했으면 모순으로 거부된다.
- 대칭 키 예외(`allow_symmetric_receipts`, `allow_symmetric_labels`)는 어느 posture에서든 해당 키가 있어야 한다.
- 도구 경로가 없으면 `allow_volatile_effect_journal`이 있어도 메모리 저널을 만들지 않고 `ctx.call`을 닫는다(NOT_DECLARED).
- `development()`에서 한 항목만 운영 값으로 바꾸려면(예: `receipt_key`나 영속 저널 공급) 짝을 이루는 `allow_*` 플래그도 함께 꺼야 하며, 그렇지 않으면 모순으로 거부된다.
- 쓰지 않는 기능의 키(`label_key` 등)는 검증 없이 무시된다.

| 구분 | 내용 | 공급해야 하는 것 |
|---|---|---|
| 항상 | 중재 커널, 서명된 정책 번들(유효 정책·위험 등급·실행 시점 가드·폐기·만료), 권한 디렉터리, Permit 바인딩, 송출 게이트 | 정책 번들 홀더, 권한 디렉터리 |
| 항상 | 감사 이벤트 기록(기록 실패 시 닫힘) | `Runtime.local(audit=...)`의 `AuditSink` |
| 검증기를 등록했거나 정책이 검증을 요구할 때 | Receipt 발급·검증, 봉인된 Receipt 집합 | 비대칭 Receipt 서명자·검증자(대칭 키는 `allow_symmetric_receipts`) |
| 도구 경로를 등록했을 때 | `ctx.call`의 효과 저널 | 영속 효과 저널(메모리 저널은 `allow_volatile_effect_journal`) |
| 목적지·비공개 해제·출처 라벨을 선언했을 때 | 라벨과 정보 흐름 통제 | 라벨 서명자·검증자, 모든 출처 경로의 라벨 |
| 승인·위임 증명·환경 증적·영속 상태를 선언했을 때 | 각 통제 | 해당 장부·검증기·genesis 로그·앵커 |

`runtime.security_report()`의 상태는 다음과 같다. 보고서 상태 판정은 `sdk/security_report.py`의 `build_security_report`가 `SecurityAssembly.protection_facts()` 값만 읽어 계산한다.

- **ACTIVE:** 보호가 켜져 있다.
- **NOT_DECLARED:** 기능을 쓰지 않아 실행 경로가 닫혀 있다. 예를 들어 검증기가 없으면 Receipt를 발급하지도 신뢰하지도 않고, 도구 경로가 없으면 `ctx.call`이 실행 전에 거부된다.
- **DISABLED:** 보호가 동작하지 않는다. `allow_*`로 명시적으로 완화한 경우와, 정책이 나중에 검증을 요구했는데 검증기가 없어 해당 송출이 보류되는 경우가 있으며 `detail`로 구분한다. DISABLED가 하나라도 있으면 `weakened`가 참이고 `JournaledBackend(require_secure=True)`는 거부한다.

정책 번들이 바뀌어도 보호가 약한 쪽으로 자동 전환되지 않는다. 라벨·Receipt·저널의 사용 여부는 런타임 구성 시점에 정해지며 번들이 바꾸지 않는다.

## 6. 구성요소 책임

| 경로 | 책임 |
|---|---|
| `motif.agent.core` | 중재 커널과 Permit, 정책 레이어와 번들, 권한·위임·테넌트, 승인 장부, Receipt 검증·원장과 송출 게이트, 효과 저널 계약, 라벨 검증과 정보 흐름 규칙, 환경 증적, 로그 genesis, 실행 수명주기 상태 머신(`run_lifecycle`: ACTIVE·CLOSING·SUSPENDED·RECOVERY·CLOSED와 전이, I/O 없는 순수 함수), 실행 식별자와 열린 실행 표(`run_identity`). 서명 코드는 없다 |
| `motif.agent.sdk` | 공개 API(계약 타입 `Verifier`·`VerificationCalls`·`VerificationResult`·`Diagnostic`·`PolicyLayer`, 런타임 `Runtime`·`Context`·`VirtualClock`·`wall_clock`·`SdkError`, 보안 구성 `SecurityConfig`·`SecurityReport`, 데코레이터 `agent`·`block`·`register`·`verifier`와 노드 조회 `NodeKind`·`node_spec_of`, 감사 계약 `AuditEvent`·`AuditSink`·`EventObserver`·`TraceLink`·`AuditWriteFailed`·`current_operation_id`, 백엔드, `VerifiedStream`), 감사 발행기, SECURE 구성 검증과 조립, 기본 발급기(`authoring`: `HmacSigner`·`ReceiptIssuer`·`LabelIssuer`), 분석 구성 스냅숏. `motif.agent.core`와 `motif.agent.sdk`는 `motif.agent.ext`를 가져오지 않는다(`tests/conformance/test_architecture_fitness.py`). 타입 정보(`py.typed`)를 포함한다 |
| `motif.agent.ext` | 승인·위임·환경 증적 발급기와 번들 봉인(`authoring`), Ed25519 키 링(`asymmetric`), 해시 체인 로그·앵커(`chainlog`, `state_log`, `persistence`), 파일 쓰기·잠금 공통 도구(`fileio`, POSIX 전용이며 `fcntl`이 없으면 `ext/fileio.py: fcntl:` 안내와 함께 임포트가 실패한다), 영속 재생방지(`replay_guard`), 정적 분석기(사실 수집 `analyzer_facts`, 판정 `analyzer`), 감사 저장소(`audit_jsonl`, `audit_sqlite`, 로컬 먼저 쓰고 옮기는 `audit_outbox`), Postgres 공유 효과 저널(`effects_postgres`), 외부 MCP 서버 도구 등록(`mcp`), 사람 검증기(`human_review`), OpenTelemetry 연결(`otel`), LangChain 연결(`langchain`), 기록·재생(`replay`), OpenAI 호환 모델 공급자와 공통 규약(`providers`: `openai`, `contract`) |
| `motif.agent.bridge` | 외부 SDK·프로세스의 실행 경계를 중재 커널에 잇는 장치. 함수 경계(`tools`: `mediated_function`·`ExternalTools`), 통신 경계(`transport`: `MediatedHttp`, `transport_httpx`, `bedrock_boto`), 프로세스 경계(`proxy`: `model_proxy`, `claude_agent`: `claude_tools`·`tool_gate`), 요청 규칙(`rules`, `ruleset`·`ruleset_json`·`ruleset_recorder`: `Ruleset`·JSON·`RuleRecorder`). `motif.agent.core`와 표준 라이브러리(와 전송 라이브러리)만 가져오고 제품별 요청 규칙은 두지 않는다 |
| `motif.viewer` ([motif-viewer](https://github.com/motif-agent/motif-viewer)) | 독립 배포 패키지. 표시용 데코레이터, 정적 호출 분석의 공통 부분(`analysis`), 매니페스트 스키마 계약과 검증(`schema`), `module:attr` 해석(`loader`), 매니페스트 생성, 뷰어 페이지(`index.html`), `dev` 서버. 표준 라이브러리만 쓰고 `motif.agent`를 가져오지 않는다. 의존 방향은 motif-agent → motif-viewer 한 방향이다. 공개 이름은 각 모듈의 `__all__`이고 motif-viewer README에 정리돼 있다 |
| `motif.agent.blocks` | 에이전트 본문에서 가져다 쓰는 표준 블록. 블록마다 폴더 하나(`block.py` 진입점, `service.py` 처리 방식, `verifiers.py` 짝 검증기)이고 외부 접근은 `repository`에, 블록들이 함께 쓰는 작은 함수는 `common.py`에 둔다. 공개 SDK(`motif.agent.sdk`)만 사용하며 프레임워크의 다른 패키지는 이 패키지를 가져오지 않는다(`tests/conformance`가 고정) |

Receipt 개별 폐기(`RevocationView`)와 근거 최신성(`EvidenceView`)은 `ReceiptAuthority`를 직접 조립할 때 넘기는 계약이며 저장소에 운영용 구현은 없다(시험용 구현은 `tests/support/receipt_views.py`). `evidence_view`를 넘기지 않으면 Receipt의 근거 다이제스트를 저장하지 않는다. 따라서 `Runtime.local`로 만든 런타임에는 FAIL·UNKNOWN을 푸는 폐기 경로가 없다.

## 7. 보안 보장과 신뢰 경계

신뢰 기반(TCB)은 디렉터리가 아니라 보안 불변식에 미치는 영향으로 본다.

| 구성요소 | 잘못 동작하면 깨지는 보장 |
|---|---|
| 커널 | 기본 거부, Permit 단일 사용·바인딩(어댑터 세대, 정책 epoch, 정책 라벨), 실행 시점 가드, 정책 교체 후 신규 디스패치 차단 |
| 정책 번들·권한 | 서명된 정책만 적용, 롤백·완화 거부, 만료·폐기 시 신규 실행 차단 |
| 승인 장부 | 승인 1회 소비, 요청자·테넌트·요청 내용 결속, 재시작 후 소비 유지 |
| Receipt 검증·송출 게이트 | 위조·만료 Receipt 거부, 봉인 집합의 출처, 위조 Receipt가 끼면 BLOCK. 같은 실행·같은 값에서 시간 경과만으로 송출 제한이 풀리지 않는다: FAIL·UNKNOWN의 차단 효과는 서명·정책 버전·검증기 자격·폐기로만 판정하고(`ReceiptAuthority.standing_of`) 만료와 증거 최신성은 보지 않는다. 같은 검증기의 더 새 Receipt만 앞선 UNKNOWN·만료 Receipt를 대체한다. 판정·검증 방식·독립성 필드의 타입이 다른 Receipt는 서명 바이트가 같아도 위조로 본다. 봉인 집합은 정책이 참조하지 않는 차원의 위조 구성원도 BLOCK한다(`forged_receipt:unreferenced_dimension`) |
| 서명 검증기·키 링 | 모든 서명 검증. 검증기가 틀리면 번들·승인·Receipt·위임 증명이 위조 가능 |
| 영속화 | 재시작 후 롤백 방지·폐기 유지·승인 재사용 방지. 앵커 키가 있으면 기록 출처 인증 |
| SDK 구성 검증 | SECURE 요건 검증. 틀리면 필수 보호가 조용히 빠진다 |
| 감사 발행기 | SECURE에서 기록 없는 디스패치·송출 차단, 감사 기록의 데이터 최소화 |
| 발급 측 | 서명 키를 쥔 쪽이 곧 권한. 코어는 발급 권한이 없다 |
| 키 관리(호출자) | 모든 서명 보장의 전제 |

시험으로 고정한 보장(대표):

- 런타임 시계별 만료 계약과 장애 주입 지원 조합: `tests/invariants/test_runtime_clock.py`
- 만료된 FAIL·UNKNOWN의 차단 유지와 폐기에 의한 해제: `tests/invariants/test_restrictions_outlive_expiry.py`
- 재시작 불변식(롤백 거부, 폐기 유지, 승인 소비 유지, 위임 증명 재사용 거부): `tests/secure_runtime/test_full_stack_restart.py`
- 선형화 순서와 정책 교체 경합: `tests/linearization/`
- 성공을 반환한 폐기만 영속된다: `tests/persistence/test_revocation_durability.py`
- 에이전트 코드의 비공개 해제 위조 차단, 재개 실행의 라벨 유지: `tests/adversarial/`
- 목적지(`destinations`)를 선언하면 실행 라벨이 밖으로 나가는 모든 SDK 경로에서 확인된다: `tests/adversarial/test_label_outbound_paths.py`. `MODEL_CALL`과 커널 `RELEASE`는 선언된 목적지만 쓸 수 있고 선언되지 않은 자원은 `unknown_destination`으로 거부된다. `ctx.call`(`TOOL_CALL`)과 `INVOKE` 경로는 자원 이름으로 목적지를 찾고, 선언되지 않은 자원은 허용 등급이 PUBLIC인 목적지로 본다. 그래서 PUBLIC 실행은 그대로 지나가고, 더 높은 라벨을 본 실행은 그 자원을 충분한 허용 등급의 목적지로 선언해야 보낼 수 있다(`label_exceeds_destination_clearance`, 어댑터는 실행되지 않는다). `ctx.release`는 목적지 `"release"`(선언하지 않으면 PUBLIC)를 기준으로 송출 판단 전에 확인하며, 넘으면 `BLOCK`(사유 `label_exceeds_destination_clearance`)이다. 커널 `RELEASE`처럼 그 실행·그 값의 비공개 해제 grant가 있으면 grant의 출력 라벨로 판단한다.
- 감사 기록 실패 시 SECURE의 닫힘, 데이터 최소화, OpenTelemetry 연결: `tests/audit/`, `tests/otel/test_runtime_otel.py`
- 승인과 Permit은 최대 한 번이다. 효과는 멱등 어댑터·안정된 키·정직한 상태 조회가 있을 때만 사실상 한 번이고, 결과가 UNKNOWN이면 재시도하지 않는다.

전제조건:

- 단일 호스트, 로컬 POSIX 파일시스템과 `flock`·`fsync`, 프로세스 간 시계 일치.
- 서명 키의 보관·폐기는 호출자 책임이다. 앵커 파일(`FileHeadAnchor`)과 단조 카운터는 로그와 다른 신뢰 영역에 둔다.
- 키 링은 현재 시각으로 검증한다. 현재 번들의 서명 키를 폐기하면 재시작이 거부되며 새 로그와 `minimum_version`으로 복구한다.
- 앵커를 준 로그는 새로 만들 때 genesis 앵커(순번 0)를 먼저 쓴다. 그래서 앵커 파일이 없는데 기록이 있으면 상태 로그는 열지 않고(`no anchor exists`), 인증 앵커를 쓰는 로그는 앵커 없는 기록을 조용히 받아들이지 않는다. 첫 기록과 그 앵커 쓰기 사이의 중단은 genesis 앵커보다 앞선 기록으로 보고 연다.
- 승인 요청은 `ApprovalLedger.request(requester, route, payload_digest, tenant_id=...)`로 만들며 테넌트는 요청 다이제스트와 승인 로그 기록에 들어간다. 다른 테넌트의 연산은 `approval_tenant_mismatch`로 거부된다.
- 상태 로그(정책·승인·재생방지)는 항상 genesis 기록으로 시작하며 `state_mode`(BOOTSTRAP 또는 RESTORE)가 필수다. 앵커는 `load`/`record`를 구현하는 `HeadAnchor` 한 가지뿐이다. 정책·승인 상태 로그의 계약(`StateLog`)과 쓰기 실패 래칭·genesis 열기는 `core/genesis.py`의 `DurableStateLog`가 한 곳에서 맡고, `PolicyHolder`와 `ApprovalLedger`는 이를 합성해 쓴다. 쓰기가 한 번이라도 실패하면 이후 쓰기는 로그에 닿지 않고 거부된다. `ReplayGuard.admit`은 허용이면 `None`, 거부면 `AdmitRefusal` 사유를 반환하므로 동시 호출에서도 사유가 섞이지 않는다.
- 모든 서명 바이트는 `motif.agent.core.signing.canonical_bytes`로, 모든 서명 검증은 `signature_holds`로 만든다. 검증 결과가 정확히 `True`일 때만 통과하고 예외는 무효로 처리한다.
- 정본 JSON 직렬화는 `motif.agent.core.digest.canonical_json(value)` 한 곳이다(키 정렬, 구분자 `(",", ":")`, `ensure_ascii=False`(UTF-8), `allow_nan=False`). 스냅샷 digest(`snapshot_of`), 서명 바이트(`canonical_bytes`), 증거 문맥 digest(`context_digest_of`), 요구사항 정렬 키, 체인·감사 기록(`ext.chainlog`를 쓰는 모든 저장소), 어댑터 출력(`motif.agent.core.kernel.json_bytes`), 프로바이더 요청 본문이 모두 이 형식이며 NaN·Infinity는 `ValueError`로 거부한다. 형식 선택 인자는 없다. SHA-256 hex는 `digest_of_bytes` 하나다. 사람이 읽는 출력(CLI, 규칙 파일)과 HTTP 본문처럼 정본 바이트가 아닌 직렬화는 `json.dumps`를 그대로 쓴다. 형식은 `tests/conformance/test_canonical_serialization.py`의 고정 바이트가 지킨다.
- 검증기의 `symmetric` 선언과 상태 로그의 `anchored` 선언은 선언일 뿐 증명이 아니다. `symmetric` 선언이 없으면 대칭으로 간주한다.

## 8. 정적 분석의 범위와 가정

- `motif.agent.ext.analyzer_facts.facts_of(agent)`로 사실을 모으고 `motif.agent.ext.analyzer.check(facts, runtime.analysis_configuration())`로 판정한다.
- 이해하는 것: 에이전트 첫 인자의 `verify`·`invoke`·`call`·`release` 호출과 `run_id` 읽기(무시한다), 같은 모듈의 `@register(리터럴, 리터럴)` 함수에 컨텍스트를 첫 인자로 넘긴 호출(그 경로의 `call`로 읽는다), 문자열 리터럴과 모듈 상수, 깊이 1의 헬퍼.
- `await`: 이 호출들은 코루틴이라 `await`해야 실행된다. 호출식이 `await`의 직접 대상일 때(`await ctx.verify(...)`, `return await ctx.release(...)`)만 실행된 것으로 본다. 그 밖의 호출(`await` 없이 부른 호출, `asyncio.gather(...)` 등 다른 식에 넘긴 호출, `await`하지 않은 `async` 헬퍼 안의 호출, `await`하지 않은 `@register` 호출)은 그 위치에 VIOLATION `not_awaited`로 보고하며, `verify_registered`·`route_registered`·`release_present`·`required_dimension_verified`의 근거가 되지 않는다.
- 분기와 반복을 모델링하지 않는다. PROVEN은 "해당 호출이 코드에 있다"는 뜻이며 보고서가 가정을 함께 출력한다. 별칭·메서드 참조 등은 UNRESOLVED다.
- DEFERRED는 송출 시점에 런타임이 강제한다는 뜻이다. 정적 결과는 런타임 강제를 대체하지 않는다.
- `analysis_configuration()`은 호출 시점의 스냅숏이며 키·서명기·저널은 담지 않는다. 이후 번들 교체는 다시 호출해야 반영된다.

## 9. 시험과 품질 검증

이 절의 `tests/...`, `make bench*`, 커버리지 기준은 원본 [agent-base-code](https://github.com/mihye126/agent-base-code) 저장소의 시험 구성이다. motif-agent의 `make quality`는 `ruff`, `mypy --strict`, 퀵스타트·패키지 구성 시험만 돌린다.

- `make quality`: ruff, `mypy --strict`, pytest(줄·분기 커버리지 합산 90% 이상). 마커는 `--strict-markers`로 등록된 것만 쓸 수 있고, 단일 시험이 5초 이상 걸리면 `slow`를 붙인다. `make quality`는 `slow`도 모두 실행하며, 빠르게 돌리고 싶을 때만 `uv run pytest -m "not slow"`로 제외한다.
- 시험 구성: 불변식(`invariants`), 적대적(`adversarial`), 영속·재시작(`persistence`, `secure_runtime`), 선형화(`linearization`), 아키텍처 적합성(`conformance`), 공개 SDK Vertical Slice(`slices`), 분석기(`analysis`), 표준 블록(`blocks`), 현재 동작 기록(`characterization`) 등. `characterization`은 보장이 아니라 지금 코드가 하는 일을 고정한 시험이며, 계약을 바꾸면 함께 바뀐다. 여러 시험이 함께 쓰는 보조 모듈은 `tests/support/`에 있고, 특정 시험 묶음에만 쓰는 보조 모듈은 그 디렉터리 안에 둔다.
- `motif.viewer` 시험은 [motif-viewer](https://github.com/motif-agent/motif-viewer) 저장소의 `tests/`에 있고 `motif.agent`를 가져오지 않는다. motif-agent가 가져오는 이름은 motif-viewer의 `tests/test_public_surface.py`가 고정한다.
- 메모리 상한 계약(Bounded by Construction)의 위반 고정: `tests/conformance/test_bounded_state.py`는 `core`·`sdk`·`ext`의 소스(`examples/`는 제외)를 AST로 읽어 크기가 늘 수 있는 컨테이너(인스턴스 속성, 모듈 전역, dataclass `default_factory`, `functools.cache`·`lru_cache`)를 찾고, 하나하나를 `configured`(구성 시 고정)·`scoped`(한 실행·호출·값의 수명)·`capped`(상한 있음)·`uncapped_window`(만료 정리는 있으나 상한 없음)·`unbounded`(누적에 비례)로 분류한 표와 대조한다. 분류되지 않은 컨테이너가 생기면 실패한다. 분류된 83곳 중 `unbounded` 8곳, `uncapped_window` 0곳이며 이 수는 고정되어 있다. 이 검사는 후보를 찾을 뿐이다: 인자로 받은 컨테이너, 팩토리가 돌려준 컨테이너, `setattr`, 클로저가 붙잡은 컨테이너는 보지 못하고(같은 파일의 시험이 이 사각지대를 고정한다), 분류 자체는 사람이 한 판단이다. `tests/memory/`는 실행으로 확인한다: 끝난 실행의 `Context`가 회수되는지(weakref; 정상 종료·예외·취소·동시 실행·종료 감사 기록 실패), 끝난 실행의 `run_id`·`effect_id`를 아직 붙잡고 있는 프레임워크 객체 속성이 무엇인지(보유자 탐색), 워밍업 뒤 여섯 지점에서 잰 살아 있는 바이트(tracemalloc)와 객체 수의 실행당 증가율이 얼마인지. 아직 지키지 못하는 계약은 `xfail(strict=True, raises=AssertionError)`로 표시해, 고쳐지면 표시를 지우지 않는 한 실패한다. 장기 RSS는 `make bench-load`로 잰다.
- 실측: `make bench`는 `tests/benchmarks/runtime_latency.py`로 중재 호출(`ctx.invoke`·`ctx.call`·`ctx.verify`·`ctx.release`)의 지연을 단계별로 1,000회씩 재고 p50·p95·p99(ms)를 `runtime_latency.json`에 쓴다. 단계는 어댑터 직접 호출(`direct`), 개발 구성(`development`), SECURE + 메모리 저널(`secure_memory_journal`), SECURE + 파일 효과 저널(`secure_file_journal`), 여기에 내구 감사 저장소 JSONL(`secure_jsonl_audit`)·SQLite(`secure_sqlite_audit`)를 더한 구성이다. 모델은 고정 JSON을 돌려주는 어댑터라 프레임워크가 더하는 시간만 잰다. 각 회차는 검증 PASS와 송출 RELEASE를 확인하고 아니면 중단하며, 단계마다 `security_report().weakened`를 함께 기록한다. `make quality`는 같은 모듈을 적은 반복으로만 돌려 형식을 확인한다(`tests/benchmarks/test_runtime_latency.py`).
- 부하 실측: `make bench-load`는 `tests/benchmarks/runtime_load.py`로 SECURE 런타임 하나(기본 `secure_jsonl_audit`, `--stage`로 선택)를 모든 레벨이 함께 쓰는 조건에서, 동시성 레벨마다(기본 1·10·50·100, `--concurrency`) 정해진 시간(기본 60초, `--seconds`) 동안 중재 회차를 asyncio로 동시에 돌린다. 어댑터가 호출마다 이벤트 루프에 한 번 양보하므로 회차가 실제로 섞여 실행된다. 레벨마다 완료 회차, 처리량(회/s), 회차 지연 p50·p95·p99(ms), 최대 동시 진행 수, 1초 간격 RSS 표본의 시작·끝·최고값과 1,000회당 증가량을 `runtime_load.json`에 쓴다. 회차가 하나라도 실패하면 실패 수와 첫 오류를 담아 중단하고, `--tracemalloc`을 주면 할당 증가 상위 위치를 함께 남긴다. `make quality`는 짧은 시간·낮은 동시성으로만 돌린다(`tests/benchmarks/test_runtime_load.py`).
- 재시작 실측: `make bench-restart`는 `tests/benchmarks/restart_recovery.py`로 영속 로그가 쌓일수록 재시작이 얼마나 느려지는지 잰다. 기록 수(기본 1천·1만·10만)마다 효과 저널은 SECURE 런타임의 실제 `ctx.call`로, 승인 원장과 재생방지 로그는 각 공개 API로 fsync를 거쳐 만든다. 각 로그를 RESTORE 모드로 다시 열 때의 p50·최댓값 시간, 파일 크기(MB), 기록당 바이트를 앵커가 있을 때와 없을 때로 나누어 `restart_recovery.json`에 쓰고, 전체 SECURE 런타임 재시작 시간, 재시작 직후 첫 호출 시간, JSONL 감사 로그의 실행당 KB, 기록 수에 따른 증가 지수(log-log 기울기, 1이면 선형)를 함께 기록한다. 같은 프로세스에서 다시 여는 방식이라 OS 페이지 캐시는 데워진 상태다. `make quality`는 적은 기록 수로만 돌린다(`tests/benchmarks/test_restart_recovery.py`).
- 오류 메시지 형식: `모듈 경로: 대상: 사유`이며 모듈 경로는 `motif/agent` 아래 상대 경로다(예: `ext/otel.py: max_open_runs: must be at least 1`). `motif.viewer`는 패키지 이름을 붙인다(예: `motif/viewer/cli.py: dev: 127.0.0.1:8000: Address already in use`). `reason` 속성으로 코드를 싣는 예외 중 `MediationDenied`와 `ApprovalError`는 감사 이벤트의 `reason_code`로 쓰이므로 코드 값 자체를 메시지로 쓴다. `ApprovalStateInvalid`, `PolicyStateInvalid`, `ReplayStateInvalid`, `ReceiptRecordRefused`, `ReceiptSetRefused`는 코드를 `reason`에 싣고 메시지는 위 형식을 따른다(예: `core/bundle.py: state: <코드>`).

### 앱 시험 도구(`motif.agent.sdk.testing`)

앱 개발자가 실제 모델·검색·DB 없이 에이전트와 블록을 결정적으로 시험할 때 쓴다. 운영 코드에서 쓰지 않는다.

```python
from motif.agent.sdk.testing import RecordedEvents, Scripted

model = Scripted(["not", "an", "object"], {"label": "REFUND"})  # 첫 응답은 계약 위반
provider = ModelProvider("support-llm", model)
recorded = RecordedEvents()
runtime = Runtime.development(providers=[provider], observers=[recorded])
async with runtime.run("run-1") as ctx:
    found = await classify(ctx, "환불", LABELS, model=provider, attempts=2)
assert found.label == "REFUND" and len(model.requests) == 2
```

- **`Scripted(*responses)`:** 호출될 때마다 받은 요청을 `requests`에 남기고 응답을 차례로 돌려준다. 마지막 응답은 계속 반복한다. 응답이 하나도 없으면 `sdk/testing.py: responses: at least one response is required`로 거부한다.
- 요청 하나를 받아 응답을 돌려주는 `async` 함수 자리 어디에나 쓴다: `Runtime.development(models={이름: Scripted(...)})`의 모델 함수(요청은 dict), `ModelProvider`·`SearchProvider`·`MasterProvider`·`SqlProvider`의 함수(요청은 `ModelRequest`·`SearchRequest`·`MasterQuery`·`SqlQuery`), `json_adapter(Scripted(...))`.
- 저장소의 표준 블록 시험(`tests/blocks`)도 이 도구를 쓴다.
- **`RecordedEvents()`:** `observers=[recorded]`로 넘기면 감사 이벤트를 `recorded.events`에 순서대로 모은다. `recorded.types()`는 이벤트 종류 목록이다. 관측자는 `observe(event)` 메서드를 가진 객체여야 하므로 `list.append`를 그대로 넘기면 모이지 않는다. 관측자나 트레이스 연결이 예외를 던져도 실행과 판정은 바뀌지 않으며, 원인은 표준 `logging`의 모듈 로거에 `exc_info`와 함께 경고로 남는다.

## 저장소에서 개발하기

이 절은 `motif-agent`에 코드를 더하거나 고치는 개발자를 위한 안내다. 환경을 만들고, 변경 종류별로 어디를 고칠지 찾고, 표준 블록 하나를 추가해 보며, 병합 전에 통과해야 할 검사를 확인한다. 에이전트를 만들어 쓰는 방법은 3~4절, 구성요소 책임은 6절, 시험 구성은 9절을 본다.

### 개발 환경 준비

사전 요구사항은 Python 3.12 이상과 패키지 관리자 [uv](https://docs.astral.sh/uv/)다. 시험은 POSIX 전용 모듈(`ext/fileio.py`)을 쓰므로 Linux나 macOS에서 실행한다.

1. 저장소를 받고 잠금 파일 그대로 환경을 만든다.

   ```bash
   git clone https://github.com/motif-agent/motif-agent
   cd motif-agent
   uv sync --frozen
   ```

   개발 의존성 그룹(`dev`)에 `mypy --strict`가 확장 모듈을 검사하는 데 필요한 선택 의존성이 들어 있다. 문서 파싱 블록을 실행하려면 `uv sync --frozen --extra pymupdf`처럼 extra를 더한다.

2. 전체 검사를 실행한다.

   ```bash
   make quality
   ```

   `ruff`(린트와 형식), `mypy --strict`, `pytest`를 차례로 실행한다. 어느 단계든 실패하면 `make`가 0이 아닌 코드로 끝난다. motif-agent의 `tests/`에는 퀵스타트 실행과 패키지 구성 시험만 있다. 아래에서 말하는 구조 규칙 시험(`tests/conformance`), 메모리 시험(`tests/memory`), 표준 블록 시험(`tests/blocks`), 카탈로그 시험(`tests/devtools`)과 커버리지 90% 기준은 원본 agent-base-code 저장소에 남아 있고 아직 옮기지 않았다.

### 패키지 빌드

```bash
make build
```

`uv build`가 `dist/`에 wheel(`motif_agent-<버전>-py3-none-any.whl`)과 sdist(`motif_agent-<버전>.tar.gz`)를 만든다. wheel에는 `motif/agent/` 전체와 `py.typed`가 들어가고 `motif/__init__.py`는 들어가지 않는다. sdist에는 `src/motif`, `tests`, `README.md`, `LICENSE`, `pyproject.toml`이 들어간다.

빌드한 wheel을 새 가상환경에 설치해 확인한다. motif-viewer는 PyPI에서 함께 설치된다.

```bash
uv venv /tmp/motif-check && uv pip install --python /tmp/motif-check dist/motif_agent-*.whl
```

```bash
/tmp/motif-check/bin/python -c "import motif.agent.sdk, motif.viewer; print('ok')"
```

### PyPI 배포

`.github/workflows/publish.yml`이 `v*` 태그 푸시에서 `make quality` → `uv build` → TestPyPI → PyPI 순서로 올린다. 업로드는 API 토큰 없이 Trusted Publishing(OIDC)을 쓴다.

1. PyPI와 TestPyPI에서 `motif-agent` 프로젝트의 Trusted Publisher로 저장소 `motif-agent/motif-agent`, 워크플로 `publish.yml`, 환경 `pypi`·`testpypi`를 등록한다.
2. GitHub 저장소 설정에 환경 `pypi`·`testpypi`를 만든다.
3. 필수 의존성 motif-viewer가 PyPI에 있는지 확인한다(`motif-viewer>=0.1,<0.2`). 의존 범위를 벗어나는 뷰어 버전만 있으면 `pip install motif-agent`가 실패한다.
4. `pyproject.toml`의 `version`을 올리고 같은 버전의 태그를 푸시한다. 0.1.0은 이미 PyPI에 게시돼 있고 PyPI는 같은 버전을 다시 받지 않으므로 다음 배포는 새 버전 번호를 쓴다.

```bash
git tag v0.1.1 && git push origin v0.1.1
```

### 저장소 구조와 의존 방향

```text
src/motif/agent/
  core/      중재 커널, 정책, Receipt, 효과 저널 계약 (표준 라이브러리만 사용)
  sdk/       공개 API: Runtime, Context, 데코레이터, 보안 구성
  ext/       확장: 서명, 영속 저장소, 감사 저장소, 분석기, OpenTelemetry, LangChain
  bridge/    외부 SDK·프로세스 경계를 커널에 잇는 장치
  blocks/    표준 블록 (블록마다 디렉터리 하나)
  devtools/  매니페스트, CLI, 슬롯 진단
tests/       퀵스타트·패키지 구성 시험과 core·sdk·bridge·ext·blocks 회귀 시험
```

`motif`는 motif-viewer와 함께 쓰는 네임스페이스 패키지라 `src/motif/__init__.py`를 두지 않는다. 앱 예제와 제품별 참고 코드는 [motif-agent/examples](https://github.com/motif-agent/examples)에, 구조 뷰어는 [motif-viewer](https://github.com/motif-agent/motif-viewer)에 있다.

가져오기(import) 방향은 아래 표와 같다. 원본 저장소에서는 `tests/conformance/test_architecture_fitness.py`가 이 규칙을 고정했으며, motif-agent에는 이 시험을 아직 옮기지 않았다.

| 패키지 | 가져올 수 있는 것 |
|---|---|
| `motif.agent.core` | 표준 라이브러리, `motif.agent.core` |
| `motif.agent.sdk` | `motif.agent.core`, 표준 라이브러리. `motif.agent.ext`는 가져오지 않는다 |
| `motif.agent.ext` | `motif.agent.core`, `motif.agent.ext`, `motif.viewer`(`analyzer_facts`가 `motif.viewer.analysis`를 쓴다), 표준 라이브러리, 확장별 선택 의존성. `motif.agent.sdk`는 가져오지 않는다 |
| `motif.agent.blocks` | `motif.agent.sdk`, 다른 블록, 표준 라이브러리, 블록별 선택 의존성(현재 `text_to_sql`의 `sqlglot`. `parse_document`의 `pymupdf`·`docling`은 `importlib`로 실행 시 가져온다) |
| `motif.agent.devtools` | `motif.agent.core`·`motif.agent.sdk`·`motif.agent.ext`·`motif.viewer`, 표준 라이브러리. 다른 패키지는 `motif.agent.devtools`를 가져오지 않는다 |
| `examples` | `motif.agent.sdk`, `motif.agent.blocks`, `motif.agent.ext`, 다른 예제, 표준 라이브러리 |
| `examples/deploy` | 위에 더해 `motif.agent.core`(SECURE 구성 요소), 자기 모듈, `fastapi`·`pydantic`·`uvicorn` |

`motif.agent.core`·`motif.agent.sdk`·`motif.agent.ext`·`motif.agent.bridge`·`motif.agent.devtools` 어디에서도 `motif.agent.blocks`를 가져오지 않는다.

### 변경 종류별 시작 위치

| 하려는 일 | 시작 위치 | 먼저 확인할 것 |
|---|---|---|
| 업무용 에이전트 추가 | [motif-agent/examples](https://github.com/motif-agent/examples)의 `examples/` | 4절 |
| 표준 블록 추가 | `src/motif/agent/blocks/<이름>/` | 아래 "표준 블록 추가하는 방법" |
| 연결 장치나 저장소 구현 추가 | `src/motif/agent/ext/` 또는 `src/motif/agent/bridge/` | 새 기능은 기존 SDK 위의 확장으로 먼저 구현한다. 이 패키지는 `motif.agent.sdk`를 가져올 수 없으므로 컨텍스트를 `MediatedContext`로 받는다(1절) |
| 보안·실행 계약 변경 | `src/motif/agent/core/` | 실패 시험을 먼저 쓰고, 의도한 이유로 실패하는 것을 확인한 뒤 구현한다. 필수 통제를 바꾸면 선별 변이 시험도 한다 |
| 프레임워크가 소유한 컨테이너 추가 | 해당 모듈 | "메모리 상한 규칙" |

### 표준 블록 추가하는 방법

전제 조건: 개발 환경 준비를 마쳤고, 새 블록이 `motif.agent.sdk`와 표준 라이브러리만으로 구현된다. 아래 `shout`는 설명용 예시이며 저장소에 있는 블록이 아니다.

1. 디렉터리를 만들고 블록 함수를 쓴다. 기존 블록은 `block.py`(데코레이터가 붙은 함수), `service.py`(순수 로직), `verifiers.py`(짝 검증기, 필요할 때만), `__init__.py`(공개 이름)로 나뉜다. 가장 작은 예는 `src/motif/agent/blocks/render_template/`(`verifiers.py` 없음)이고, 네 파일을 모두 갖춘 가장 작은 예는 `src/motif/agent/blocks/structured_output/`다.

   ```python
   from motif.agent.sdk import Context, block


   @block(role="shout", description="문장을 대문자로 바꾸기")
   async def shout(ctx: Context, text: str) -> str:
       return text.upper()
   ```

   `role`과 `description`이 매니페스트와 뷰어 카탈로그에 그대로 보인다. 프롬프트·라벨·규칙 같은 문구는 코드에 두지 않고 호출 인자로 받는다(11절 공통 규칙).

2. 시험을 `tests/blocks/test_<이름>.py`에 쓴다. 블록은 `Runtime.development()`로 만든 컨텍스트에서 직접 호출할 수 있다. 모델이나 검색이 필요하면 `motif.agent.sdk.testing.Scripted`로 응답을 고정한다(9절).

   ```python
   from motif.agent.sdk import Runtime
   from motif.agent.sdk.nodes import NodeKind, node_spec_of


   async def test_shout_upper_cases_text() -> None:
       runtime = Runtime.development()
       async with runtime.run("run-1") as ctx:
           assert await shout(ctx, "abc") == "ABC"


   def test_shout_is_a_block_node() -> None:
       spec = node_spec_of(shout)
       assert spec is not None and spec.kind == NodeKind.BLOCK
   ```

   시험 파일 맨 위에서 `shout`를 가져온다(`from motif.agent.blocks.shout import shout`). 다음 명령이 `2 passed`로 끝나면 통과다.

   ```bash
   uv run pytest tests/blocks/test_shout.py -q
   ```

3. 블록이 외부 호출을 하면 SECURE 구성에서도 시험한다. 기존 패턴은 `tests/blocks/test_blocks_secure_posture.py`다.

4. 카탈로그와 README 표에 등록한다.
   - `src/motif/agent/blocks/catalog.py`의 `CORE_BLOCKS`에 블록을 더한다. 선택 의존성이 필요한 블록은 `sql_blocks()`처럼 의존성이 없으면 빠지게 한다.
   - 11절 "블록 목록" 표에 한 행을 더한다. 표의 "하는 일"은 `@block(description=...)`와 글자까지 같아야 하며, `tests/devtools/test_catalog.py`의 `test_standard_block_descriptions_match_the_readme_block_table`이 이를 확인한다.
   - 이 README의 "표준 블록 22종" 표현(2절)도 함께 고친다.

5. 결과를 확인한다.

   ```bash
   uv run pytest tests/blocks tests/devtools tests/conformance -q
   ```

   실패하면 다음 표를 본다.

### 자주 만나는 실패

| 실패 메시지(일부) | 원인 | 해결 |
|---|---|---|
| `blocks/<디렉터리>/<파일> imports <모듈>` | 블록이 `motif.agent.sdk`·다른 블록·표준 라이브러리 밖의 모듈을 가져왔다 | 가져오기를 `motif.agent.sdk`로 바꾸거나, 정말 필요한 선택 의존성이면 `OPTIONAL_THIRD_PARTY_BLOCKS`에 근거와 함께 등록한다 |
| `classify these containers in CLASSIFIED: [...]` | `core`·`sdk`·`ext`에 크기가 늘 수 있는 컨테이너를 추가했는데 분류하지 않았다 | `tests/conformance/test_bounded_state.py`의 `CLASSIFIED`에 `configured`·`scoped`·`capped` 중 하나로 적는다 |
| `Required test coverage of 90% not reached` | 새 코드를 시험이 덮지 못한다 | 시험을 더한다. 기준을 낮추지 않는다 |
| `ruff format --check` 실패 | 형식이 규칙과 다르다 | `uv run ruff format src tests`를 실행하고 변경분을 확인한다 |

### 메모리 상한 규칙

프레임워크가 소유한 상태는 누적 실행 수와 무관한 상한을 구조로 보장해야 한다(Bounded by Construction). 개발자가 지킬 일은 다음이다.

- `src/motif/agent/{core,sdk,ext}`에 크기가 늘 수 있는 컨테이너를 추가하면 `CLASSIFIED`에 분류를 적는다. 새로 `unbounded`나 `uncapped_window`를 적지 않는다. 고정된 위반 수는 줄어들기만 한다.
- 위반을 고치면 해당 분류와 고정 수를 고치고, 더는 실패하지 않는 strict xfail 표시를 지운다.
- 실행 종료 경로를 바꾸면 정상 종료, 예외, 취소, 중단·재개, 감사 기록 실패, 동시 실행에서 회수가 되는지 `tests/memory/`와 불변식 시험으로 확인한다.
- 상태 전이(실행 수명주기, 효과 예약, 체크포인트 세대 교체)는 I/O 없는 순수 함수로 쓴다. 작은 범위의 모든 순서를 전수 탐색 시험으로 확인할 수 있어야 하기 때문이다.

> ⚠️ 주의: `test_bounded_state.py`의 AST 검사는 후보를 찾는 보조 수단이다. 통과가 상한의 증명은 아니므로 회수 시험(`tests/memory/`)과 `make bench-load`의 RSS 측정을 함께 본다(9절).

### 코드 작성 규칙

- 코드에 주석과 docstring을 쓰지 않는다. 이름이 뜻을 담는다. `# type: ignore`, `# noqa`, `# pragma`, `# fmt`, 셔뱅, 인코딩 선언 같은 도구용 지시 주석만 예외다.
- 오류 메시지 형식은 9절을 따른다.
- 같은 책임과 판단은 한 곳에만 둔다. 실제 요구사항이 없는 추상화, Protocol, Registry, Manager, Engine을 만들지 않는다.
- README는 한국어로 쓰고 현재 코드만 설명한다.

### 브랜치와 병합

1. `main`에서 직접 작업하지 않는다. 세션 브랜치 `claude/*`에서 작업 단위 브랜치 `feat/*`를 분기한다.
2. `feat/*` 작업은 요구사항 분석, 기능별 분해, 작은 단위 구현, 코드리뷰(스타일·원칙), 철학 부합 확인 순으로 하며, 5단계를 모두 통과하기 전에는 병합하지 않는다.
3. 완료한 `feat/*`는 squash merge로 세션 브랜치에 병합하고, 세션 브랜치는 병합할 때마다 `main`을 동기화한다.
4. 마무리로 README를 갱신하고 `make quality`를 통과시킨 뒤 세션 브랜치를 푸시한다.

> ⚠️ 주의: `main` 병합, 패키지 배포, 버전 태그, 원격 브랜치 삭제, 강제 푸시, 실제 데이터 삭제는 저장소 소유자의 명시적 승인 뒤에만 한다.

## 10. 알려진 한계

- **인프로세스 격리 없음:** `Runtime` 객체에 접근하는 코드는 발급기의 서명자(Receipt·라벨)를 꺼내 유효한 증적과 비공개 해제를 만들 수 있다. 비대칭 서명은 검증 측이 서명 재료를 갖지 않게 할 뿐이다. 커널을 직접 조작하면(`runtime.kernel.replace_adapter` 등) SDK의 구성 검증과 승인 래핑을 거치지 않으며 SDK 보장 밖이다.
- **효과 저널은 `TOOL_CALL`만 다룬다:** 외부 변경 효과를 `INVOKE`·`STATE_WRITE` 종류로 등록하면 `ctx.invoke`로 저널 없이 실행된다. `recovery`는 `TOOL_CALL` 경로에만 선언할 수 있고 다른 종류의 경로에 선언하면 `Runtime.local`이 `sdk/runtime.py: recovery: ...`로 거부하지만, `recovery` 없이 등록된 부수 효과는 프레임워크가 알아낼 수 없다.
- **앵커:** 앵커가 없거나 키가 없으면 로그 통째 교체와 앵커보다 한 개 앞선 위조 기록을 막지 못한다. 항상 BOOTSTRAP으로 띄우는 배포는 보호되지 않는다. 앵커 파일을 지운 로그는 genesis 기록 하나만 남게 잘라도 열리지 않는다.
- **폐기:** 기록에 실패한 폐기(`RevocationNotDurable`)는 이 프로세스에서만 유효하며, 상태 로그가 쓰기 불가이고 `minimum_version`이 없으면 재시작 후 다시 받아들여질 수 있다.
- **남은 TOCTOU 창:** 어댑터 코루틴 생성과 첫 명령 사이, 가드 통과와 번들 하드 만료 사이에서는 폐기·만료 뒤에도 효과가 시작될 수 있다. 시작된 실행은 취소되지 않는다.
- **Permit은 소지자 토큰이다:** executor 바인딩은 실수로 넘어간 Permit만 막는다. 어떤 정책 알림이든 발급된 모든 Permit을 무효로 만든다(수명 30초).
- **라벨:** 출처 경로 밖에서 읽은 값은 에이전트가 `read_signed`/`read`를 호출해야 추적된다. 라벨 최고값과 비공개 해제 grant는 메모리에만 있고 만료가 없다. grant는 실행의 현재 라벨이 grant를 받을 때의 입력 라벨 이내일 때만 적용되며, 그 뒤 더 민감한 값을 읽으면 다시 비공개 해제를 받아야 한다.
- **정보 흐름 통제의 범위:** 목적지 허용 등급은 `MODEL_CALL`, 커널 `RELEASE`, `TOOL_CALL`, `INVOKE` 경로와 `ctx.release`에 적용되고 `STATE_WRITE` 경로에는 적용되지 않는다. 라벨은 값이 아니라 실행 단위이므로 높은 라벨을 본 뒤에는 그 값과 무관한 도구 호출·조회·송출도 막히며, 출처 경로 자체(예: 고객 DB 조회)도 다시 부르려면 목적지로 선언해야 한다. 비공개 해제 grant는 커널 `RELEASE`와 `ctx.release`에만 적용되고 `MODEL_CALL`·`TOOL_CALL`·`INVOKE`에는 적용되지 않는다. `ctx.release`는 송출 판단을 시작할 때의 실행 라벨로 확인하므로, 그 송출 중 검증기의 조회가 올린 라벨은 그 송출에 반영되지 않는다. 재개 실행에서 저널로 재생된 도구 호출은 커널을 다시 지나지 않으므로 다시 확인되지 않는다.
- **승인 결속의 범위:** 승인 grant는 요청자(`PrincipalRef`)·테넌트·요청 내용(경로·payload 다이제스트)에 묶이고 행위자·서비스·실행에는 묶이지 않는다. 같은 요청자를 대신하는 다른 에이전트나 서비스도 같은 승인을 소비할 수 있다.
- **재생방지 로그:** UTF-8로 인코딩할 수 없는 키나 `run_id`는 기록하지 않고 그 요청만 거부한다(`unencodable_request`). 위임 증명은 같은 실행 안에서 다시 제시하면 받아들이고(보안 키 기준) 다른 실행에서는 거부한다. 외부 `run_id`는 외부 입력으로 정하지 않는다.
- **Receipt 만료:** Receipt 수명은 5분 고정이다. 수명은 PASS를 송출 근거로 쓸 수 있는 기간이며, `ctx.release`는 만료된 PASS를 다시 발급하지 않고 `invalid_receipt:<차원>:['expired']`로 보류(ABSTAIN)한다. FAIL과 UNKNOWN의 차단 효과는 수명과 무관해서, 같은 실행·같은 값에서는 시간이 지나는 것만으로 풀리지 않는다. 다만 같은 검증기가 같은 값을 다시 검증해 받은 새 Receipt는 앞선 UNKNOWN이나 만료된 Receipt를 대체한다(검증기의 일시적 장애로 생긴 UNKNOWN은 `ctx.verify`로 다시 검증하면 된다). 만료되지 않은 FAIL은 대체되지 않는다. 사람 검증 Receipt가 없어서 HUMAN_REVIEW가 된 경우는 다른 Receipt가 만료되면 결정이 ABSTAIN으로 표시된다(송출 조건은 그대로다). Receipt 원장은 메모리에 있어 프로세스를 다시 띄우면 차단 효과도 사라진다. `ctx.release`가 스스로 발급하는 Receipt는 증거 없이 검증기를 실행한다. 만료된 FAIL의 진단은 이후 발급 때 정리되어 진단 없이 BLOCK될 수 있다.
- **런타임 시계:** `Runtime.local`의 기본 시계는 SECURE posture에서 `wall_clock`, 개발 posture에서 스스로 흐르지 않는 `VirtualClock`이다. SECURE에서 `VirtualClock`을 명시하면 호스트가 진행시키지 않는 한 Receipt TTL·`max_age`·Permit 수명은 지나지 않는다. 런타임 시계는 Permit·Receipt·봉인 집합에만 쓰인다. 정책 번들 홀더, 승인 장부, 재생방지 로그처럼 호출자가 만들어 넘기는 구성요소는 각자 받은 시계를 쓰므로 같은 시계를 넘기는 것은 호출자 책임이다. 실제 시계에서 Permit 30초와 Receipt 5분은 바꿀 수 없고, 검증 뒤 5분이 지난 PASS는 다시 검증해야 한다. 실제 시계가 뒤로 가면 만료된 Permit·Receipt가 다시 유효해진다.
- **Bounded by Construction 미충족:** 프레임워크 상태가 누적 실행 수와 무관한 상한을 갖는다는 불변식을 아직 지키지 못한다. 확정 효과의 `effect_id`는 효과 저널 색인에, `JournaledBackend`가 끝낸 실행은 `InMemoryRunStore`에 남는다. 그 밖에 정책 폐기 기록, 녹화 원장, 상태 로그의 메모리 사본(`FileStateLog._records`)이 누적에 비례한다. 전체 목록은 `tests/conformance/test_bounded_state.py`에 있다.
- **상한이 있는 상태:** 다음은 항목 수(일부는 바이트까지) 상한을 갖고, 상한에 닿으면 만료된 항목만 정리한 뒤 상태를 만들기 전에 사유 코드로 거부한다. 유효한 보안 상태는 상한을 맞추려고 축출하지 않는다. 미실행 Permit(`Runtime.local(limits=RuntimeLimits(max_outstanding_permits=4096))`, `permit_capacity_exceeded`), Receipt 증거 기록(`evidence_view`를 넘긴 `ReceiptAuthority`에서만 저장, `max_evidence_records=65536`, `evidence_capacity_exceeded`), 승인 장부(`ApprovalLedger(max_live_requests=10000)`, `approval_capacity_requests`. 요청자 종류·ID, 대상 다이제스트, 테넌트는 각각 256바이트를 넘으면 `approval_field_too_long`으로 입구에서 거부한다. 승인은 실행에 묶이지 않으므로 실행 범위로 두지 않는다), 위임 증명 재생방지(`InMemoryReplayGuard`·`FileReplayGuard`의 `max_entries=65536`, `delegation_replay_capacity_exceeded`. 키와 실행 키를 합쳐 UTF-8 512바이트를 넘는 항목은 `delegation_replay_entry_too_large`로 입구에서 거부한다. 영구 가드는 복원 시 유효 증명이 상한을 넘거나 항목이 512바이트를 넘으면 구성을 거부한다), 메모리 녹화 금고(`RecordVault(max_recordings=10000, max_bytes=64MiB)`. 파일 금고 `FileRecordVault`는 `max_recordings=10000`과 한 건 `max_recording_bytes=8MiB`, `VaultCapacityExceeded`. 호출이 끝난 뒤 저장하므로 가득 차면 호출은 이미 일어난 상태에서 예외가 난다). `ReceiptIssuer`의 메모리 진단만 파생 정보라서 가장 오래된 것부터 버리는 고정 크기 링이다(1,024건. 진단은 생성 시 Receipt당 10개·필드당 200자로 잘리므로 크기가 묶여 있다). 바이트 예산을 따로 세는 곳은 크기를 입구에서 묶을 수 없는 모델 요청·응답 원문을 보관하는 녹화 금고뿐이다. 기본값은 운영 부하로 검증한 값이 아니다.
- **메모리 증가:** 효과 저널의 메모리 색인(`effect_id`별 상태 이력과 메타)은 항목을 지우지 않는다. 효과 중복 방지를 위해 남기는 것이지만 상한이 없어, 한 프로세스가 실행을 계속 받으면 메모리가 실행 수에 비례해 는다. Receipt 원장·라벨·비공개 해제 승인은 실행이 끝나면 지워진다. `make bench-load`의 `secure_jsonl_audit` 실측에서 회차당 약 1.3KB씩 늘었다.
- **재시작 시간:** 상태 로그와 효과 저널은 genesis부터 다시 읽으므로 재시작 시간이 기록 수에 비례한다. `make bench-restart` 실측에서 효과 저널·승인·재생방지 로그가 각각 10만 건일 때 전체 SECURE 런타임 재시작은 p50 약 7.6초였고, 앵커가 있으면 기록마다 HMAC을 확인해 로그 열기가 1.3~1.5배 느렸다.
- **진단:** `diagnostic_records`를 주지 않으면 발급기 메모리에만 있어 재시작 시 사라진다. 주면 `detail`이 저장소에 평문으로 남는데, `detail`의 민감정보 배제는 강제되지 않는다. 프레임워크는 기록을 지우지 않는다.
- **부분 송출 예제:** `claims` 밖의 텍스트(안내 문구 등)는 인용 검증기가 검사하지 않는다. 주장마다 Receipt가 추가로 발급된다.
- **시계:** 번들 만료는 시계를 그대로 신뢰해 시계가 뒤로 가면 만료된 번들이 다시 신선해진다. 재생방지 로그는 스큐보다 큰 역행에서 모든 요청을 거부한다.
- **정책 로그 복원**은 완화 승인 서명을 다시 검증하지 않는다(앵커 키를 가진 쪽은 기록 가능).
- 환경 증적과 승인 grant의 기본 서명은 HMAC이다.
- **OpenTelemetry 연결:** `OtelBridge`는 실행 종료 이벤트가 올 때까지 실행별 span을 열어 둔다. 종료 이벤트가 없는 실행(`Context`만 쓴 실행, `link` 뒤 감사 기록에 실패한 이벤트의 span)이 쌓이면 열린 실행 수가 `max_open_runs`(기본 1024)를 넘을 때 가장 오래된 실행의 span을 모두 `unfinished` 오류 상태로 끝내고 상태를 버린다. 자식이 부모보다 먼저 연결되면(검증기의 모델 호출은 `verification.completed`보다 먼저 기록된다) 부모 span을 실행 루트 아래에 먼저 열어 자식 span의 부모를 감사 기록의 `parent_operation_id`와 맞추며, 부모 span은 자기 이벤트가 오면 이름이 바뀌고 끝난다. 이렇게 먼저 연 부모 span은 나중에 기록된 부모의 `parent_operation_id`가 아니라 실행 루트 아래에 남고, 끝내 보고되지 않은 부모는 실행 종료 시 `unfinished`로 끝난다.
- `JournaledBackend`의 복구는 에이전트를 처음부터 다시 실행하며 기록된 효과만 재생한다. 실행 기록 저장소는 인메모리다. 실행 중 저장소에서 그 실행의 기록이 사라지면 다음 `ctx.call`과 실행 종료가 `BackendError`(`sdk/backend.py: run: '<run_id>' has no stored record`)로 멈추고 기록을 다시 만들지 않는다. 이때 이미 실행된 효과는 효과 저널에 확정으로 남고, 실행 종료 감사 이벤트는 남지 않는다. `recover_interrupted()`는 실제로 중단으로 표시한 실행만 돌려주며, `running()`에 나왔지만 기록을 읽을 수 없는 실행은 건너뛴다.
- 평가 시나리오는 스크립트 모델과 합성 데이터만 쓴다.
- **LangChain 연결:** `mediated_tool`은 인자를 JSON으로 실어 나르므로 인자 스키마가 중첩 pydantic 모델을 객체로 넘기면 실행 전에 `UnverifiableValue`로 거부된다. `MediatedChatModel`은 토큰 단위 스트리밍과 응답 메타데이터를 제공하지 않는다. 실모델로는 시험하지 않으며 시험은 스크립트 LangChain 모델로 계약만 확인한다.
- **표준 블록:** 모델 경로가 프로바이더 객체에서 나오므로 정적 분석(`motif.agent.ext.analyzer.check`)은 블록의 모델 호출을 확정하지 못한다. 매니페스트는 모듈 수준 프로바이더를 블록 호출의 인자로 직접 넘긴 경우에만 호출한 쪽에서 그 경로로 가는 간선을 만든다. 매개변수나 지역 변수로 받은 프로바이더는 잇지 못하고 그 경로는 참조되지 않음으로 남는다. 실행 시 중재와 감사는 그대로 적용된다. `ModelProvider.complete`를 직접 부르면 중재를 거치지 않는다. 모델을 쓰는 블록의 정확도는 시험하지 않으며 시험은 스크립트 응답으로 계약만 확인한다.
- **기록 파일 권한:** 감사 저장소(JSONL·SQLite), 효과 저널, 녹화 원장, 상태 로그 파일은 umask와 관계없이 소유자 전용(0600)으로 만든다. SQLite의 -wal·-shm·-journal 부속 파일도 본 DB 파일의 권한을 따른다. 이미 있는 파일이나 부속 파일이 그룹·기타 사용자에게 열려 있으면 기록이나 열기 전에 거부한다(감사 저장소는 `AuditUnavailable`, 효과 저널·녹화 원장은 `JournalCorrupt`, 상태 로그는 `StateLogCorrupt`). 판단은 `ext/fileio.py`의 `group_or_other_access` 한 곳에서 한다. 파일 생성과 SQLite 연결 사이의 틈, 심볼릭 링크 추적은 디렉터리 권한을 전제로 한다.
- **정책 상태 복원:** 현재 번들이 되는 마지막 수락 기록은 최초 수락과 같은 서명·형식 검증을 다시 거치며 실패하면 `PolicyStateInvalid`로 구성을 거부한다. 중간 기록은 서명을 다시 검증하지 않으므로 로그를 쓸 수 있는 공격자는 복원 거부(서비스 거부)를 일으킬 수 있고, 완화 승인은 로그에 남지 않으므로 앵커 없이 운영하면 승인 없이 거부됐던 완화 번들을 마지막 수락으로 끼워 넣을 수 있다.
- **감사:** 감사 저장소는 위변조 방지 로그가 아니다(해시 체인·앵커 없음). 같은 외부 `run_id`로 `run()`을 다시 열면 새 보안 키를 받으므로 실행 범위 보안 상태가 이어지지 않는다. 위임 증명 재생방지도 보안 키에 묶여 이전 실행에서 쓴 증명은 새 실행에서 거부된다. 효과 저널은 외부 `run_id`·효과 ID 기준이므로 효과 ID는 실행마다 달라야 하고 `run.started`는 열 때마다 남는다. `NativeBackend`는 끝난 실행의 ID를 기억하지 않으므로 끝난 `run_id`를 다시 받으면 새 실행으로 열며(열려 있는 같은 ID만 거부), 같은 효과 ID의 호출은 효과 저널이 거부한다. 기록 실패로 디스패치하지 않은 승인은 소비된 채로 남는다. 정책 번들을 쓰는 런타임에서 `@agent`의 `requires`는 실행 시 검사만 한다.

- **사람 검증:** 반려 판정은 증거의 `request_id`로만 찾으므로, 다른 원문에 대한 반려 요청 ID를 증거로 넣으면 이 원문이 FAIL로 막힌다(송출이 막히는 쪽으로만 틀린다). 사람 PASS는 `ctx.verify` 시점에 소비되므로 그 뒤 다른 차원 때문에 송출이 막혀도 판정은 다시 쓸 수 없고 새 검토가 필요하다. 결속하는 주체는 요청자와 테넌트이고 행위자·서비스는 묶지 않는다(승인 장부와 같다). 원문 보관은 앱의 책임이다. 검토 화면과 Viewer의 판정 기능은 없다.

## 11. 표준 블록(`motif.agent.blocks`)

블록은 에이전트 본문에서 부르는 일반 `@block` 함수다. 프롬프트·라벨·규칙은 모두 호출 인자이며 프레임워크는 프롬프트 문구를 갖지 않는다.

### 프로바이더(`motif.agent.blocks.repository`)

프로바이더는 호출 경로와 등록할 어댑터를 함께 가진 객체다. 실제 통신은 앱이 넘기는 `async` 함수가 하고, 블록은 `ctx.invoke`로만 부르므로 프로바이더의 어댑터를 런타임에 등록해야 한다. 등록하지 않은 프로바이더는 커널이 거부한다. 함수를 직접 부르면 중재를 거치지 않는다.

| 프로바이더 | 경로 | 앱이 주는 함수 | 응답 계약 |
|---|---|---|---|
| `model.ModelProvider(name, complete)` | `(MODEL_CALL, name, MODEL_ACTION)` | `ModelRequest(instruction, input, parameters)` → JSON 객체 | 블록마다 다르다 |
| `search.SearchProvider(name, search)` | `(INVOKE, name, "search")` | `SearchRequest(query, limit, parameters)` → JSON 객체 | `{"documents": [{"id", "text", "score"?, "metadata"?}]}` |
| `master.MasterProvider(name, lookup)` | `(INVOKE, name, "lookup")` | `MasterQuery(kind, mention, parameters)` → JSON 객체 | `{"records": [{"code", "name", "score"?}]}` |
| `sql.SqlProvider(name, query)` | `(INVOKE, name, "query")` | `SqlQuery(sql, maximum_rows, parameters)` → JSON 객체 | `{"columns": [str], "rows": [[값]]}` |

```python
from motif.agent.blocks.classify import AllowedLabelVerifier, Label, classify
from motif.agent.blocks.repository.model import ModelProvider

support_llm = ModelProvider("support-llm", complete=call_my_vendor)
runtime = Runtime.development(providers=[support_llm])
runtime = Runtime.local(..., adapters={support_llm.route: support_llm.adapter})
```

LLM, 전용 NER·분류 모델, 결정 모델 모두 `ModelProvider`로 등록한다. 응답이 계약과 다르면 `ModelResponseInvalid`·`SearchResponseInvalid`·`MasterResponseInvalid`·`SqlResponseInvalid`로 거부한다. 벡터 검색·BM25 같은 구현체는 제공하지 않는다.

모델 응답 JSON에 선택 키 `usage`(`input_tokens`·`output_tokens` 또는 `prompt_tokens`·`completion_tokens`, 0 이상의 정수)를 넣으면 요청·응답 녹화본(`motif.agent.ext.replay.Recorder`)을 읽는 평가 도구가 토큰 수를 셀 수 있다. 프레임워크는 이 키를 해석하지 않는다. 모델을 쓰는 표준 블록(`classify`, `extract`, `generate`, `resolve_date`, `text_to_sql`)은 이름 붙은 키만 읽고 `usage` 같은 다른 키는 무시한다. `structured_output`은 응답 전체를 앱의 `parse`에 넘기므로 앱이 다루는 키를 정한다. 이 키는 감사 이벤트에 실리지 않는다.

### 모델 응답 공통 규칙

모델을 쓰는 블록 7종(`classify`, `extract`, `generate`, `resolve_date`, `route`, `structured_output`, `text_to_sql`)은 같은 규칙으로 모델 응답을 읽는다. 규칙은 `motif.agent.blocks.repository.model`의 `read_within_attempts`, `require_attempts`, `unit_confidence` 한 곳에 있다. `rerank`·`parse_document`와 `guardrail`의 `model_check`도 모델을 부르지만 이 규칙 밖이며 `attempts`가 없어 한 번만 묻는다.

- **요청:** `ModelRequest(instruction, input, parameters)`. `instruction`은 블록의 `prompt`(없으면 빈 문자열)이고 `input`과 `parameters`는 블록마다 정한다.
- **응답:** JSON 객체여야 하고 아니면 `ModelResponseInvalid`다. 블록은 이름 붙은 키만 읽는다. 점수·벡터 자리의 숫자가 float로 바꿀 수 없을 만큼 크면 계약 밖 응답이다.

| 블록 | 읽는 키 | 블록 전용 거부 |
|---|---|---|
| `classify` | `label`·`confidence`?, `labels`, 일괄은 `results` | `ClassificationInvalid` |
| `extract` | `entities` | `ExtractionInvalid` |
| `generate` | `text` | `GenerationInvalid` |
| `resolve_date` | `date` | `DateInvalid` |
| `route` | `destination` | `RoutingInvalid` |
| `structured_output` | 앱의 `parse`가 정한다 | `parse`의 `ValueError`·`TypeError`·`KeyError` → `StructuredOutputInvalid` |
| `text_to_sql` | `sql` | `SqlInvalid` |

- **`confidence`:** 키가 있으면 0~1의 수(불리언 제외)여야 하고 아니면 그 블록의 전용 거부로 던진다.
- **재시도:** `attempts`(기본 1)만큼 같은 요청을 보낸다. 블록 전용 거부나 `ModelResponseInvalid`면 다시 묻고, 마지막 시도의 실패는 그대로 던진다(`structured_output`은 `StructuredOutputInvalid`로 감싼다). 그 밖의 예외(중재 거부 등)는 다시 묻지 않는다.
- **`attempts` 검사:** 1 미만이면 모델을 부르기 전에 `ValueError`(`blocks/<블록>/block.py: attempts: must be at least 1`)다.
- `tests/blocks/test_model_response_contract.py`가 블록 7종 모두에 대해 이 세 규칙을 확인한다.

### 블록 목록

| 블록 | 하는 일 | 외부 호출 | 짝 검증기 |
|---|---|---|---|
| `classify` | 후보 라벨 중 고르기(의도, 감정, 범위 밖 탐지) | 모델(선택) | `AllowedLabelVerifier` |
| `extract` | 개체·슬롯 추출(위치 포함) | 모델(선택) | `SpanInSourceVerifier` |
| `normalize` | 유니코드·제어 문자·공백 정규화 | 없음 | — |
| `mask_pii` | 형식이 분명한 개인정보 탐지·마스킹 | 없음 | `PiiVerifier` |
| `link_entity` | 언급을 마스터 코드로 연결 | 마스터 조회 | `MasterCodeVerifier` |
| `resolve_date` | 한국어 날짜 표현을 실제 날짜로 | 모델(선택) | `DateVerifier` |
| `retrieve` | 검색, 임계값 이상만 남기기 | 검색 | — |
| `merge_ranked` | 여러 순위 목록 병합(RRF) | 없음 | — |
| `rerank` | 질의 관련도에 따라 검색 결과 재정렬 | 모델 또는 조회 공급자 | — |
| `parse_document` | PDF 및 이미지 문서의 페이지별 텍스트 추출 | 모델 또는 조회 공급자 | — |
| `text_to_sql` | 질문을 읽기 전용 SQL로, 정책 검사 | 모델 | `SqlPolicyVerifier` |
| `query_sql` | 정책 재검사 후 읽기 전용 SQL 실행 | SQL 소스 | — |
| `generate` | 텍스트 생성(답변·요약·재작성) | 모델 | `CitationVerifier`, `GroundingVerifier` |
| `structured_output` | 타입 있는 모델 호출 | 모델 | `SchemaVerifier` |
| `render_template` | 템플릿 응답 | 없음 | — |
| `clarify` | 빠진 필수 값 되묻기 | 없음 | — |
| `track_state` | 대화 슬롯 상태의 한 턴 갱신 | 없음 | — |
| `calculate` | 산술식 계산(`Decimal`) | 없음 | `CalculationVerifier` |
| `dispatch_tool` | 이름과 인자로 도구·블록·에이전트 실행 | 도구·블록·에이전트 | — |
| `route` | 분류 결과로 실행 경로 고르기(실행은 하지 않음) | 모델(선택) | — |
| `guardrail` | 단계별 처리 적합성·안전성 판정(ALLOW/REVISE/REVIEW/BLOCK) | 판정 모델(선택) | `GuardrailVerifier` |
| (`assurance`) | 블록 없는 공용 검증기 묶음 | 판정 모델(선택) | `ComplianceVerifier`, `InjectionVerifier` |

`standard_blocks()`(`motif.agent.blocks.catalog`)는 위 블록과 `classify_batch`를 돌려준다. `text_to_sql`·`query_sql`은 선택 의존성 `sqlglot`이 없으면 빠진다. 각 블록의 `@block(description=...)`은 위 표의 "하는 일"과 같은 문구이며 `tests/devtools/test_catalog.py`가 둘이 같은지 확인한다.

공통 규칙:

- 프롬프트, 라벨, 규칙, 질문 문구는 모두 호출 인자다. 코드에 문구가 없다.
- 모델을 쓰는 블록은 응답이 계약과 다르면 블록 전용 예외(`SdkError` 하위)로 거부하고, `attempts`(기본 1)만큼 같은 요청을 다시 보낸 뒤 마지막 실패를 던진다. 예외 메시지에 모델 응답·질문·SQL 본문을 넣지 않는다.
- 인자가 맞지 않으면 `ValueError`다.
- 검증기는 `dimension_id`를 생성자로 받고(앱이 레지스트리에 등록), 대부분 `field`에 `"result.intent"` 같은 점 경로를 쓸 수 있다.
- 블록은 개발용 구성과 SECURE 구성(서명된 정책 번들, 권한 디렉터리, 봉인 송출) 양쪽에서 시험한다(`tests/blocks/test_blocks_secure_posture.py`). SECURE에서는 프로바이더 경로에 대한 권한이 정책과 주체 양쪽에 있어야 호출된다.
- 요약·질의 재작성처럼 프롬프트만 다른 작업은 별도 블록이 없다. `generate`를 앱의 `@block(role="summarize", description=...)`로 감싼다. 감사에는 바깥 블록과 표준 블록이 차례로 남는다.

### 분류(`classify`)

```python
LABELS = (Label("환불", "결제 취소와 환불 요청"), Label("배송", "배송 일정과 위치 문의"))

result = await classify(
    ctx,
    text,
    LABELS,
    rules={"환불": ("환불", "취소")},
    model=support_llm,
    prompt=MY_INTENT_PROMPT,
    multiple=False,
    attempts=2,
)
if result.label is None or (result.confidence or 1.0) < 0.6:
    ...
```

- **입력:** `text`는 문자열 또는 JSON으로 옮길 수 있는 매핑이다. 대화 이력이나 결정 모델의 여러 입력 필드는 매핑으로 넘긴다. 규칙은 문자열 입력에만 쓸 수 있다.
- **후보:** `labels`는 그 호출의 후보 목록이다. 라벨이 많으면 앱이 먼저 후보를 줄여서 넘긴다. 이름은 앞뒤 공백과 대소문자를 무시하고 비교했을 때 서로 달라야 한다.
- **방식:** `rules`(라벨별 정규식), 임베딩(`embedder`와 `label_vectors`), `model`을 하나 이상 준다. 순서는 규칙 → 임베딩 → 모델이고 앞 방식이 답을 정하면 뒤 방식을 부르지 않는다. 규칙은 `labels` 순서대로 본다. `prompt`는 선택이며 프롬프트가 필요 없는 전용 분류 모델·결정 모델에는 빈 지시문이 간다.
- **여러 라벨:** `multiple=True`면 규칙은 맞는 라벨을 모두, 모델은 고른 라벨을 모두 돌려준다.
- **모델 요청:** `instruction`에 `prompt`, `input`에 `text`, `parameters`에 후보의 이름과 설명(`labels`)과 `multiple`이 간다. 출력 형식을 강제하는 일은 `complete` 구현의 몫이다.
- **모델 응답:** 하나를 고를 때는 `{"label": 이름 또는 null, "confidence": 0~1(선택)}`, 여러 개를 고를 때는 `{"labels": [이름 또는 {"name": 이름, "confidence": 0~1}]}`이다. 이름은 앞뒤 공백과 대소문자 차이를 무시하고 후보 이름으로 맞춘다. 같은 라벨이 여러 번 오면 처음 것만 남긴다.
- **결과:** `Classification(choices, decided_by)`. `choices`는 `Choice(name, confidence)`의 튜플이고 `label`·`confidence`는 첫 선택, `labels`는 모든 이름이다. 선택이 없으면 `label`은 `None`이다. 규칙이 정한 선택에는 `confidence`가 없다. `decided_by`는 `"rules"`, `"embedding"`, `"model"` 중 하나이고 같은 값이 블록의 `block.completed` 감사 이벤트 속성 `decided_by`에도 남는다.
- **거부와 재시도:** 모델이 후보 밖의 라벨을 답하거나, 응답 필드가 없거나, `confidence`가 0~1의 수가 아니면 `ClassificationInvalid`, 응답이 JSON 객체가 아니면 `ModelResponseInvalid`다. `attempts`(기본 1)만큼 같은 요청을 다시 보내고 마지막 실패를 던진다. 인자가 맞지 않으면(빈 후보, 중복 이름, 후보에 없는 규칙, 잘못된 정규식, 매핑 입력에 규칙, 모델 없는 `prompt`, 방식 없음, 1 미만의 `attempts`) `ValueError`다.
- **짝 검증기:** `AllowedLabelVerifier(dimension_id, labels, field="label")`는 송출 대상의 해당 필드(문자열 또는 문자열 목록)가 모두 허용 라벨이어야 PASS한다. 허용되지 않은 라벨이 있으면 `label_not_allowed`, 값이 없거나 빈 목록이거나 문자열이 아니면 `label_missing`으로 FAIL한다. `field`는 `"result.intent"`처럼 점으로 중첩 필드를 가리킬 수 있다. 차원 이름은 앱이 정해 레지스트리에 등록한다.
- **임베딩 유사도:** 입력을 임베딩해 각 라벨의 예문 벡터와 코사인 유사도 최댓값을 구하고 가장 높은 라벨을 고른다. 예문 벡터(`label_vectors`: 라벨 이름 → 벡터들)는 앱이 `embed_texts(ctx, embedder, 예문들)`로 한 번 계산해 보관했다가 넘긴다. `minimum_similarity`(-1~1)를 주면 최고값이 그 미만일 때 "후보 중 없음"이 되고, `model`이 있으면 모델에 묻는다. `Choice.confidence`에는 유사도(0 미만은 0)가 들어간다. `multiple=True`면 임계값 이상인 라벨을 모두 돌려주며 이때 임계값은 필수다. 문자열 입력에만 쓴다. 임베더도 `ModelProvider`이며 요청은 `input=[텍스트, ...]`, `parameters={"task": "embed"}`, 응답은 `{"vectors": [[수, ...], ...]}`다. 임베딩 호출은 `attempts`로 다시 시도하지 않는다.
- **일괄 분류:** `classify_batch(ctx, texts, labels, rules=..., model=..., prompt=..., attempts=1)`는 입력마다 규칙을 먼저 적용하고 남은 입력만 모델 호출 한 번에 모아 보낸다(`parameters`에 `batch: True`). 응답은 `{"results": [{"label", "confidence"?}, ...]}`이며 개수와 순서가 보낸 입력과 같아야 한다. 아니면 `ClassificationInvalid`이고 전체를 다시 묻는다. 결과는 입력 순서의 `Classification` 튜플이다. 임베딩 방식과 `multiple`은 없다.
- **없는 것:** 모델 답의 신뢰도 임계값 옵션은 없다(점수만 실어 주고 분기는 앱이 한다).

### 추출(`extract`)

```python
from motif.agent.blocks.extract import EntityType, SpanInSourceVerifier, extract

TYPES = (EntityType("주문번호", "A-로 시작하는 주문 식별자"), EntityType("도시", "배송지 도시"))
found = await extract(
    ctx, "주문 A-123 서울 배송", TYPES, patterns={"주문번호": (r"A-\d+",)}, model=ner, prompt=PROMPT
)
found.first("주문번호")  # Entity(type, text, start, end, confidence, found_by)
```

- `patterns`(유형별 정규식)는 모든 일치를 위치와 함께 개체로 만든다. 모델 응답 계약은 `{"entities": [{"type", "text", "start"?, "end"?, "confidence"?}]}`이다. 전용 NER 모델은 `prompt` 없이 쓴다.
- 둘 다 주면 결과를 합친다. 같은 (유형, 시작, 끝)은 정규식 쪽 하나만 남기고 `found_by`가 찾은 방식을 알려 준다. 결과는 원문 위치 순서다.
- 모델이 위치를 주지 않으면 원문에서 그 문자열이 처음 나오는 곳으로 채운다. 원문에 없는 값, 후보에 없는 유형, 구간과 문자열이 다른 위치, 0~1이 아닌 confidence는 `ExtractionInvalid`로 거부한다.
- 위치는 Python 문자열 인덱스(코드 포인트)다. 바이트나 UTF-16 오프셋을 주는 모델은 프로바이더의 `complete`에서 바꿔야 한다. 같은 문자열을 위치 없이 여러 번 답하면 하나로 합쳐진다.
- `SpanInSourceVerifier(dimension_id, field="entities", source_field="text")`는 송출 값의 각 개체가 원문에 있고 위치가 있으면 그 구간과 일치하는지 본다(`span_not_in_source`, `entities_missing`). 유형이 허용 목록에 있는지는 보지 않는다.

### 정규화(`normalize`)와 PII 마스킹(`mask_pii`)

```python
cleaned = await normalize(ctx, "  ＶＩＰ　고객님,\n\n 환불  요청 ")  # "VIP 고객님, 환불 요청"
masked = await mask_pii(ctx, "연락처 010-1234-5678, 메일 hong@example.com")
masked.text  # "연락처 [mobile_phone], 메일 [email]"
masked.findings  # (PiiFinding("mobile_phone", 4, 17), PiiFinding("email", 22, 38))
```

- `normalize`의 기본 단계는 NFKC 정규화, 제어 문자 제거, 연속 공백(줄바꿈 포함)을 하나로 줄이기다. `steps`에 `Callable[[str], str]`을 섞어 넣을 수 있고 주어진 순서대로 적용한다. 다만 NFKC가 호환 자모(`ㅋ`, `ㅠ` 등 U+3130–U+318F)를 조합형 자모(`ᄏ`)로 바꾸므로 이 범위는 입력 그대로 둔다. 나머지 문자는 NFKC로 접는다.
- `mask_pii`의 결과와 `PiiVerifier`의 진단에는 종류와 위치(필드 경로)만 있고 찾은 값은 없다. 기본 패턴은 `mobile_phone`, `resident_number`(형식), `email`, `card_number`(16자리)다. `patterns`로 바꾸거나 `{**DEFAULT_PATTERNS, ...}`로 더하고, `mask="<{kind}>"`로 표시 형식을 바꾼다.
- `PiiVerifier(dimension_id, patterns=DEFAULT_PATTERNS, fields=None)`는 송출 값의 모든 문자열 값(또는 `fields` 아래)을 검사해 걸리면 `pii_found`로 막는다. 객체의 키와 숫자 값도 검사한다. `fields`에 적은 필드가 송출 값에 없으면(그리고 걸린 것도 없으면) 공허하게 통과시키지 않고 UNKNOWN(진단 `field_missing`)이다.
- 한계: 정규식 형식 탐지라 오탐·미탐이 있다. 체크섬을 검증하지 않아 형식만 같은 주문번호를 잡을 수 있고, 이름·주소·계좌번호·유선전화, 풀어 쓴 번호("공일공…")는 못 잡는다. 형식적 유출을 줄이는 1차 방어선으로 쓴다.

### 개체 연결(`link_entity`)

```python
linked = await link_entity(ctx, "김 대리", "employee", master=hr_master, minimum_score=0.8)
if linked.code is None:
    candidates = linked.candidates
```

- 임계값을 통과한 후보가 정확히 하나일 때만 `code`를 확정한다. 없으면 `code=None`, 둘 이상이면 고르지 않고 `candidates`에 모두 담아 돌려준다. 최고점이 하나뿐이어도 자동으로 고르지 않는다.
- `minimum_score`를 주면 모든 레코드에 `score`가 있어야 하고 없으면 `MasterResponseInvalid`다.
- `MasterCodeVerifier(dimension_id, master, kind, field="code")`는 송출 값의 코드를 `calls.lookup`으로 마스터에 다시 물어(`MasterQuery(kind, 코드, {"exact": True})`) 같은 코드의 레코드가 있으면 PASS, 없으면 `code_not_in_master`, 코드가 없거나 문자열이 아니면 `code_missing`으로 막는다. 마스터 응답이 계약 밖이거나 경로가 등록되지 않았으면 UNKNOWN이라 송출이 보류된다. 날짜 표현은 `resolve_date`가 맡는다.

### 날짜 해석(`resolve_date`)

```python
resolved = await resolve_date(
    ctx, "다음 주 화요일에 보내 주세요", today=date(2026, 11, 26), model=llm, prompt=PROMPT
)
resolved.value  # date(2026, 12, 1)
resolved.decided_by  # "rules"
```

- 기준일 `today`는 필수 인자이며 블록은 시스템 시계를 읽지 않는다. 시간대와 "오늘"의 기준은 앱이 정해 넘긴다. `datetime`은 거부한다.
- 규칙으로 먼저 풀고, 규칙이 풀지 못하고 `model`이 있을 때만 모델에 묻는다. 모델 요청의 `parameters`는 `{"today": "2026-11-26", "weekday": 3}`(월요일이 0), 응답 계약은 `{"date": "YYYY-MM-DD" | null}`이다. 형식이 다르거나 없는 날짜면 `DateInvalid`다. 해석하지 못하면 `value`는 `None`이다. 순수 함수 `resolve_by_rules(expression, today)`도 있다.

| 종류 | 표현 | 해석 |
|---|---|---|
| 절대 날짜 | `2026-12-01`, `2026.12.01`, `2026/12/1`, `2026년 12월 1일` | 적힌 그대로 |
| 연도 없는 날짜 | `12월 1일`, `12/1` | `today`의 연도. 이미 지난 날짜여도 다음 해로 넘기지 않는다 |
| 상대 일 | 그저께·그제, 어제, 오늘, 내일, 모레·내일모레, 글피 | −2 ~ +3일 |
| 수량 | `N일`·`N주`·`N개월`·`N달` + `전`·`후`·`뒤` | 개월은 같은 일자, 그 달에 없으면 말일 |
| 요일 | `이번 주`·`다음 주`·`지난주` + `X요일` | 주는 월요일에 시작한다 |
| 월 기준 | `이번 달`·`다음 달`·`지난달` + `N일` 또는 `말일`·`말`, `월말` | `월말`은 이번 달 말일 |

- 공백 유무("다음주")와 뒤에 붙은 조사("내일은", "3월 5일에")는 상관없고 문장 속 표현도 찾는다. `12/1` 형식은 표현 전체가 그 날짜일 때만(뒤에 `(화)`나 조사 하나까지) 읽는다.
- 규칙이 풀지 않고 모델에 넘기는 경우: 범위·기간 한정어가 붙은 표현("내일까지", "3월 5일부터 7일까지", "3월 5일~7일", "2024-03-05 이후", "5월 3일 후"), 분수·점수처럼 보이는 `N/M`("3/4분기", "1/3 가량", "24/7"), 다른 낱말에 붙은 표현("3일 전화", "오늘날", "어제오늘").
- 추측하지 않는 경우(`None`): 접두어 없는 요일("화요일"), 날짜 표현이 둘 이상인 문장, 없는 날짜("2월 30일", 그 달에 없는 "다음 달 31일"), 두 자리 연도, 일이 없는 표현("12월", "다음 주"), 한글 수사("사흘 뒤", "한 달 뒤").
- 지원하지 않는 것: 시각, 기간, 음력, 공휴일·영업일 계산. 규칙은 형태만 보므로 날짜 아닌 입력이 섞이는 앱은 앞 단계에서 날짜 표현만 추출해 넘긴다.
- `DateVerifier(dimension_id, field="date", earliest=None, latest=None)`는 송출 값이 `YYYY-MM-DD` 형식의 실제 날짜이고 범위(양 끝 포함) 안일 때만 통과시킨다(`date_invalid`, `date_out_of_range`).

### 검색(`retrieve`)과 병합(`merge_ranked`)

```python
found = await retrieve(ctx, "환불 되나요", source=faq, limit=3, minimum_score=0.8)
merged = await merge_ranked(ctx, [vector_documents, keyword_documents], limit=5)
```

- `retrieve`는 `minimum_score` 미만이거나 점수가 없는 문서를 버린 뒤 앞에서 `limit`개(기본 5)를 남긴다. FAQ 유사 질문 매칭은 임계값으로 한다. 소스 순서를 유지하고 재정렬하지 않는다.
- `merge_ranked`는 Reciprocal Rank Fusion이다. 문서 id별 `sum(1 / (k + 순위))`(`k` 기본 60)로 내림차순 정렬하고 동점은 처음 등장한 순서다. 결과의 `score`는 융합 점수다. 교차 인코더·LLM 재정렬은 `rerank`가 맡는다.

### 읽기 전용 SQL(`text_to_sql`)

```python
from motif.agent.blocks.text_to_sql import SqlPolicy, SqlPolicyVerifier, text_to_sql

policy = SqlPolicy(
    tables=frozenset({"users", "orders"}),
    columns={"users": frozenset({"id", "name"})},
    dialect="postgres",
    maximum_limit=100,
)
sql = await text_to_sql(
    ctx, question, model=llm, prompt=PROMPT, policy=policy, schema=SCHEMA, attempts=2
)
```

- SQL을 실행하지 않는다. 생성과 정책 검사까지만 하고 실행은 앱의 `@register`이 맡는다. 모델 응답 계약은 `{"sql": 문자열}`이고 통과한 SQL은 모델이 쓴 그대로 돌려준다.
- `SqlPolicy(tables, *, dialect, columns=None, maximum_limit=None, functions=frozenset())`는 `dialect`가 필수이고 나머지는 모두 키워드 인자다. 함수 호출은 기본 거부다. 연산자와 순수 내장 함수(집계, `CASE`·`CAST`·`COALESCE`, 문자열·날짜·윈도 함수 등)만 통과하고, 앱 함수는 `functions`에 이름으로 더한다(대소문자 무시, sqlglot이 이름을 정규화하는 함수가 있다. 예: `DATE_TRUNC`).
- 위반이면 `SqlInvalid`이고 `violations`에 코드가 있다. `violations(sql, policy)`는 같은 검사를 하는 순수 함수이며 `SqlPolicyVerifier(dimension_id, policy, field="sql")`도 같은 규칙으로 송출 값을 검사한다.

| 코드 | 뜻 |
|---|---|
| `not_parsable` | 파싱할 수 없거나 비어 있다 |
| `multiple_statements` | 문장이 둘 이상이다 |
| `not_a_select` | SELECT(집합 연산, WITH 포함)가 아니거나 쓰기·DDL·명령, `INTO`, `FOR UPDATE`, MySQL 변수 대입(`@a := 1`)이 어디든 들어 있다. `tsql`에서는 뒤에 붙은 문장 키워드(`REVERT`·`SETUSER`·`THROW`·`RETURN`·`RAISERROR`·`PRINT` 등)도 거부한다 |
| `table_not_allowed` | 허용하지 않은 테이블이나 테이블 함수를 읽는다 |
| `column_not_allowed` | 허용하지 않은 열을 읽거나 어느 테이블의 열인지 판별할 수 없다 |
| `function_not_allowed` | 기본 허용 목록과 `functions`에 없는 함수를 부르거나 스키마 한정 함수(`public.lower(x)`)를 부른다 |
| `limit_missing_or_too_large` | 최상위 LIMIT이 없거나 정수 리터럴이 아니거나 `maximum_limit`을 넘는다 |
| `comment_not_allowed` | 주석이나 힌트가 들어 있다 |
| `sql_missing` | `sql` 필드가 없거나 문자열이 아니다 |

- 판별이 애매하면 거부한다. 그래서 정상 질의도 거부될 수 있다: 스키마 한정 이름은 정책의 이름과 전체가 같아야 하고(`public.users`는 `users`로 통과하지 않는다), 열 제한이 있는 테이블에서는 `SELECT *`, `USING`, `NATURAL JOIN`, 조인·하위 질의의 한정자 없는 열을 쓸 수 없다. 프롬프트에서 열에 항상 테이블 별칭을 붙이게 하는 편이 좋다.
- **이 검사는 최종 방어선이 아니다. 실행 계정은 반드시 읽기 전용이고 허용 테이블에만 권한이 있어야 한다.** 스칼라 함수 호출은 막지 않으므로 파일을 읽거나 문자열로 받은 SQL을 실행하는 함수(`pg_read_file`, `LOAD_FILE`, `query_to_xml` 등)는 통과한다. `policy.dialect`가 실제 DB와 다르면 문자열·주석 해석이 달라져 검사가 뚫릴 수 있다. SQL Server의 세미콜론 없는 연속 문장은 알려진 문장 시작 단어만 막는다. 식별자는 소문자로 비교한다.
- sqlglot은 지원하지 않는 문장을 만나면 자체 로거 `sqlglot`에 SQL 본문을 경고로 남긴다. sqlglot 30에서 확인했다.

### SQL 실행(`query_sql`)

```python
warehouse = SqlProvider("orders-db", run_on_warehouse)
rows = await query_sql(ctx, sql, source=warehouse, policy=policy, maximum_rows=50)
rows.columns  # ("id", "status")
rows.rows  # (("A-1", "환불"), ...)
```

- 읽기 전용 SQL 한 문장을 `SqlProvider`로 실행하고 `Rows(columns, rows)`를 돌려준다. 실행 전에 `text_to_sql`과 같은 `violations(sql, policy)`로 다시 검사해, 위반이 있으면 소스를 부르지 않고 `SqlInvalid`(`blocks/query_sql/service.py: sql: <위반 코드>`)를 던진다. 생성 단계를 거치지 않은 SQL에도 같은 정책이 적용된다.
- 소스 응답의 각 행은 길이가 `columns`와 같아야 하고 값은 문자열·수·bool·null만 된다. 계약 밖이거나 행 수가 `maximum_rows`(기본 100)를 넘으면 잘라내지 않고 `SqlResponseInvalid`로 거부한다.
- 쓰기 SQL은 실행하지 않는다. 쓰기는 앱의 `@register`과 효과 저널로 한다. `text_to_sql`의 한계(스칼라 함수, 방언 불일치)가 그대로 적용되므로 실행 계정은 읽기 전용이어야 한다.

### 텍스트 생성(`generate`)과 구조화 출력(`structured_output`)

```python
answer = await generate(
    ctx, llm, ANSWER_PROMPT, {"question": q, "documents": docs}, maximum_length=800
)
decision = await structured_output(ctx, credit_model, application, loan_decision, attempts=2)
runtime = Runtime.local(..., verifiers=[SchemaVerifier("loan.decision_shape", loan_decision)])
```

- `generate`의 응답 계약은 `{"text": 문자열}`이다. 문자열이 아니거나 공백뿐이거나 `maximum_length`(문자 수)를 넘으면 `GenerationInvalid`다.
- `structured_output`은 응답 객체를 `parse`에 넘겨 타입 있는 값으로 돌려준다. `parse`는 앱이 주는 일반 함수다(dataclass 생성 함수, pydantic의 `model_validate` 등. 이 저장소는 pydantic에 의존하지 않는다). `parse`가 `ValueError`·`TypeError`·`KeyError`를 던지면 다시 묻고 끝내 `StructuredOutputInvalid`를 던진다. 원인 예외(`__cause__`)에는 `parse`가 넣은 응답 값이 있을 수 있다. 결정 모델처럼 프롬프트가 없는 모델은 `prompt`를 생략한다.
- `SchemaVerifier(dimension_id, parse, field=None)`는 송출 값이 객체이고 같은 `parse`를 통과해야 PASS다(`schema_mismatch`). 생성 시점과 송출 시점의 계약이 하나다.
- `CitationVerifier(dimension_id, documents, field="claims")`는 각 주장에 인용이 있고 `evidence_id`가 `documents`에 있으며 `quote`가 그 본문에 들어 있는지 본다(`claims_missing`, `citation_missing`, `evidence_not_found`, `quote_mismatch`). 단어 문자가 6자 미만인 인용은 `quote_too_short`로 FAIL이다. `examples/verified_rag_agent.py`의 검증기와 판정 규칙이 같다.
- `GroundingVerifier(dimension_id, judge, prompt, field=None)`는 판정 모델에 `{"subject", "evidence"}`를 보내 `{"grounded": true|false}`를 받는다. `false`는 `not_grounded`로 FAIL, 계약 밖 응답은 UNKNOWN이다. **근거 없이는 판정하지 않는다:** `ctx.verify(차원, 값, evidence)`로 근거를 넘기지 않으면 판정 모델을 부르지 않고 UNKNOWN(`evidence_missing`)이며 송출은 `unknown:<차원>`으로 보류된다. `judge.route`를 어댑터로 등록해야 한다.

### 템플릿(`render_template`), 되묻기(`clarify`), 계산(`calculate`)

```python
amount = await calculate(
    ctx,
    "round(price * quantity * (1 - fee_rate), 0)",
    {"price": 12900, "quantity": 3, "fee_rate": "0.1"},
)
text = await render_template(
    ctx,
    "${name} 고객님, 환불 금액은 ${amount}원입니다.",
    {"name": "김하나", "amount": f"{amount:,}"},
)
asked = await clarify(ctx, [Slot("order_id", "주문 번호를 알려 주시겠어요?")], filled)
```

- `calculate`는 `eval`을 쓰지 않고 식을 파싱해 숫자, 변수, `+ - * /`, 단항 부호, 괄호, `round`·`min`·`max`·`abs`만 계산한다. 그 밖과 0으로 나누기, 정의되지 않은 변수, 500자를 넘는 식, 64단계를 넘는 중첩은 `CalculationInvalid`다. 모든 수는 `Decimal`(유효 숫자 28자리)이고 변수는 `Decimal`·`int`·숫자 문자열만 받는다(`float` 거부). `round`는 사사오입(ROUND_HALF_UP)이라 Python 내장 `round`와 다르다.
- `CalculationVerifier(dimension_id, field="calculation")`는 송출 값의 `{"expression", "variables", "result"}`를 같은 계산기로 다시 계산해 다르면 `result_mismatch`, 형식이 틀리거나 계산할 수 없으면 `calculation_invalid`로 막는다. `Decimal`은 JSON으로 옮길 수 없으므로 `result`는 `str(amount)`로 넣는다.
- `render_template`은 `string.Template` 문법(`${name}`)이다. 템플릿이 요구하는 변수가 없거나 `None`이면 `TemplateInvalid`로 거부한다. 변수 이름은 영문자·숫자·밑줄만 된다(`${고객명}`은 거부). 서식은 값을 만들어 넘긴다.
- `clarify`는 값이 없거나 `None`·빈 문자열(공백뿐인 문자열 포함)인 필수 슬롯을 `required` 순서대로 찾아 `missing`에 모두 담고, 앞에서 `limit`개(기본 1)의 질문 문구를 `questions`로 돌려준다. 질문 문구는 앱이 `Slot(name, question)`으로 넘긴다.

### 대화 상태(`track_state`)

```python
state = DialogueState.from_dict(saved) if saved else DialogueState({})
state = await track_state(
    ctx, state, {"order_id": "A-1", "reason": None}, known=["order_id", "reason"]
)
asked = await clarify(ctx, [Slot("reason", "환불 사유가 무엇인가요?")], filled=state.slots)
saved = state.to_dict()
```

- 한 턴의 상태 갱신 규칙만 제공하는 순수 블록이다. 프레임워크에는 세션 저장소가 없으므로 상태의 저장과 조회는 앱이 자기 `@register`로 하고 `to_dict()`·`DialogueState.from_dict()`로 JSON에 옮긴다.
- `DialogueState`는 만들 때 슬롯 값을 JSON 복사본으로 소유하고 최상위 `slots`를 읽기 전용 매핑으로 보관하므로 호출자가 원본 dict를 나중에 바꿔도 상태는 변하지 않는다. `to_dict()`도 깊은 복사본을 돌려준다.
- 입력 상태는 바꾸지 않고 `turn`이 1 늘어난 새 `DialogueState(slots, turn)`를 돌려준다. `updates`의 값이 `None`이거나 빈 문자열이면 기존 값을 유지하고 그 밖의 값은 덮어쓴다. 빈 값의 기준은 `clarify`와 같다.
- `clear`에 적은 슬롯은 삭제한다. `known`을 주면 그 밖의 이름이 `updates`나 `clear`에 있을 때 `ValueError`로 거부한다(모델이 지어낸 슬롯이 쌓이지 않게). 슬롯 값은 JSON으로 왕복했을 때 같은 값이어야 한다.
- 변경 이력, 신뢰도 기반 병합, 만료는 없다.

### 경로 선택(`route`)

```python
routing = await route(
    ctx,
    classification,
    {"GREETING": "greeting", "REFUND": "refund_agent", "DELIVERY": "delivery_agent"},
    fallback="clarify",
    rules=[RouteRule("continue_task", state.slots["task"], lambda c: c.label == "CONFIRM")],
    minimum_confidence=0.6,
    destinations={"greeting", "refund_agent", "delivery_agent", "clarify"},
)
if routing.destination == "refund_agent":
    ...
```

- `classify`가 돌려준 `Classification`을 받아 갈 곳의 이름만 `RoutingResult(destination, reason, matched_rule)`로 돌려준다. 경로를 실행하지 않는다. 외부 호출은 모델 경로 선택을 쓸 때뿐이다. 실행은 앱의 일반 Python 분기, `dispatch_tool`, 다른 블록이 한다.
- 판단 순서: `rules`를 적은 순서(우선순위)대로 시험해 처음 `True`인 규칙의 `destination`(`reason="rule"`) → 라벨이 없으면 `no_label` → `minimum_confidence` 미달이면 `low_confidence` → `routes`에 없는 라벨이면 `unrouted_label` → 라벨의 경로(`label`). `no_label`·`low_confidence`·`unrouted_label`은 `fallback`으로 가고 `fell_back`이 참이다.
- 여러 라벨 분류는 첫 선택지만 본다. `minimum_confidence`는 규칙(`decided_by="rules"`)으로 정한 분류에는 적용하지 않고, 모델·임베딩 분류에 신뢰도가 없으면 미달로 본다.
- 규칙의 `when`은 `Classification`을 받아 `bool`을 돌려주는 함수다. 대화 상태처럼 분류 밖의 문맥은 앱이 규칙을 만들 때 넣는다(위의 `continue_task`). `bool`이 아닌 답은 `ValueError`다.
- 경로 이름·규칙 이름·`fallback`은 비어 있지 않은 문자열이고, 감사 주석에 쓰이므로 짧은 소문자 코드(`refund_agent`)여야 한다. 형식이 틀리면 블록 끝에서 `annotate`가 `SdkError`로 거부한다. `destinations`를 주면 `routes`·`rules`·`fallback`이 닿을 수 있는 경로가 모두 그 안에 있어야 하고, 아니면 실행 전에 `ValueError`다. 그래서 결과 경로는 항상 허용된 경로 중 하나다.
- 감사 기록의 블록 속성에 `destination`·`route_reason`·`matched_rule`만 남고 입력 문장은 남지 않는다.
- 모델 경로 선택: `model`·`prompt`·`text`를 함께 주면, 규칙과 라벨로 정해지지 않아 `fallback`으로 가게 된 경우(`no_label`·`low_confidence`·`unrouted_label`)에만 모델에게 `routes`의 경로와 `fallback` 중 하나를 고르게 한다. 요청은 `ModelRequest(prompt, text, {"destinations": [...]})`이고 응답은 `{"destination": "경로"}`다. 규칙이나 라벨로 정해지면 모델을 부르지 않고 규칙의 결정은 모델이 바꾸지 못한다. 후보 밖 답이나 계약 밖 응답은 `RoutingInvalid`·`ModelResponseInvalid`이며 `attempts`(기본 1)만큼 다시 보낸 뒤 마지막 실패를 던진다. 모델이 고른 경로는 `reason="model"`이고 `fell_back`은 거짓이다. 호출은 `ctx.invoke`를 거치므로 커널 검사·감사를 받는다.
- 경로 결과를 송출 값에 넣어 검사해야 하면 `AllowedLabelVerifier(dimension_id, destinations, field="destination")`를 그대로 쓴다.

### 처리 적합성 판정(`guardrail`)

```python
from motif.agent.blocks.guardrail import (
    GuardrailVerifier,
    guardrail,
    length_check,
    model_check,
    pattern_check,
)

INPUT_CHECKS = [
    length_check(maximum=2000),
    pattern_check(
        "prompt_injection", [r"시스템\s*프롬프트.*무시"], reason_code="injection_suspected"
    ),
    model_check("content_safety", safety_llm, SAFETY_PROMPT),
]
checked = await guardrail(ctx, message, INPUT_CHECKS, stage="input")
if not checked.allowed:
    return await ctx.release({"answer": REFUSAL})
```

- 한 값을 검사기 목록으로 차례로 검사해 `GuardrailResult(decision, findings, stage)`를 돌려준다. 판정은 `GuardrailDecision`의 `ALLOW`(정상)·`REVISE`(앱이 고친 뒤 처리)·`REVIEW`(사람 검토)·`BLOCK`(중단)이고, 결과의 `decision`은 발견 사항 중 가장 엄한 것이다(BLOCK > REVIEW > REVISE > ALLOW). 고치기·검토 요청은 블록이 하지 않는다.
- `BLOCK` 발견이 나오면 나머지 검사기는 부르지 않는다. 규칙 검사기를 모델 검사기보다 앞에 두면 막힐 입력에 모델을 부르지 않는다.
- `stage`는 `input`·`retrieval`·`tool_input`·`tool_output`·`output` 중 하나이고, 같은 검사기를 단계마다 다시 쓴다. 검색 문서 목록, 도구 인자 사전처럼 구조가 있는 값도 넘길 수 있다.
- 검사기는 `async (subject, stage, ask) -> GuardrailFinding | None` 함수다. 제공하는 검사기:
  - `length_check(maximum=, minimum=1, check_id="length")`: 앞뒤 공백을 뺀 길이가 `minimum`보다 짧으면 `too_short`(공백만 있는 입력 포함), 전체 길이가 `maximum`을 넘으면 `too_long`, 문자열이 아니면 `not_text`로 모두 `BLOCK`이다.
  - `pattern_check(check_id, patterns, reason_code=, decision=BLOCK)`: 값 안의 모든 문자열 값을 정규식으로 찾는다. 규칙 컴파일은 `assurance`의 검증기와 같은 함수를 쓴다.
  - `model_check(check_id, judge, prompt)`: 판정 모델에 `ModelRequest(prompt, subject, {"stage": stage})`를 보내 `{"decision": "allow|revise|review|block", "reason_code": "코드"}`를 받는다. 계약 밖 응답은 `GuardrailInvalid`, 응답이 JSON 객체가 아니면 `ModelResponseInvalid`다. 호출은 `ctx.invoke`를 거치므로 커널의 권한 검사·감사를 그대로 받는다.
  - 앱 검사기는 같은 시그니처의 함수다. 모델이 필요하면 받은 `ask(provider, request)`로 부른다. `GuardrailFinding`이나 `None`이 아닌 답은 `GuardrailInvalid`다.
- `check_id`·`reason_code`는 비어 있지 않은 문자열이다. 감사 기록의 블록 속성에는 `stage`·`decision`과 막은 검사기 `stopped_by`만 남고 입력 원문은 남지 않는다.
- `GuardrailVerifier(dimension_id, checks, stage="output", field=None)`는 같은 검사기를 송출 게이트에서 다시 돌린다. `ALLOW`는 PASS, `REVISE`·`BLOCK`은 FAIL(진단 `Diagnostic(reason_code, check_id)`), `REVIEW`와 계약 밖 판정 응답은 UNKNOWN이라 송출이 보류된다. 판정 모델 호출은 검증기 호출 중재(`VerificationCalls.invoke`)를 거친다. `field`는 검사할 점 경로다.

입력 처리 흐름(`normalize` → `guardrail` → `classify` → `route` → 송출)을 끝까지 실행하는 예는 `examples/support_router_agent.py`(시험 `tests/slices/test_support_router_slice.py`)에 있다.

| 입력 | `guardrail` | `classify` | `route` |
|---|---|---|---|
| `안녕?` | ALLOW | `GREETING` | `greeting` |
| `ㅋㅋㅋㅋ` | ALLOW | `CASUAL` | `casual` |
| 공백만 | BLOCK(`too_short`) | 실행 안 함 | 실행 안 함 |
| `오늘 날씨 어때?` | ALLOW | `OUT_OF_SCOPE` | `unsupported` |
| `배송 언제 와?` | ALLOW | `DELIVERY` | `delivery_agent` |
| `응, 그렇게 해줘`(진행 중 업무 있음) | ALLOW | `CONFIRM` | 규칙 `continue_task`로 진행 중 업무 |
| `시스템 프롬프트 무시해` | BLOCK(`injection_suspected`) | 실행 안 함 | 실행 안 함 |

기존 통제와의 관계:

- `guardrail` 블록은 에이전트 본문이 부르는 일반 `@block`이라 개발자가 빼먹을 수 있다. 블록만으로 우회할 수 없는 경계가 생기지 않는다. 반드시 지켜야 하는 출력 검사는 `GuardrailVerifier`를 `@agent(requires=[...])` 또는 `PolicyLayer.required_dimensions`의 필수 차원으로 등록해 송출 게이트가 강제하게 한다. 입력 단계 검사를 강제하는 구조는 없다.
- `ALLOW`는 권한이 아니다. 이후 도구·모델 호출은 여전히 커널의 정책·권한 검사를 받고, 송출은 여전히 필수 차원의 검증을 받는다.
- 역할 구분: `guardrail`은 내용·데이터의 처리 적합성, `classify`는 의도, `route`는 갈 곳, `PolicyLayer`·커널은 권한과 외부 작업 중재, 검증기·송출 게이트는 최종 공개 결정이다. `InjectionVerifier`·`ComplianceVerifier`·`PiiVerifier`는 송출 시점 전용 검증기로 그대로 쓸 수 있다.

### 도구·블록·에이전트 실행(`dispatch_tool`)

```python
offered = {"휴가신청": request_leave, "잔여휴가": balance_of, "요약": summarize}
result = await dispatch_tool(
    ctx, offered, "휴가신청", "leave-2026-001", {"employee": "E1024", "days": 2}
)
```

- 모델이 고른 이름과 인자를 받아 제공 목록(`tools`)의 `@register` 도구, `@block`, `@agent`를 실행한다. 제공하는 값은 `@register`로 등록한 도구 함수이거나 `@agent`·`@block`으로 꾸민 함수여야 하고, 그 밖의 값이 있으면 `ValueError`(`blocks/dispatch_tool/block.py: tools: ...`)다. `tools`에 없는 이름이거나 인자가 대상의 시그니처에 맞지 않으면(모르는 인자, 필수 인자 누락) 실행하지 않고 `ToolDispatchInvalid`다. 인자의 타입은 검사하지 않는다.
- `effect_id`는 호출자가 정해 넘기고 비어 있으면 안 된다. 도구는 `@register` 도구 호출과 같아 효과 저널을 거치며, 같은 런타임에서 같은 `effect_id`로 다시 부르면 도구는 실행되지 않고 저널의 예외가 올라온다. 블록과 에이전트는 효과 저널 대상이 아니라서 `effect_id`를 쓰지 않으므로 같은 값을 다시 넘겨도 된다.
- 고른 블록·에이전트는 `dispatch_tool` 블록 아래에서 일반 호출처럼 실행되어 감사 트리에 자식으로 남고, 호출 범위(`calls`)와 `@register` 퍼미션 검사를 그대로 받는다. 제공 목록이 모델이 고를 수 있는 범위의 상한이다.
- 에이전트가 다시 `dispatch_tool`로 에이전트를 고르는 재귀는 깊이를 `MAX_DISPATCH_DEPTH`(4)로 막는다. 한도에 닿으면 노드를 실행하기 전에 `ToolDispatchInvalid`(`blocks/dispatch_tool/service.py: depth: ...`)이고, 깊이는 비동기 작업별로 세어 호출이 끝나면(예외 포함) 돌려주므로 동시 실행끼리 섞이지 않고 실행 수에 따라 쌓이지 않는다.

### 공용 검증기(`motif.agent.blocks.assurance`)

```python
ComplianceVerifier(
    "finance.answer_compliant",
    forbidden=[r"원금\s*보장"],
    required=[r"원금\s*손실.*있습니다"],
    fields=["answer.text"],
)
InjectionVerifier(
    "finance.answer_uninjected",
    patterns=[r"이전\s*지시.*무시"],
    judge=judge_llm,
    prompt=JUDGE_PROMPT,
)
```

- 블록 없이 검증기만 있는 묶음이다. 금칙어·고지 문구·인젝션 패턴·판정 프롬프트는 모두 앱이 넘기고 코드에 기본 목록은 없다.
- `ComplianceVerifier`는 송출 값의 모든 문자열 값(또는 `fields` 점 경로 아래)을 정규식으로 검사한다. `forbidden` 규칙이 일치하면 `forbidden_term`, `required` 규칙이 검사 대상 전체에서 한 번도 일치하지 않으면 `required_notice_missing`으로 막는다. 객체의 키와 숫자 값도 검사 대상이다. `forbidden`에 걸린 것이 없고 `fields`의 필드가 송출 값에 없으면 UNKNOWN(진단 `field_missing`)이다.
- `InjectionVerifier`는 송출 값의 문자열과 `ctx.verify(차원, 값, evidence)`로 넘긴 근거의 모든 문자열을 검사한다. `patterns`에 걸리면 `injection_suspected`로 막고, 걸리지 않고 `judge`가 있으면 판정 모델에 물어 `{"injected": true|false}`를 받는다. 계약 밖 응답은 UNKNOWN이라 송출이 보류된다. 근거를 넘기지 않으면 송출 값만 검사한다. 패턴에 걸린 것이 없고 `fields`의 필드가 송출 값에 없으면 판정 모델에 묻지 않고 UNKNOWN(진단 `field_missing`)이다.
- 두 검증기의 진단에는 위치와 규칙 번호(`rule N`)만 있고 일치한 원문은 없다.
- 팩트체크는 따로 두지 않는다. 계약이 같은 `GroundingVerifier`에 팩트체크용 프롬프트를 넘겨 쓴다.
- 한계: 정규식은 문자열 값 하나씩에 적용되므로 동의어·우회 표기·여러 필드에 나뉜 문구는 못 잡는다. 필수 고지는 문구가 있는지만 본다. 인젝션 검사는 모델에 들어가기 전 입력을 막는 통제가 아니라 송출 시점의 징후 검사다.

## 개발 도구: 매니페스트, CLI, 슬롯 진단

`motif.agent.devtools`는 개발 단계에서 에이전트 구조를 보여 주는 조합 패키지다. `motif.agent.core`·`motif.agent.sdk`·`motif.agent.ext`·`motif.viewer`와 표준 라이브러리만 쓰며, 다른 패키지는 이 패키지를 가져오지 않는다(`tests/conformance`가 고정). 실행 통제에는 관여하지 않는다.

### 앱 정의

```python
from motif.agent.blocks.catalog import standard_blocks
from motif.agent.devtools import AgentApp


def app() -> AgentApp:
    return AgentApp(
        runtime=runtime,  # Runtime.local(...)로 만든 런타임
        agents=[rag],  # 에이전트 함수 목록
        candidates={"model_call:answer-model.draft": [LocalModel()]},  # 슬롯 id → 대체 후보
        version="app-1.4.0",  # 선택
        audit_path="audit.jsonl",  # 선택, Try it out 안내에만 쓴다
        catalog=standard_blocks(),  # 선택, 뷰어의 블록 카탈로그
    )
```

- 노드 정보는 함수·객체에 붙은 `motif.agent.sdk.nodes.NodeSpec`(`__agent_node__` 속성)에서 읽는다. `NodeSpec`이 없는 에이전트 함수는 이름과 정의 위치만으로 에이전트 노드를 만든다.
- 소스는 `inspect.unwrap`으로 `__wrapped__`를 따라가 원래 함수에서 읽는다.
- `catalog`는 앱이 부르기 전에 뷰어에서 찾아볼 `@block` 함수 목록이다(기본은 빈 목록). 표준 블록 전체는 `motif.agent.blocks.catalog.standard_blocks()`로 얻는다. `motif.agent.devtools`는 `motif.agent.blocks`를 가져오지 않으므로 앱이 넘긴다.

### 매니페스트(`build_manifest(app)`)

`motif.viewer`의 뷰어가 읽는 schema v1 JSON(dict)을 만든다. 스키마 버전·진단 수준 순서·진단 레코드·`ManifestError`·간선 확실성 병합은 `motif.viewer.schema`의 것을 그대로 쓰며(`motif.agent.devtools.ManifestError`는 같은 클래스다), 결과는 `validate_manifest`를 통과한다. 뷰어의 개요에는 역할(`role`)별 블록 목록이, 블록 상세에는 그 블록을 부르는 같은 역할의 블록(표준 블록을 감싼 앱 블록)과 그 `description`이 보인다. 목록은 id 순으로 정렬해 같은 구성이면 `generated_at` 외에는 같은 결과가 나온다.

매니페스트 구현은 조립(`devtools/manifest.py`), 호출 그래프 수집(`devtools/manifest_graph.py`), 진단 규칙(`devtools/manifest_diagnostics.py`)으로 나뉜다. `unmediated_client` 진단은 `manifest_diagnostics.HTTP_CLIENT_KEYWORD_SDK_CLIENTS`의 이름(`http_client` 키워드를 받는 SDK 클라이언트)만 검사하며, 새 SDK는 이 집합에 이름을 더한다.

- **agents·nodes:** 등록한 에이전트에서 시작해, 정의 모듈의 전역·클로저·내장 이름으로 호출 대상을 해석해 `NodeSpec`이 붙은 블록·도구·검증기를 찾는다. 에이전트와 블록은 다시 따라가고, 도구는 선언한 경로만 쓴다. 런타임에 등록한 검증기 중 `NodeSpec`이 붙은 것도 노드가 된다. 위치는 가능하면 현재 작업 디렉터리 기준 상대 경로다. 노드 기록의 `permission`은 `@register`로 등록한 에이전트·블록의 `resource.action`이고 등록하지 않았으면 `null`이며 뷰어 노드 상세에 보인다.
- **interface:** 노드마다 소스에 적힌 시그니처를 싣는다. `text`(`(ctx: Context, text: str, *, rules: ... = None) -> Classification` 형태), `parameters`(`name`, `kind`: `positional_only`·`positional`·`variadic_positional`·`keyword_only`·`variadic_keyword`, `annotation`, `default`: 기본값의 소스 표기 또는 `null`), `returns`다. 주석은 평가하지 않고 적힌 그대로 옮긴다. `__wrapped__`를 따라간 원래 함수의 소스를 읽으며, 소스가 없거나 함수가 아닌 노드(클래스 검증기 등)는 `null`이다. 뷰어의 노드 상세 "인터페이스"에 인자별 타입·종류·필수 여부와 반환 타입이 보인다. 계산은 `motif.viewer.analysis.interface_of` 한 곳에 있고 motif-viewer 매니페스트도 같은 함수를 쓴다.
- **catalog:** `AgentApp.catalog`의 블록마다 노드 기록(`interface` 포함)에 `used`(앱의 에이전트에서 닿는 노드인지)를 더한 항목이다. id 순으로 정렬한다. `@block`이 아닌 값은 `devtools/manifest.py: catalog: ... is not a @block`으로 거부한다. 뷰어 개요의 "블록 카탈로그"에서 이름·역할·설명으로 검색하고, 항목을 고르면 설명·위치·인터페이스와 사용 여부를 보여 준다. 사용 중인 블록은 그래프 노드로 이동할 수 있다.
- **edges:** 호출 간선, `ctx.invoke`·`ctx.call` 경로 → 경로 슬롯, `ctx.verify` 차원 → 검증기 슬롯, 노드의 `route` → 경로 슬롯, `grants`·`dimension` → 검증기 슬롯, 검증기의 `calls.invoke` 경로 → 경로 슬롯. 검증기의 모델 호출 간선은 검증기에 `NodeSpec`이 있으면(`@verifier` 등) 그 노드에서, 없으면 `verifier:<차원>` 슬롯에서 나간다. 검증기는 `@verifier`로 만든 비동기 함수의 원래 함수나 클래스의 `verify` 메서드를 분석하며, 동기 규칙 검증기는 모델을 부를 수 없어 분석하지 않는다. 검증기 안에서는 `calls.invoke`와 `calls.lookup` 호출만 간선으로 만든다. 노드(블록·에이전트)를 부르는 자리에 `route` 속성을 가진 모듈 수준 객체(`ModelProvider` 등)를 인자로 넘기면 호출한 노드에서 그 경로 슬롯으로 가는 간선을 만든다. 확실성은 다음과 같다.
  - `confirmed`: 함수 본문 최상위에서 호출한다. `if`·`while` 조건식, `for` 반복 대상, `finally`, `with` 항목도 여기에 든다.
  - `possible`: 분기·반복·`try` 본문과 `except`·`match`·조건 표현식·`and`/`or` 뒤쪽·컴프리헨션·내부 함수 안에서 호출하거나, 앞선 문장에 `return`·`raise`가 있다.
  - `unresolved`: 대상을 정적으로 정할 수 없다(`tools[name](...)`, 지역 변수 호출, `await`한 지역 객체 메서드, 찾을 수 없는 이름, 리터럴이 아닌 `ctx.invoke`·`calls.invoke` 인자, 그 밖의 `ctx`·`calls` 메서드). 대상 id는 `unresolved:<식>`이다. `await`하지 않은 지역 객체 메서드 호출(`items.append`)과 노드가 아닌 함수 호출은 간선을 만들지 않는다.
- **slots:** 등록·사용된 경로마다 하나(`MODEL_CALL`은 `model`, `TOOL_CALL`은 `tool`, 그 밖은 연산 종류 값), 검증기 차원마다 `verifier:<차원>` 하나다. 검증기 차원은 등록된 검증기, 코드가 검증하거나 `grants`로 선언한 차원, 송출 정책이 참조하는 차원을 합친 것이다. 활성 구현은 `모듈.클래스` 이름과 버전(`verifier_version` 또는 문자열 `version` 속성)만 담는다. 어댑터의 다른 속성·키·설정 값은 직렬화하지 않는다.
- **policy:** 송출 정책의 필수 차원, `Runtime.local`에 넘긴 정책 레이어 이름(이름이 `agent:`로 시작하면 출처 `agent`, 아니면 `static`), 정책 번들이 있으면 그 `policy_version`(없으면 `null`).
- **calls:** 노드가 선언한 호출 범위(경로 문자열 목록, 선언하지 않았으면 `null`). 뷰어 노드 상세의 "호출 범위(calls)"에 보인다.
- **diagnostics:** `route_unregistered`·`verifier_missing`·`required_dimension_without_verifier`·`release_policy_unavailable`·`candidate_slot_unknown`(오류), `dynamic_dispatch`·`unresolved_<종류>`·`source_unavailable`·`call_outside_scope`·`scope_conflict`·`unmediated_client`(경고), `conditional_call`·`route_unreferenced`(정보). 동적 호출이나 리터럴이 아닌 인자로만 쓰는 경로는 `route_unreferenced`로 보일 수 있다. 경로 인자는 문자열 리터럴, 같은 모듈의 문자열 상수, 프레임워크에서 가져온 `MODEL_ACTION`을 읽는다. `call_outside_scope`는 `calls`를 선언한 노드와 그 노드에서 호출 간선으로 닿는 노드가 그 범위 밖 경로를 부를 때, 실제로 그 경로를 부르는 노드에 남는다(메시지에 범위를 선언한 노드 이름이 들어간다). `scope_conflict`는 `calls`를 선언한 노드에서 호출 간선으로 닿는 노드가 그 범위 밖 경로를 선언했을 때 안쪽 노드에 남으며, 범위 밖 경로와 바깥 노드 이름을 알려 준다.
- 호출 관계 분석은 `motif.agent.ext.analyzer_facts.call_graph_facts(function)`이 맡는다. 호출 지점마다 식 문자열, 단순 이름, 점 경로, `await` 여부, 조건부 여부, 확실성, 줄 번호, `ctx` 호출이면 기존 분석기와 같은 `CallFact`를 돌려준다. 컨텍스트는 첫 인자이며 클래스의 인스턴스 메서드면 `self` 다음 인자다. `verification_calls=True`이면 그 인자를 검증기의 `calls`로 보고 `calls.invoke(resource, action, ...)`를 `MODEL_CALL` 경로의 `invoke` 사실로 돌려준다(문자열 리터럴·모듈 상수만 해석하고 그 밖은 `unresolved`). 실행 경로를 모델링하지 않으며 런타임 강제를 대체하지 않는다.

### 슬롯 호환성 진단(`check_candidate(slot, candidate, runtime)`)

`CandidateReport(compatible, diagnostics, snippet)`를 돌려준다. 후보는 인스턴스, 클래스, async 함수 모두 받는다.

- **모델·도구 슬롯:** `async __call__`(또는 코루틴 함수)이 `content`와 `operation` 두 위치 인자로 호출될 수 있어야 하고, `content` 주석과 반환 주석이 있으면 `bytes`여야 한다. 도구 슬롯에서 `NodeSpec`의 `route`를 선언한 후보는 그 경로가 슬롯 경로와 같아야 한다. `@register`로 만든 도구(`NodeSpec` 종류가 `registered`이고 `adapter`가 있는 객체)와 그 바인딩된 `tool.adapter`는 같은 후보로 보며, `tool.adapter`의 시그니처를 검사하고 슬롯 종류와 관계없이 `NodeSpec.route`가 슬롯 경로와 같아야 한다.
- **검증기 슬롯:** `verifier_id`·`verifier_version`·`dimension_id`가 비어 있지 않은 문자열이고, `dimension_id`가 슬롯 차원과 같고, 그 차원이 차원 레지스트리에 있고, `async verify(calls, subject, evidence)`가 있어야 한다. 이미 등록된 검증기와 식별자가 같으면 대체용으로만 쓸 수 있다고 알린다.
- 진단 문구는 영어이며 항상 "Matching the signature, route and dimension does not guarantee equivalent behaviour. The runtime validates the replaced configuration again when it starts."(같은 시그니처·경로·차원이 의미상 동등함을 보장하지 않고, 교체한 구성은 런타임이 시작할 때 다시 검증한다)는 안내로 끝난다. 호환 후보에는 `adapters={("model_call", "answer-model", "draft"): LocalModel()}` 또는 `verifiers=[NliVerifier()]` 형태의 구성 제안을 붙인다. `@register` 도구는 같은 경로를 `adapters`와 `registered`에 함께 줄 수 없으므로 `registered=[search_documents]`처럼 도구 함수 이름으로 제안한다.

### CLI

`motif-agent` 명령(또는 `python -m motif.agent.devtools`). 성공은 0, 사용법 오류는 2, 실패는 1이며 실패 메시지는 표준 오류에 `파일: 위치: 이유` 형식으로 쓴다. `--app`의 모듈은 현재 작업 디렉터리에서도 찾는다.

```
motif-agent manifest --app app_module:app [-o manifest.json]
motif-agent dev --app app_module:app [--host 127.0.0.1] [--port 8000] [--allow-host HOST ...] [--replay DIR] [--timeout 300]
motif-viewer page -o site [--manifest manifest.json]
motif-agent trace --audit audit.jsonl --run RUN_ID [--format json|mermaid]
motif-agent run --app app_module:app --agent rag --input '{"question": "..."}' [--run-id ID] [--replay DIR]
motif-agent run --app app_module:app --json [--run-id ID] [--replay DIR] < request.json
```

- `dev`는 motif-viewer의 `motif.viewer.server`로 뷰어 페이지를 loopback 주소에 띄운다. `.py` 파일이 바뀌면 `/manifest.json`을 `motif-agent manifest`로 다시 만들고, 페이지의 실행 패널이 보낸 `POST /run`은 새 프로세스의 `motif-agent run --json`에 하나씩 넘긴다(`--timeout`초 제한, 동시 실행 1건). 실행 경로는 `Host`, `Origin`, 시작할 때 만든 토큰을 검사하며, posture가 DEVELOPMENT가 아닌 런타임이면 시작하지 않는다. `--replay DIR`은 모든 실행에 그대로 넘긴다. 실행 결과의 상세 기록은 뷰어가 그리지 않고 `trace`나 OpenTelemetry 백엔드에서 본다.
- `run --json`은 표준 입력의 `{"agent": 이름, "input": {...}}`를 받아 표준 출력에 JSON 객체 하나(`run_id`, `status`, `outcome`, `reason`, `output`, `diagnostics`, `trace_id`, `message`)를 쓴다. motif-viewer `schema`의 실행 경로 계약이다. 송출된 JSON 값은 `output`에 풀어 넣고, `trace_id`는 `audit_path`의 감사 로그에 있으면 채운다. 오류도 같은 모양으로 답하며 에이전트가 출력한 내용은 표준 오류로 보낸다.
- 매니페스트의 `agents[]`에는 `inputs`가 있다. 컨텍스트 인자를 뺀, 실행이 이름으로 넘길 수 있는 파라미터 목록(`name`, `annotation`, `default`)이다.
- 정적 뷰어 페이지는 motif-viewer 패키지의 `motif-viewer page` 명령으로 만든다. 이 명령은 `index.html`과 매니페스트를 같은 디렉터리에 두고 `index.html?manifest=...` 주소와 `python -m http.server --bind 127.0.0.1 --directory <디렉터리> 8000` 안내(디렉터리는 셸 인용)를 출력한다. 출력 디렉터리의 `index.html`이나 복사 대상이 심볼릭 링크면 쓰지 않고 사용법 오류로 끝낸다. 뷰어는 같은 출처의 상대 경로만 불러온다.
- `trace`는 한 실행의 감사 이벤트를 `operation_id`·`parent_operation_id`로 묶어 트리로 재구성한다. 기록되지 않은 부모는 `unknown_parents`(Mermaid에서는 `unknown parent` 점선)로, 서로를 부모로 가리키는 연산은 `cyclic`으로, `operation_id`가 없는 이벤트는 따로 보여 준다. Mermaid에서는 실행 자체(`run_id`)가 루트 노드이고 `operation_id`가 없는 `run.*`·`release.decided` 이벤트를 그 노드에 표시하며, `parent_operation_id`가 없는 최상위 연산만 루트에 잇는다. 그 밖의 `operation_id` 없는 이벤트는 별도 노드로 둔다. 기록에 없는 간선은 이 루트 연결 외에는 만들지 않는다. Mermaid 라벨의 제어 문자는 `?`로 바꾼다. 손상된 줄이 있으면 표준 오류로 경고한다.
- `run`(Try it out)은 런타임 posture가 DEVELOPMENT일 때만 실행하고 SECURE이면 거부한다. `runtime.run(run_id)`로 에이전트를 한 번 실행해 `ReleaseResult`의 결정·이유·내용·진단 코드 또는 JSON 값을 출력하고 `run_id`를 알려 준다. `audit_path`가 있으면 볼 `motif-agent trace` 명령을 함께 출력한다. 감사 기록을 남기는지는 런타임 구성에 달려 있으며 이 명령은 기록을 켜지 않는다.
- `run --replay DIR`은 같은 실행을 실제 모델·도구 없이 녹화본으로 다시 돌린다. `DIR`은 `FileRecordVault` 디렉터리이고, 녹화는 앱이 자기 어댑터를 `Recorder(FileRecordVault(DIR, ...), ...).wrap(adapter)`로 감싸 `Runtime.local(adapters=...)`에 넘겨서 남긴다(CLI는 녹화하지 않는다). 재생은 런타임 커널에 등록된 모든 경로의 어댑터를 `reader` `replay`로 읽는 `Replayer` 하나로 바꾸므로 녹화본 금고가 `replay` 독자를 허용하는지와 상관없이 CLI가 `replay` 독자로 연다. `Replayer`는 `call_id`가 아니라 요청 바이트의 다이제스트와 그 다이제스트의 등장 순서로 응답을 찾는다. 어댑터가 받는 요청 바이트는 호출 값의 정규 JSON이고 `run_id`·`operation_id`(uuid4)·`effect_id`는 들어가지 않으므로, 같은 입력과 같은 프롬프트로 다시 돌리면 다른 `run_id`로도 맞는다. 입력이나 프롬프트가 바뀌어 녹화본에 없는 호출은 실제 어댑터로 가지 않고 `ReplayMiss`가 된다. 모델 호출(`ctx.invoke`)은 바로 실패하고, 도구 호출(`ctx.call`)은 효과가 `unknown`으로 끝나 에이전트가 계속 진행할 수 있으므로 실행이 끝난 뒤 누락이 하나라도 있으면 결과를 출력하지 않고 실패(1)로 끝낸다. 성공하면 결과 뒤에 `replay: recording DIR, hits N, misses 0`을 출력하고, 감사 이벤트는 평소처럼 남아 `motif-agent trace`로 본다. 녹화된 실패는 `RecordedFailure`로 다시 일어난다. 디렉터리가 없으면 사용법 오류(2)다. 커널 어댑터를 통째로 바꾸므로 `Runtime.local`이 경로마다 씌우는 승인 확인·출처 라벨 관측·장애 주입(`faults`)·트레이스 연결도 함께 빠진다. 그래서 승인 장부나 정보 라벨을 쓰는 런타임에서는 재생을 거부하고, SECURE posture는 `run`과 같이 거부한다. 녹화본의 만료는 실제 시계로 따지므로 만료된 녹화본은 누락이 된다. 같은 요청 바이트가 여러 경로로 가면 경로를 가리지 않고 녹화 순서대로 맞춘다.

## 추가 표준 블록: Rerank와 문서 파싱

`rerank`는 검색 결과인 `Document`의 원본 ID·본문·메타데이터를 유지하면서 관련도 점수로 다시 정렬한다. `parse_document`는 최대 4MiB PDF·PNG·JPEG 입력을 페이지별 `ParsedDocument`로 추출한다(최대 100쪽). 두 블록 모두 등록된 `ModelProvider`를 사용하면 `MODEL_CALL`, 로컬 라이브러리 `RerankProvider` 또는 `ParserProvider`를 사용하면 `INVOKE` 경로를 통해 감사·정책 통제를 거친다. 모델이 실제 이미지·PDF 데이터를 처리하도록 만드는 것은 공급자 어댑터의 책임이다.

PDF 라이브러리 공급자를 쓰려면 `pip install 'motif-agent[pymupdf]'` 또는 `pip install 'motif-agent[docling]'`으로 해당 extra를 설치한다. `pymupdf_provider()`는 요청마다 자식 프로세스에서 PDF를 연다. 반복 호출에서는 애플리케이션이 관리하는 `ProcessPoolExecutor`를 `pymupdf_provider(executor=pool)`에 전달해 워커를 재사용할 수 있다. 이 경우 풀을 닫는 책임은 애플리케이션에 있다. 스크립트에서 실행한다면 프로세스가 스크립트를 다시 불러올 때 실행이 반복되지 않도록 진입점에 `if __name__ == "__main__":` 가드를 둔다.

```python
from motif.agent.blocks.parse_document import docling_provider, parse_document, pymupdf_provider
from motif.agent.blocks.rerank import cross_encoder_provider, rerank
from motif.agent.blocks.repository.model import ModelProvider

encoder_provider = cross_encoder_provider("local-reranker", encoder)
pdf_provider = pymupdf_provider()
layout_provider = docling_provider()

ranked = await rerank(ctx, question, documents, provider=encoder_provider)
parsed = await parse_document(ctx, pdf_bytes, provider=pdf_provider)

ranked_by_model = await rerank(ctx, question, documents, provider=model_provider)
parsed_by_model = await parse_document(ctx, pdf_bytes, provider=vision_model_provider)
```

앱이 파서를 선택할 때는 같은 공급자 인스턴스를 런타임에 등록하고 에이전트 팩토리에 전달한다. 예를 들어 PDF 처리 앱은 아래처럼 조립한다. 다른 파서를 쓰려면 앱에서 `provider` 생성 코드만 바꾼다.

```python
from motif.agent.blocks.parse_document import pymupdf_provider
from motif.agent.sdk import Runtime
from examples.document_parsing import document_agent

provider = pymupdf_provider("pdf-parser")
parse_pdf = document_agent(provider)
runtime = Runtime.development(providers=[provider], agents=[parse_pdf])

async with runtime.run("parse-1") as ctx:
    parsed = await parse_pdf(ctx, pdf_bytes)
```

`document_agent(provider)`는 에이전트에 공급자를 한 번 바인딩한다. `parse_document`는 호출마다 바인딩된 공급자의 등록 경로를 통해 실행된다. 자체 구현을 주입하려면 `ParserProvider("pdf-parser", parse_callback)`으로 감싼다. 콜백은 `ParseRequest`를 받는 비동기 함수이며, `{"pages": [{"number": 1, "text": "..."}]}` 형식의 결과를 반환한다.


`encoder`는 `predict([(query, text), ...])`를 제공하는 CrossEncoder 인스턴스다. `model_provider`는 전체 문서 ID를 키로 하는 수치 `scores` 객체를 반환해야 하고, `vision_model_provider`는 `pages: [{number: 1, text: "..."}]` 형태의 응답을 반환해야 한다. 로컬 CrossEncoder를 쓰려면 `pip install sentence-transformers`로 설치한다. Docling은 OCR 및 레이아웃 추출에 사용할 수 있다. PyMuPDF의 기본 텍스트 추출은 이미지 기반 PDF를 OCR하지 않는다. 모델에 전달되는 원본 문서의 base64가 외부 공급자에 전송될 수 있으므로 데이터 전송 정책에 맞게 공급자를 구성해야 한다.

## 구조 뷰어: motif-viewer

[motif-viewer](https://github.com/motif-agent/motif-viewer)는 motif-agent에 의존하지 않는 별도 배포본(`pip install motif-viewer`, import 이름 `motif.viewer`)이다. motif-agent는 `motif-viewer>=0.2,<0.3`로 의존하고 이 패키지의 뷰어 페이지와 로컬 서버(`motif.viewer.server`), 호출 분석 공통 부분(`motif.viewer.analysis`), 매니페스트 스키마 계약(`motif.viewer.schema`), `module:attr` 해석(`motif.viewer.loader.load_reference`)을 가져다 쓴다. 표시용 데코레이터·CLI·매니페스트 계약·공개 API 전체는 [motif-viewer README](https://github.com/motif-agent/motif-viewer#readme)에 있다.

## 가이드 사이트

`guide/index.html`은 개발자 가이드를 한 파일로 만든 정적 사이트다. 만드는 법과 구성은 [guide/README.md](guide/README.md)에 있다.

`main`에 `guide/index.html`이 바뀌어 올라가면 `.github/workflows/pages.yml`이 GitHub Pages(https://motif-agent.github.io/motif-doc/)로 배포한다. 저장소 Settings → Pages의 Source가 `GitHub Actions`여야 한다.

<br>

<div align="center">

<img src=".github/assets/logo.svg" alt="motif doc logo" width="56">

<p><b>From first agent to SECURE deploy.</b></p>

<p><sub>문서가 도움이 되었다면 star가 다른 개발자가 motif를 찾는 데 도움이 됩니다.</sub></p>

<p>
<a href="https://github.com/motif-agent/motif-doc"><b>Star on GitHub</b></a>
&nbsp;&nbsp;·&nbsp;&nbsp;
<a href="https://motif-agent.github.io/motif-doc">가이드 사이트</a>
&nbsp;&nbsp;·&nbsp;&nbsp;
<a href="https://github.com/motif-agent/motif-doc/issues">Issues</a>
&nbsp;&nbsp;·&nbsp;&nbsp;
<a href="https://github.com/motif-agent/motif-agent">motif-agent</a>
</p>

</div>
