# motif-agent

일반 Python으로 작성한 에이전트의 모델·도구 호출을 중재하고, 정책이 요구하는 검증을 통과한 결과만 내보내는 계약 기반 실행 런타임이다. import 이름은 `motif.agent`, 명령은 `motif-agent`다. Python 3.12 이상이 필요하며 Linux·macOS에서 쓴다(`motif.agent.ext.fileio`가 POSIX 전용 모듈을 쓴다).

필수 의존성은 구조 뷰어 [motif-viewer](https://github.com/motif-agent/motif-viewer)(`motif.viewer`) 하나다. 의존 방향은 `motif.agent → motif.viewer` 한쪽뿐이다. `motif`는 두 배포본이 함께 쓰는 네임스페이스 패키지(PEP 420)이므로 이 배포본은 `motif/agent`만 담고 `motif/__init__.py`를 두지 않는다.

## 설치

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
| `openai` | `openai` | OpenAI 호환 모델 공급자 `motif.agent.ext.providers.openai` |
| `openai-agents` | `openai-agents` | SDK 이음새로 OpenAI Agents SDK 사용 |
| `claude-agent-sdk` | `claude-agent-sdk` | SDK 이음새로 Claude Agent SDK 사용 |
| `anthropic`, `gemini`, `mistral`, `cohere`, `bedrock`, `ollama` | 각 공급자 SDK | 공급자별 연결(Ollama 다리는 `httpx`, Bedrock 훅은 `botocore` 포함) |
| `pymupdf`, `docling` | `pymupdf`, `docling` | 문서 파싱 블록 `parse_document` |

설치를 확인한다.

```bash
python -c "import motif.agent.sdk, motif.viewer; print('ok')"
```

```bash
motif-agent --help
```

## 퀵스타트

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

## 개발 환경

[uv](https://docs.astral.sh/uv/)를 쓴다. motif-viewer가 PyPI에 올라가기 전에는 `[tool.uv.sources]`가 motif-viewer 저장소의 `main` 브랜치를 가리킨다. 이 설정은 개발 환경에만 쓰이고 빌드한 패키지의 의존성 메타데이터(`motif-viewer>=0.1,<0.2`)에는 들어가지 않는다.

```bash
uv sync --frozen
```

```bash
make quality
```

`make quality`는 `ruff`(린트와 형식), `mypy --strict`, `pytest`를 차례로 실행한다. `tests/`는 README 퀵스타트 실행과 패키지 구성(`py.typed`, 네임스페이스, 배포 이름·명령)을 확인한다.

## 패키지 빌드

```bash
make build
```

`uv build`가 `dist/`에 wheel(`motif_agent-<버전>-py3-none-any.whl`)과 sdist(`motif_agent-<버전>.tar.gz`)를 만든다. wheel에는 `motif/agent/` 전체와 `py.typed`가 들어가고 `motif/__init__.py`는 들어가지 않는다. sdist에는 `src/motif`, `tests`, `README.md`, `LICENSE`, `pyproject.toml`이 들어간다.

빌드한 wheel을 새 가상환경에 설치해 확인한다. motif-viewer가 PyPI에 없으면 저장소에서 함께 설치한다.

```bash
uv venv /tmp/motif-check && uv pip install --python /tmp/motif-check dist/motif_agent-*.whl "motif-viewer @ git+https://github.com/motif-agent/motif-viewer"
```

```bash
/tmp/motif-check/bin/python -c "import motif.agent.sdk, motif.viewer; print('ok')"
```

## PyPI 배포

`.github/workflows/publish.yml`이 `v*` 태그 푸시에서 `make quality` → `uv build` → TestPyPI → PyPI 순서로 올린다. 업로드는 API 토큰 없이 Trusted Publishing(OIDC)을 쓴다.

1. PyPI와 TestPyPI에서 `motif-agent` 프로젝트의 Trusted Publisher로 저장소 `motif-agent/motif-agent`, 워크플로 `publish.yml`, 환경 `pypi`·`testpypi`를 등록한다.
2. GitHub 저장소 설정에 환경 `pypi`·`testpypi`를 만든다.
3. motif-viewer를 먼저 배포한다. `motif-agent`의 필수 의존성이므로 PyPI에 없으면 `pip install motif-agent`가 실패한다.
4. `pyproject.toml`의 `version`을 올리고 같은 버전의 태그를 푸시한다.

```bash
git tag v0.1.0 && git push origin v0.1.0
```

## 라이선스

Apache-2.0
