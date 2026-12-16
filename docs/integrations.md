# Integrations

Each integration is optional: install its extra, and nothing else in Motif imports the framework. The version range is the extra's requirement in `pyproject.toml`; CI tests the newest version the lock file resolves inside it. Only the requests and tool calls that go through the listed entry point are mediated; anything your code sends past it is not.

| Framework | Extra (version range) | Entry point | Mediated | Not mediated |
|---|---|---|---|---|
| Plain Python | none | `App`, `Runtime`, `OutputGate` in `motif.agent.app` and `motif.agent.sdk` | model functions registered with `app.model`, tools with `@app.tool`, results passed to `ctx.release` or `OutputGate` | functions you call directly |
| OpenAI SDK | `openai` (`openai>=3.0`) | `openai_client` in `motif.agent.ext.integrations.providers.openai`, or `AsyncOpenAI(http_client=http.client(ctx, name))` | requests over the managed transport to the registered provider's origins | a client built without the managed `http_client` |
| OpenAI Agents SDK | `openai-agents` (`openai-agents>=0.26`) | `run_config`, `agents_model`, `function_tools` in `motif.agent.bridge.openai_agents` | every agent's model calls through the `openai` provider; tools from `function_tools` run through `ctx.call`; the SDK's own tracing is turned off | tools you add to the agent directly |
| Anthropic SDK | `anthropic` (`anthropic>=1.0`) | `anthropic_client(ctx)` in `motif.agent.bridge.anthropic` | requests from that `AsyncAnthropic` client | a client created outside the run |
| Claude Agent SDK | `claude-agent-sdk` (`claude-agent-sdk>=0.2.189`) | `tool_gate`, `claude_tools` in `motif.agent.bridge.claude_agent` | tool use the gate approves or refuses | the SDK's own model connection |
| Pydantic AI | `pydantic-ai` (`pydantic-ai-slim[openai]>=2.80`) | `openai_provider`, `pydantic_tools` in `motif.agent.bridge.pydantic_ai` | model requests through the provider; registered tools through `ctx.call` | other providers unless given `http_client=http.client(ctx, name)` |
| Gemini, Mistral, Cohere, Ollama | `gemini`, `mistral`, `cohere`, `ollama` | `gemini_client`, `mistral_client`, `cohere_client`, `ollama_client` in `motif.agent.bridge.*` | requests from those clients; Mistral's synchronous methods are refused | clients built outside the run |
| Amazon Bedrock | `bedrock` (`boto3>=1.35`) | `MediatedBoto` in `motif.agent.bridge.bedrock_boto` | `bedrock-runtime` requests to the allowed origins | other AWS services |
| LangChain | `langchain` (`langchain-core>=1.0`) | `MediatedChatModel`, `chat_model_adapter`, `mediated_tool` in `motif.agent.ext.integrations.langchain` | `ainvoke` on the mediated chat model; tools wrapped with `mediated_tool` | chat models and tools used unwrapped |
| LangGraph | `langchain` | the LangChain entry points inside graph nodes | the same as LangChain | graph state and routing; there is no dedicated LangGraph adapter or example yet |
| MCP | `mcp` (`mcp>=2.3,<3`) | `McpToolset`, `McpConnection` in `motif.agent.ext.integrations.mcp` | each MCP tool registered as a managed route with a recovery mode | servers called outside the toolset |
| FastAPI | `fastapi` (`fastapi>=0.110`) | `install`, `motif_context`, `release_response` in `motif.agent.ext.integrations.fastapi` | one run per request; the response is built from the release decision | routes that do not use `motif_context` |
| OpenTelemetry | `otel`, `otel-file` (`opentelemetry-api>=1.27`) | `motif.agent.ext.integrations.otel` | exports spans for runs, operations and releases; argument and body capture is off by default | nothing is mediated: this is observation only |

Mediated calls are asynchronous. `App.run` and `OutputGate.check` are the synchronous entry points, for code with no running event loop. The [developer guide](https://motif-agent.github.io/motif-doc/#integration) shows each integration in use.

## Not supported yet

LiteLLM, CrewAI and Temporal have no integration. A LiteLLM proxy can be reached as an HTTP provider (`app.provider` with its origin and `http.client`), which mediates the requests but knows nothing of LiteLLM's routing.
