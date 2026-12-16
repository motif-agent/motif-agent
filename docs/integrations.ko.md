# 연동

연동은 모두 선택입니다. 그 extra를 설치해야 하고, Motif의 다른 부분은 그 프레임워크를 import하지 않습니다. 버전 범위는 `pyproject.toml`에 적은 extra의 요구 사항이고, CI는 잠금 파일이 그 범위 안에서 고른 최신 버전으로 테스트합니다. 표의 진입점을 거친 요청과 도구 호출만 중재하고, 코드가 그 밖으로 보내는 것은 중재하지 않습니다.

| 프레임워크 | Extra (버전 범위) | 진입점 | 중재하는 것 | 중재하지 않는 것 |
|---|---|---|---|---|
| 일반 Python | 없음 | `motif.agent.app`·`motif.agent.sdk`의 `App`, `Runtime`, `OutputGate` | `app.model`로 등록한 모델 함수, `@app.tool` 도구, `ctx.release`나 `OutputGate`에 넘긴 결과 | 코드가 직접 부르는 함수 |
| OpenAI SDK | `openai` (`openai>=3.0`) | `motif.agent.ext.integrations.providers.openai`의 `openai_client`, 또는 `AsyncOpenAI(http_client=http.client(ctx, name))` | 관리 transport로 등록된 provider의 출처에 보내는 요청 | 관리 `http_client` 없이 만든 클라이언트 |
| OpenAI Agents SDK | `openai-agents` (`openai-agents>=0.26`) | `motif.agent.bridge.openai_agents`의 `run_config`, `agents_model`, `function_tools` | 모든 에이전트의 모델 호출(`openai` provider 경유), `function_tools`의 도구는 `ctx.call`로 실행, SDK 자체 추적은 끔 | 에이전트에 직접 붙인 도구 |
| Anthropic SDK | `anthropic` (`anthropic>=1.0`) | `motif.agent.bridge.anthropic`의 `anthropic_client(ctx)` | 그 `AsyncAnthropic` 클라이언트의 요청 | 실행 밖에서 만든 클라이언트 |
| Claude Agent SDK | `claude-agent-sdk` (`claude-agent-sdk>=0.2.189`) | `motif.agent.bridge.claude_agent`의 `tool_gate`, `claude_tools` | 게이트가 허용하거나 거부하는 도구 사용 | SDK 자체의 모델 연결 |
| Pydantic AI | `pydantic-ai` (`pydantic-ai-slim[openai]>=2.80`) | `motif.agent.bridge.pydantic_ai`의 `openai_provider`, `pydantic_tools` | provider를 거친 모델 요청, 등록한 도구는 `ctx.call`로 | `http_client=http.client(ctx, name)`를 주지 않은 다른 provider |
| Gemini, Mistral, Cohere, Ollama | `gemini`, `mistral`, `cohere`, `ollama` | `motif.agent.bridge.*`의 `gemini_client`, `mistral_client`, `cohere_client`, `ollama_client` | 그 클라이언트의 요청. Mistral의 동기 메서드는 거부 | 실행 밖에서 만든 클라이언트 |
| Amazon Bedrock | `bedrock` (`boto3>=1.35`) | `motif.agent.bridge.bedrock_boto`의 `MediatedBoto` | 허용한 출처로 가는 `bedrock-runtime` 요청 | 다른 AWS 서비스 |
| LangChain | `langchain` (`langchain-core>=1.0`) | `motif.agent.ext.integrations.langchain`의 `MediatedChatModel`, `chat_model_adapter`, `mediated_tool` | 중재 채팅 모델의 `ainvoke`, `mediated_tool`로 감싼 도구 | 감싸지 않은 채팅 모델과 도구 |
| LangGraph | `langchain` | 그래프 노드 안에서 쓰는 LangChain 진입점 | LangChain과 같음 | 그래프 상태와 라우팅. 전용 LangGraph 어댑터와 예제는 아직 없음 |
| MCP | `mcp` (`mcp>=2.3,<3`) | `motif.agent.ext.integrations.mcp`의 `McpToolset`, `McpConnection` | 관리 경로로 등록하고 복구 방식을 정한 각 MCP 도구 | 툴셋 밖에서 부르는 서버 |
| FastAPI | `fastapi` (`fastapi>=0.110`) | `motif.agent.ext.integrations.fastapi`의 `install`, `motif_context`, `release_response` | 요청마다 실행 하나, 응답은 공개 판단으로 만듦 | `motif_context`를 쓰지 않는 라우트 |
| OpenTelemetry | `otel`, `otel-file` (`opentelemetry-api>=1.27`) | `motif.agent.ext.integrations.otel` | 실행, 연산, 공개 판단의 span을 내보냄. 인자와 본문 수집은 기본으로 꺼짐 | 관측만 하고 중재하지 않음 |

중재되는 호출은 비동기입니다. 실행 중인 이벤트 루프가 없는 코드를 위한 동기 진입점은 `App.run`과 `OutputGate.check`입니다. 각 연동의 사용 예는 [개발자 가이드](https://motif-agent.github.io/motif-doc/#integration)에 있습니다.

## 아직 지원하지 않는 것

LiteLLM, CrewAI, Temporal 연동은 없습니다. LiteLLM 프록시는 HTTP provider(`app.provider`에 그 출처를 주고 `http.client` 사용)로 부를 수 있고, 이 경우 요청은 중재하지만 LiteLLM의 라우팅은 알지 못합니다.
