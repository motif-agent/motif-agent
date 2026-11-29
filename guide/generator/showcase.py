PROJECTS = [
    dict(kind="tutorial", tag=("검증 완료", "ok"), title="사내 HR 문의 API", path="튜토리얼 A0–A8",
         desc="FastAPI 엔드포인트 하나에 모델 호출, 개인정보 차단, 규정 검색 도구, 호출 범위, 입력 마스킹, 시험, 감사 트리를 차례로 붙입니다.",
         meta=[("스택", "FastAPI · uvicorn · TestClient"), ("확인", "curl 응답과 서버 로그")], link="a0"),
    dict(kind="deploy", tag=("compose", "ok"), title="docker compose 퀵스타트", path="examples/quickstart",
         desc="SECURE 에이전트, TLS 게이트웨이, PostgreSQL 감사 저장소, 평가기를 docker compose 하나로 함께 띄웁니다.",
         meta=[("시험", "tests/quickstart"), ("구성", "Caddy · PostgreSQL · Jaeger(선택)")], link="quickstart"),
    dict(kind="agent", tag=("슬라이스 시험", "info"), title="검증형 RAG", path="examples/verified_rag_agent.py",
         desc="검색 도구로 근거를 찾고 초안을 만든 뒤 인용 검증을 통과한 답만 내보냅니다. 실패하면 quote_mismatch 같은 진단을 돌려줍니다.",
         meta=[("시험", "test_verified_rag_slice.py"), ("패턴", "@block 초안 → 인용 검증")], link="https://github.com/motif-agent/examples/blob/main/examples/verified_rag_agent.py"),
    dict(kind="agent", tag=("슬라이스 시험", "info"), title="부분 송출 RAG", path="examples/partial_rag_agent.py",
         desc="실패한 주장만 빼고 다시 검증해 내보내는 앱 전략입니다. 허용 여부는 PartialReleasePolicy가 정합니다.",
         meta=[("시험", "test_partial_release.py"), ("패턴", "REVISE 후 재송출")], link="https://github.com/motif-agent/examples/blob/main/examples/partial_rag_agent.py"),
    dict(kind="agent", tag=("슬라이스 시험", "info"), title="문의 라우터", path="examples/support_router_agent.py",
         desc="normalize → guardrail → classify → route 표준 블록 파이프라인입니다. 송출 단계에서 GuardrailVerifier가 개인정보 노출을 다시 막습니다.",
         meta=[("시험", "test_support_router_slice.py"), ("블록", "normalize · guardrail · classify · route")], link="blocks"),
    dict(kind="agent", tag=("슬라이스 시험", "info"), title="승인 기반 송금", path="examples/rate_agent.py",
         desc="데코레이터 없이 Context를 직접 씁니다. 승인 장부를 구성하면 송금 도구는 승인 1회를 소비한 뒤에만 실행됩니다.",
         meta=[("시험", "test_approval_slice.py"), ("통제", "승인 장부 · 효과 저널")], link="c3"),
    dict(kind="agent", tag=("슬라이스 시험", "info"), title="채팅 에이전트", path="examples/chat_agent.py",
         desc="모델 호출 후 정책에 따라 송출합니다. 연락처가 든 답은 규칙 검증기가 막습니다. 가장 작은 출발점입니다.",
         meta=[("시험", "test_chat_slice.py"), ("패턴", "@agent + @verifier")], link="a2"),
    dict(kind="connect", tag=("참고 코드", "warn"), title="모델 공급자 연결", path="examples/providers",
         desc="Anthropic, Gemini, Mistral, Cohere, Bedrock, Ollama의 completion 함수입니다. 앱이 복사해 고쳐 쓰는 것을 전제로 합니다.",
         meta=[("시험", "tests/providers"), ("유지보수", "프레임워크가 약속하지 않음")], link="https://github.com/motif-agent/examples/tree/main/examples/providers"),
    dict(kind="connect", tag=("참고 코드", "warn"), title="SDK 이음새 검사기", path="examples/seams",
         desc="공급자 SDK를 원래 방식대로 쓰면서 HTTP 요청의 경로·쿼리·본문·서버 도구를 선언한 것만 통과시키는 요청 검사기입니다.",
         meta=[("시험", "tests/bridge"), ("대상", "Anthropic · OpenAI · Azure · vLLM · Gemini · Ollama · Bedrock")], link="https://github.com/motif-agent/examples/tree/main/examples/seams"),
    dict(kind="connect", tag=("실행 확인", "ok"), title="PostgreSQL 감사·질의", path="PostgreSQL 문서",
         desc="query_sql 블록의 SQL 소스와 fail-closed 감사 저장소를 PostgreSQL 16에 붙입니다.",
         meta=[("확인", "로컬 PostgreSQL 16 · psycopg 3.3"), ("권한", "읽기 전용 역할 · 열 단위 권한")], link="e2"),
    dict(kind="connect", tag=("실행 확인", "ok"), title="OpenTelemetry 연동", path="OpenTelemetry 문서",
         desc="감사 이벤트를 span과 지표로 내보냅니다. Collector 0.104에 OTLP HTTP로 실제 전송해 확인했습니다.",
         meta=[("span", "agent.run · agent.block · agent.operation"), ("지표", "agent.events · agent.operation.duration")], link="e3"),
]

EXAMPLE_GROUPS = [
    ("전체 프로젝트", ["사내 HR 문의 API", "docker compose 퀵스타트"]),
    ("에이전트", ["채팅 에이전트", "문의 라우터", "검증형 RAG", "부분 송출 RAG", "승인 기반 송금"]),
    ("연동", ["모델 공급자 연결", "SDK 이음새 검사기", "PostgreSQL 감사·질의", "OpenTelemetry 연동"]),
]


def example_row(p):
    meta = dict(p["meta"])
    check = meta.get("시험") or meta.get("확인")
    focus = " · ".join(v for k, v in p["meta"] if k not in ("시험", "확인"))
    external = p["link"].startswith("https://")
    href = p["link"] if external else f'#{p["link"]}'
    target = ' target="_blank" rel="noopener"' if external else ""
    status = p["tag"][0] + (f" · {check}" if check else "")
    return [f'<a href="{href}"{target}>{p["title"]}</a><br><code>{p["path"]}</code>', p["desc"], focus, status]


def example_table(titles):
    rows = [example_row(p) for name in titles for p in PROJECTS if p["title"] == name]
    return table(["예제", "보여 주는 것", "핵심 요소", "확인"], rows)


EXAMPLES = doc("tut", "배우기", "예제 모음", "튜토리얼이 첫 단계라면, 여기서는 목적에 맞는 실행 가능한 코드를 골라 출발점으로 씁니다. 에이전트 예제는 motif-agent 저장소가 아니라 examples 저장소에 있습니다.",
    "".join(f"<h2>{group}</h2>" + example_table(titles) for group, titles in EXAMPLE_GROUPS)
    + "<p class='muted'>확인 열은 그 예제를 어떻게 확인했는지를 뜻합니다. 참고 코드는 앱이 복사해 고쳐 쓰는 것을 전제로 하며 프레임워크가 유지보수를 약속하지 않습니다.</p>")
