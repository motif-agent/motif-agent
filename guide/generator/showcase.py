PROJECTS = [
    dict(kind="tutorial", tag=("검증 완료", "ok"), icon="flag", title="사내 HR 문의 API", path="튜토리얼 A0–A8",
         desc="FastAPI 엔드포인트 하나에 모델 호출, 개인정보 차단, 규정 검색 도구, 호출 범위, 입력 마스킹, 시험, 감사 트리를 차례로 붙입니다.",
         meta=[("스택", "FastAPI · uvicorn · TestClient"), ("확인", "curl 응답과 서버 로그")], link="a0", cta="튜토리얼 시작"),
    dict(kind="deploy", tag=("compose", "ok"), icon="cloud", title="docker compose 퀵스타트", path="examples/quickstart",
         desc="SECURE 에이전트, TLS 게이트웨이, PostgreSQL 감사 저장소, 평가기를 docker compose 하나로 함께 띄웁니다.",
         meta=[("시험", "tests/quickstart"), ("구성", "Caddy · PostgreSQL · Jaeger(선택)")], link="quickstart", cta="Q. 퀵스타트"),
    dict(kind="agent", tag=("슬라이스 시험", "info"), icon="spark", title="검증형 RAG", path="examples/verified_rag_agent.py",
         desc="검색 도구로 근거를 찾고 초안을 만든 뒤 인용 검증을 통과한 답만 내보냅니다. 실패하면 quote_mismatch 같은 진단을 돌려줍니다.",
         meta=[("시험", "test_verified_rag_slice.py"), ("패턴", "@block 초안 → 인용 검증")], link="https://github.com/motif-agent/examples/blob/main/examples/verified_rag_agent.py", cta="GitHub에서 보기"),
    dict(kind="agent", tag=("슬라이스 시험", "info"), icon="layers", title="부분 송출 RAG", path="examples/partial_rag_agent.py",
         desc="실패한 주장만 빼고 다시 검증해 내보내는 앱 전략입니다. 허용 여부는 PartialReleasePolicy가 정합니다.",
         meta=[("시험", "test_partial_release.py"), ("패턴", "REVISE 후 재송출")], link="https://github.com/motif-agent/examples/blob/main/examples/partial_rag_agent.py", cta="GitHub에서 보기"),
    dict(kind="agent", tag=("슬라이스 시험", "info"), icon="send", title="문의 라우터", path="examples/support_router_agent.py",
         desc="normalize → guardrail → classify → route 표준 블록 파이프라인입니다. 송출 단계에서 GuardrailVerifier가 개인정보 노출을 다시 막습니다.",
         meta=[("시험", "test_support_router_slice.py"), ("블록", "normalize · guardrail · classify · route")], link="blocks", cta="표준 블록"),
    dict(kind="agent", tag=("슬라이스 시험", "info"), icon="key", title="승인 기반 송금", path="examples/rate_agent.py",
         desc="데코레이터 없이 Context를 직접 씁니다. 승인 장부를 구성하면 송금 도구는 승인 1회를 소비한 뒤에만 실행됩니다.",
         meta=[("시험", "test_approval_slice.py"), ("통제", "승인 장부 · 효과 저널")], link="c3", cta="효과 저널"),
    dict(kind="agent", tag=("슬라이스 시험", "info"), icon="check", title="채팅 에이전트", path="examples/chat_agent.py",
         desc="모델 호출 후 정책에 따라 송출합니다. 연락처가 든 답은 규칙 검증기가 막습니다. 가장 작은 출발점입니다.",
         meta=[("시험", "test_chat_slice.py"), ("패턴", "@agent + @verifier")], link="a2", cta="A2와 비교"),
    dict(kind="connect", tag=("참고 코드", "warn"), icon="plug", title="모델 공급자 연결", path="examples/providers",
         desc="Anthropic, Gemini, Mistral, Cohere, Bedrock, Ollama의 completion 함수입니다. 앱이 복사해 고쳐 쓰는 것을 전제로 합니다.",
         meta=[("시험", "tests/providers"), ("유지보수", "프레임워크가 약속하지 않음")], link="https://github.com/motif-agent/examples/tree/main/examples/providers", cta="GitHub에서 보기"),
    dict(kind="connect", tag=("참고 코드", "warn"), icon="globe", title="SDK 이음새 검사기", path="examples/seams",
         desc="공급자 SDK를 원래 방식대로 쓰면서 HTTP 요청의 경로·쿼리·본문·서버 도구를 선언한 것만 통과시키는 요청 검사기입니다.",
         meta=[("시험", "tests/bridge"), ("대상", "Anthropic · OpenAI · Azure · vLLM · Gemini · Ollama · Bedrock")], link="https://github.com/motif-agent/examples/tree/main/examples/seams", cta="GitHub에서 보기"),
    dict(kind="connect", tag=("실행 확인", "ok"), icon="db", title="PostgreSQL 감사·질의", path="E2 예제",
         desc="query_sql 블록의 SQL 소스와 fail-closed 감사 저장소를 PostgreSQL 16에 붙입니다.",
         meta=[("확인", "로컬 PostgreSQL 16 · psycopg 3.3"), ("권한", "읽기 전용 역할 · 열 단위 권한")], link="e2", cta="E2 보기"),
    dict(kind="connect", tag=("실행 확인", "ok"), icon="pulse", title="OpenTelemetry 연동", path="E3 예제",
         desc="감사 이벤트를 span과 지표로 내보냅니다. Collector 0.104에 OTLP HTTP로 실제 전송해 확인했습니다.",
         meta=[("span", "agent.run · agent.block · agent.operation"), ("지표", "agent.events · agent.operation.duration")], link="e3", cta="E3 보기"),
]
KINDS = [("all", "전체"), ("tutorial", "튜토리얼"), ("deploy", "배포"), ("agent", "에이전트 예제"), ("connect", "연동")]

GITHUB = "https://github.com/motif-agent/motif-agent"
SHOW = ["사내 HR 문의 API", "docker compose 퀵스타트", "검증형 RAG", "문의 라우터", "승인 기반 송금", "SDK 이음새 검사기"]
POINTS = [
    ("spark", "모델 호출", "등록된 경로만 커널을 지나 실행됩니다. 이름 하나 틀려도 기본 거부입니다.", "c2"),
    ("list", "도구 호출", "실행 전에 효과 저널에 의도를 남기고, 결과가 불확실하면 다시 실행하지 않습니다.", "c3"),
    ("send", "답 내보내기", "정책이 요구한 검증의 서명된 Receipt가 있어야 사용자에게 나갑니다.", "c5"),
]


def project_card(p):
    external = p["link"].startswith("https://")
    href = p["link"] if external else f'#{p["link"]}'
    target = ' target="_blank" rel="noopener"' if external else ""
    return (f'<a class="pcard" href="{href}"{target}><header><span class="pc-ic"><svg class="ico" viewBox="0 0 24 24" data-ico="{p["icon"]}"></svg></span>'
            f'<div class="pc-tt"><h3>{p["title"]}</h3><code>{p["path"]}</code></div><span class="tag t-{p["tag"][1]}">{p["tag"][0]}</span></header>'
            f'<p>{p["desc"]}</p></a>')


def home_html():
    gh = '<svg class="ico" viewBox="0 0 24 24" data-ico="github"></svg>'
    cards = [p for name in SHOW for p in PROJECTS if p["title"] == name]
    return (
        '<div class="landing">'
        '<header class="lhead"><a class="brand" href="#home"><span><svg class="ico" viewBox="0 0 24 24" data-ico="spark"></svg></span>motif-agent</a>'
        f'<nav class="lnav" aria-label="메인"><a class="ibtn" href="#a0" aria-label="문서" title="문서"><svg class="ico" viewBox="0 0 24 24" data-ico="book"></svg></a><a class="ibtn" href="{GITHUB}" target="_blank" rel="noopener" aria-label="GitHub" title="GitHub">{gh}</a>'
        '<button class="ibtn themetoggle" type="button" aria-label="테마 전환" title="테마 전환"><svg class="ico" viewBox="0 0 24 24" data-ico="moon"></svg></button>'
        '<div class="langmenu notranslate"><button class="ibtn langbtn" type="button" aria-haspopup="menu" aria-expanded="false" aria-label="Language / 언어" title="Language / 언어"><svg class="ico" viewBox="0 0 24 24" data-ico="globe"></svg></button><div class="langpop" role="menu" hidden><button type="button" role="menuitemradio" data-lang="ko">한국어</button><button type="button" role="menuitemradio" data-lang="en">English</button></div></div></nav></header>'
        '<section class="lhero"><div><span class="badge b-readme">motif-agent 0.1.0</span>'
        '<h1>검증된 답만 내보내는<br>에이전트 런타임</h1>'
        '<p class="lead">에이전트는 평범한 Python 함수로 쓰고, 모델 호출·도구 호출·답 내보내기 세 지점에만 정책과 검증과 기록을 겁니다.</p>'
        f'<div class="actions"><a class="button primary" href="#a0">문서 보기</a><a class="ibtn bordered lg" href="{GITHUB}" target="_blank" rel="noopener" aria-label="GitHub 저장소" title="GitHub 저장소">{gh}</a></div></div>'
        '</section>'
        '<section class="lsec"><h2>세 지점만 런타임을 지납니다</h2><div class="points">'
        + "".join(f'<a class="point" href="#{l}"><span class="pc-ic"><svg class="ico" viewBox="0 0 24 24" data-ico="{i}"></svg></span><b>{t}</b><span>{d}</span></a>' for i, t, d, l in POINTS)
        + '</div></section>'
        '<section class="lsec"><div class="sec-h"><h2>무엇을 만들 수 있나</h2><a href="#a0">튜토리얼부터 시작 →</a></div>'
        '<div class="pgrid">' + "".join(project_card(p) for p in cards) + '</div></section>'
        f'<footer class="lfoot"><span>motif-agent 0.1.0</span><nav><a href="#a0">문서</a><a href="#play">플레이그라운드</a><a class="ibtn" href="{GITHUB}" target="_blank" rel="noopener" aria-label="GitHub" title="GitHub">{gh}</a></nav></footer>'
        '</div>'
    )


HOME = home_html()
