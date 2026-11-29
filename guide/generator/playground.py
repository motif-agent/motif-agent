PLAY_NODES = [
    dict(id="client", x=16, y=182, icon="globe", title="클라이언트", sub="POST /answer", layer="앱 밖",
         role="질문을 보내고 JSON 응답을 받습니다. 프레임워크는 인증·TLS를 제공하지 않으므로 앞단 게이트웨이가 맡습니다.",
         file="(앱 밖)", guard=["막힌 답도 HTTP 200과 decision으로 받습니다", "예외는 500과 예외 클래스 이름만 받습니다(튜토리얼 서버)"], link=("a1", "A1. 엔드포인트에 붙이기")),
    dict(id="app", x=196, y=182, icon="box", title="FastAPI 엔드포인트", sub="runtime.run(run_id)", layer="앱 코드",
         role="요청마다 새 실행 ID로 실행을 열고 에이전트를 부릅니다. 런타임은 앱에 하나, 실행은 요청마다 하나입니다.",
         file="examples/deploy/server.py · create_app", guard=["같은 실행 ID가 열려 있으면 run_id_active로 거부", "실행 블록을 나가면 run.completed 또는 run.failed가 남고 실행 상태가 사라집니다"], link=("a1", "A1. 엔드포인트에 붙이기")),
    dict(id="agent", x=376, y=182, icon="spark", title="에이전트 함수", sub="@agent · @block", layer="앱 코드",
         role="평범한 async 함수입니다. 바깥과 닿는 호출(모델·도구·송출)만 ctx를 지납니다.",
         file="앱의 support_agent.py · 데코레이터는 sdk/decorators.py", guard=["requires 차원은 정책 레이어가 되어 송출 시 검사됩니다", "calls 범위는 바깥 노드와 교집합으로만 좁아집니다"], link=("d1/decorators", "핵심 API: 데코레이터")),
    dict(id="ctx", x=556, y=182, icon="layers", title="Context", sub="invoke · call · verify · release", layer="motif.agent.sdk",
         role="에이전트가 받는 유일한 통로입니다. 노드 호출 범위를 확인하고 커널·저널·검증기·게이트로 일을 나눕니다.",
         file="src/motif/agent/sdk/runtime.py:828 · Context", guard=["실행 블록 밖에서 쓰면 RunNotActive", "calls 범위 밖 호출은 커널 전에 node_scope로 거부"], link=("d1/context", "핵심 API: Context")),
    dict(id="kernel", x=760, y=30, icon="key", title="중재 커널", sub="인가 → Permit → 실행", layer="motif.agent.core",
         role="등록된 경로만 허용하고, 규칙을 통과하면 일회용 Permit을 발급합니다. 실행 때 Permit을 소비하며 바이트·바인딩을 다시 확인합니다.",
         file="src/motif/agent/core/kernel.py:97 · Kernel", guard=["등록 안 된 경로는 unregistered_operation", "Permit은 한 번만, 30초 안에, 인가받은 바이트로만 실행"], link=("c2", "Permit과 중재 커널")),
    dict(id="journal", x=760, y=130, icon="list", title="효과 저널", sub="intent → dispatched → confirmed", layer="motif.agent.core",
         role="도구 호출을 실행 전에 기록하고 상태를 바꿀 때마다 남깁니다. 프로세스가 죽어도 무엇이 실행됐을 수 있는지 압니다.",
         file="src/motif/agent/core/effects.py:181 · ManagedEffect", guard=["같은 효과 ID는 한 번만 기록 시작", "결과가 불확실하면 unknown으로 두고 자동 재시도하지 않음"], link=("c3", "Effect Journal과 복구")),
    dict(id="verifier", x=760, y=238, icon="check", title="검증기", sub="판정 → 서명된 Receipt", layer="앱 코드 + motif.agent.sdk",
         role="내보내려는 값을 차원별로 판정합니다. 런타임이 판정마다 서명된 Receipt를 발급합니다.",
         file="sdk/authoring.py:52 · ReceiptIssuer", guard=["검증기 예외는 UNKNOWN으로 기록, 통과로 바꾸지 않음", "Receipt는 값의 digest와 정책 버전에 묶임"], link=("c4", "검증과 Receipt")),
    dict(id="gate", x=760, y=342, icon="send", title="송출 게이트", sub="Receipt 확인 → 결정", layer="motif.agent.core",
         role="정책이 요구한 차원마다 이 값에 대한 유효한 Receipt를 확인하고 가장 강한 보류 사유를 결과로 돌려줍니다.",
         file="src/motif/agent/core/release.py:136 · ReleaseGate", guard=["요구 차원의 유효한 PASS 없이 RELEASE가 나오지 않음", "BLOCK → HUMAN_REVIEW → REVISE → ABSTAIN 순으로 하나를 고름"], link=("c5", "Release Gate의 송출 판정")),
    dict(id="adapter", x=930, y=30, icon="plug", title="어댑터", sub="모델 · 검색 · 도구 구현", layer="앱 / motif.agent.ext",
         role="실제 바깥 세계와 통신하는 구현입니다. 커널이 Permit을 소비한 뒤에만 불립니다.",
         file="models={...}, registered=[...], adapters={경로: 어댑터}", guard=["커널을 거치지 않고는 불리지 않음(SDK 경로 기준)", "어댑터가 ctx 밖에서 직접 HTTP를 부르는 것은 막지 못함"], link=("e1", "확장 인터페이스")),
    dict(id="policy", x=930, y=130, icon="lock", title="정책", sub="레이어 · 서명된 번들", layer="motif.agent.core",
         role="허용 권한, 경로 위험 등급, 송출에 필요한 검증 차원을 담습니다. 운영에서는 발급자가 서명한 번들입니다.",
         file="src/motif/agent/core/bundle.py · PolicyHolder", guard=["변조된 번들은 forged로 거부", "정책이 바뀌면 그 전 Permit·Receipt는 쓸 수 없음"], link=("quickstart", "Docker Compose 퀵스타트")),
    dict(id="audit", x=930, y=342, icon="pulse", title="감사", sub="이벤트 · JSONL · OTel", layer="motif.agent.sdk + motif.agent.ext",
         role="모든 단계를 감사 이벤트로 남깁니다. 프롬프트·응답·도구 인자는 남기지 않고 무엇이 일어났는지만 남깁니다.",
         file="src/motif/agent/core/audit.py · AuditEvent / ext/audit_jsonl.py", guard=["SECURE에서 감사 기록이 실패하면 송출은 block audit_unavailable", "run_id로 한 요청의 트리를 다시 만들 수 있음(agent trace)"], link=("a8", "A8. 기록 확인")),
]

PLAY_EDGES = [
    ("client", "app"), ("app", "agent"), ("agent", "ctx"),
    ("ctx", "kernel"), ("ctx", "journal"), ("ctx", "verifier"), ("ctx", "gate"),
    ("journal", "kernel"), ("kernel", "adapter"), ("kernel", "policy"), ("gate", "policy"),
    ("verifier", "gate"), ("gate", "audit"),
]


def step(node, text, edges=(), event=None, status="ok", code=None):
    return dict(node=node, text=text, edges=[f"{a}-{b}" for a, b in edges], event=event, status=status, code=code)


OPEN = [
    step("client", "클라이언트가 질문을 보냅니다.", [("client", "app")], code='POST /answer {"question": "연차는 며칠인가요?"}'),
    step("app", "엔드포인트가 요청마다 새 실행을 엽니다.", event="run.started", code='async with runtime.run(f"req-{uuid4().hex}") as ctx:'),
]
RESPOND_OK = [
    step("app", "에이전트가 돌려준 ReleaseResult로 응답을 만듭니다. 실행 블록을 나가며 실행이 닫힙니다.", [("app", "agent")], event="run.completed:release"),
    step("client", "HTTP 200으로 결정과 답을 받습니다.", [("client", "app")], code='{"decision": "release", "reason": "ok", "answer": "..."}'),
]

PLAY_SCENARIOS = [
    dict(id="model", title="모델 호출", tone="ok", summary="ctx.invoke가 커널의 인가와 실행을 거쳐 어댑터에 닿는 경로", steps=OPEN + [
        step("agent", "에이전트가 모델을 부릅니다.", [("app", "agent"), ("agent", "ctx")], code='await ctx.invoke(OperationKind.MODEL_CALL, "support-model", "complete", {...})'),
        step("ctx", "Context가 현재 노드의 calls 범위 안인지 확인합니다.", [("agent", "ctx")]),
        step("kernel", "커널이 경로 등록과 규칙(정책·권한·테넌트)을 검사하고 일회용 Permit을 발급합니다.", [("ctx", "kernel"), ("kernel", "policy")]),
        step("adapter", "Permit을 소비하며 digest·바인딩을 다시 확인한 뒤 어댑터를 부릅니다.", [("kernel", "adapter")], event="operation.authorized"),
        step("ctx", "결과 JSON이 에이전트에 돌아옵니다.", [("ctx", "kernel"), ("agent", "ctx")], event="operation.completed"),
    ] + RESPOND_OK),
    dict(id="tool", title="도구 호출", tone="ok", summary="도구는 실행 전에 효과 저널에 의도를 기록하고 결과까지 상태를 남김", steps=OPEN + [
        step("agent", "에이전트가 실행 ID로 만든 효과 ID와 함께 도구를 부릅니다.", [("app", "agent"), ("agent", "ctx")], code='await search_handbook(ctx, f"{ctx.run_id}:search", "연차")'),
        step("journal", "효과 저널에 의도를 먼저 기록합니다.", [("ctx", "journal")], event="effect.transitioned:intent_recorded"),
        step("kernel", "커널이 인가하고 Permit을 발급합니다. 저널 상태가 authorized가 됩니다.", [("journal", "kernel"), ("kernel", "policy")], event="effect.transitioned:authorized"),
        step("journal", "어댑터를 부르기 직전에 dispatched를 기록합니다. 여기서 죽으면 재시작 후 unknown이 됩니다.", [("journal", "kernel")], event="effect.transitioned:dispatched"),
        step("adapter", "커널이 Permit을 소비하고 도구 구현을 부릅니다.", [("kernel", "adapter")], event="operation.authorized"),
        step("journal", "결과를 받으면 confirmed를 기록합니다. 예외면 failed나 unknown입니다.", [("kernel", "adapter"), ("journal", "kernel")], event="effect.transitioned:confirmed"),
    ] + RESPOND_OK),
    dict(id="release", title="송출 통과", tone="ok", summary="ctx.release가 Receipt를 받아 게이트에서 release로 판정되는 경로", steps=OPEN + [
        step("agent", "에이전트가 답을 내보내려 합니다.", [("app", "agent"), ("agent", "ctx")], code='return await ctx.release({"answer": draft})'),
        step("ctx", "정책이 요구하는 차원(support.no_pii) 중 이 값의 Receipt가 없는 검증기를 찾습니다.", [("ctx", "gate"), ("gate", "policy")]),
        step("verifier", "검증기가 PASS로 판정하고 런타임이 서명된 Receipt를 발급합니다.", [("ctx", "verifier")], event="verification.completed:pass"),
        step("gate", "Receipt 집합을 봉인하고 게이트가 정책과 비교합니다. 모든 요구가 충족되어 RELEASE입니다.", [("verifier", "gate"), ("gate", "policy")]),
        step("audit", "판정을 감사에 기록합니다. 기록이 실패하면 결과는 block audit_unavailable입니다.", [("gate", "audit")], event="release.decided:release"),
    ] + RESPOND_OK),
    dict(id="block", title="송출 차단", tone="bad", summary="개인정보가 든 답이 FAIL Receipt로 막혀 content 없이 돌아오는 경로", steps=OPEN + [
        step("agent", "모델이 이메일을 흘린 답을 내보내려 합니다.", [("app", "agent"), ("agent", "ctx")], code='await ctx.release({"answer": "담당자 메일은 hr@example.com 입니다."})'),
        step("verifier", "PiiVerifier가 이메일을 찾아 FAIL과 진단 pii_found를 돌려줍니다.", [("ctx", "verifier")], event="verification.completed:fail", status="bad"),
        step("gate", "유효한 FAIL Receipt가 있으므로 BLOCK입니다. content는 None입니다.", [("verifier", "gate"), ("gate", "policy")], status="bad"),
        step("audit", "막힌 판정도 감사에 남습니다.", [("gate", "audit")], event="release.decided:block", status="bad"),
        step("app", "엔드포인트는 막힌 답을 오류가 아닌 정상 결과로 다룹니다.", [("app", "agent")], event="run.completed:block"),
        step("client", "HTTP 200에 block과 진단 코드를 받습니다.", [("client", "app")], code='{"decision": "block", "reason": "failed:support.no_pii", "answer": null, "diagnostics": ["pii_found"]}', status="bad"),
    ]),
    dict(id="scope", title="범위 밖 호출", tone="bad", summary="블록이 calls에 선언하지 않은 도구를 부르면 커널에 닿기 전에 거부", steps=OPEN + [
        step("agent", "draft_answer 블록이 calls에 없는 검색 도구를 부릅니다.", [("app", "agent"), ("agent", "ctx")], code='@block(calls=[(MODEL_CALL, "support-model", "complete")])'),
        step("ctx", "Context가 노드 범위를 확인하고 MediationDenied(node_scope)를 던집니다. 커널·저널·어댑터는 불리지 않습니다.", [("agent", "ctx")], event="operation.denied:node_scope", status="bad"),
        step("app", "예외가 실행 블록을 빠져나가며 실행이 실패로 닫힙니다.", [("app", "agent")], event="run.failed:MediationDenied", status="bad"),
        step("client", "전역 예외 처리기가 500과 예외 클래스 이름만 돌려줍니다.", [("client", "app")], code='500 {"error": "MediationDenied"}', status="bad"),
    ]),
    dict(id="unregistered", title="등록 안 된 경로", tone="bad", summary="모델 이름 오타처럼 어댑터가 없는 경로는 커널이 기본 거부", steps=OPEN + [
        step("agent", "에이전트가 support-model을 부르지만 런타임에는 support-llm만 등록되어 있습니다.", [("app", "agent"), ("agent", "ctx")], code='models={"support-llm": support_model}'),
        step("kernel", "커널이 경로에 어댑터가 없음을 확인하고 거부합니다. Permit은 발급되지 않습니다.", [("ctx", "kernel")], event="operation.denied:unregistered_operation", status="bad"),
        step("app", "MediationDenied가 실행 밖으로 올라옵니다.", [("app", "agent"), ("agent", "ctx")], event="run.failed:MediationDenied", status="bad"),
        step("client", "500을 받습니다. 모델 함수는 한 번도 불리지 않았습니다.", [("client", "app")], code='500 {"error": "MediationDenied"}', status="bad"),
    ]),
    dict(id="dup", title="효과 ID 중복", tone="bad", summary="같은 실행 ID를 다시 쓰면 같은 효과 ID가 되어 저널이 두 번째 실행을 거부", steps=OPEN[:1] + [
        step("app", "실행 ID를 req-fixed로 고정해 두 번째 요청을 엽니다.", event="run.started", code='run_id = "req-fixed"'),
        step("agent", "도구를 같은 효과 ID req-fixed:search로 다시 부릅니다.", [("app", "agent"), ("agent", "ctx")]),
        step("journal", "저널에 이미 그 효과의 기록이 있어 IllegalTransition으로 거부합니다. 도구는 다시 실행되지 않습니다.", [("ctx", "journal")], status="bad"),
        step("client", "500을 받습니다. 요청마다 새 실행 ID를 써야 합니다(A4).", [("client", "app"), ("app", "agent")], code="IllegalTransition: 'req-fixed:search' already has a record", status="bad"),
    ]),
]

NODE_W, NODE_H, CANVAS_W, CANVAS_H = 152, 62, 1100, 420


def edge_path(a, b):
    na = next(n for n in PLAY_NODES if n["id"] == a)
    nb = next(n for n in PLAY_NODES if n["id"] == b)
    if na["x"] == nb["x"]:
        x = na["x"] + NODE_W / 2
        top, bottom = (na, nb) if na["y"] < nb["y"] else (nb, na)
        return f"M{x} {top['y'] + NODE_H} V{bottom['y']}"
    x1, y1 = na["x"] + NODE_W, na["y"] + NODE_H / 2
    x2, y2 = nb["x"], nb["y"] + NODE_H / 2
    if y1 == y2:
        return f"M{x1} {y1} H{x2}"
    mid = (x1 + x2) / 2
    return f"M{x1} {y1} C{mid} {y1} {mid} {y2} {x2} {y2}"


def playground_html():
    nodes = "".join(
        f'<button type="button" class="pg-node" data-node="{n["id"]}" style="left:{n["x"]}px;top:{n["y"]}px" aria-pressed="false">'
        f'<span class="pg-ic"><svg class="ico" viewBox="0 0 24 24" data-ico="{n["icon"]}"></svg></span>'
        f'<span class="pg-tx"><strong>{n["title"]}</strong><small>{n["sub"]}</small></span><i class="pg-st"></i></button>'
        for n in PLAY_NODES)
    edges = "".join(f'<path class="pg-edge{" dash" if b == "policy" else ""}" data-edge="{a}-{b}" d="{edge_path(a, b)}"/>' for a, b in PLAY_EDGES)
    groups = (
        f'<rect class="pg-zone z-app" x="6" y="150" width="536" height="128" rx="12"/><text class="pg-zl" x="18" y="168">요청 경계 · 앱 코드</text>'
        f'<rect class="pg-zone z-core" x="744" y="4" width="350" height="412" rx="12"/><text class="pg-zl" x="756" y="20">런타임 · motif.agent.core / motif.agent.sdk / motif.agent.ext</text>'
    )
    chips = "".join(f'<button type="button" class="chip{" bad" if s["tone"] == "bad" else ""}" data-scn="{s["id"]}">{s["title"]}</button>' for s in PLAY_SCENARIOS)
    data = json.dumps(dict(nodes=PLAY_NODES, scenarios=PLAY_SCENARIOS), ensure_ascii=False).replace("</", "<\\/")
    return (
        '<div class="doc wide"><div class="pagehead"><span class="badge b-con">런타임 · 인터랙티브</span><h1>중재 실행 살펴보기</h1>'
        '<p class="lead">시나리오를 고르고 다음을 눌러 요청 한 번이 지나가는 경로를 따라가세요. 구성요소를 누르면 책임과 코드 위치가 나옵니다.</p></div>'
        '<div class="pg-bar"><div class="chips" role="group" aria-label="시나리오">' + chips + '</div>'
        '<div class="pg-ctl"><button type="button" class="ibtn bordered" id="pg-reset" aria-label="처음으로" title="처음으로"><svg class="ico" viewBox="0 0 24 24" data-ico="restart"></svg></button><button type="button" class="ibtn bordered" id="pg-prev" aria-label="이전 단계" title="이전 단계"><svg class="ico" viewBox="0 0 24 24" data-ico="prev"></svg></button><button type="button" class="ibtn bordered" id="pg-play" aria-label="자동 재생" title="자동 재생"><svg class="ico" viewBox="0 0 24 24" data-ico="play"></svg></button><button type="button" class="ibtn bordered" id="pg-next" aria-label="다음 단계" title="다음 단계"><svg class="ico" viewBox="0 0 24 24" data-ico="next"></svg></button>'
        '</div></div>'
        '<p class="pg-sum" id="pg-sum"></p>'
        f'<div class="pg-canvas-wrap" tabindex="0" aria-label="구성요소 그래프. 좌우 화살표로 단계 이동"><div class="pg-canvas" style="width:{CANVAS_W}px;height:{CANVAS_H}px">'
        f'<svg class="pg-svg" viewBox="0 0 {CANVAS_W} {CANVAS_H}" width="{CANVAS_W}" height="{CANVAS_H}" aria-hidden="true">{groups}{edges}</svg>{nodes}</div></div>'
        '<p class="muted pg-foot"><span id="pg-count"></span> · 노드를 누르면 아래에 상세가 열립니다. 키보드 ← → 로 단계를 옮깁니다.</p>'
        '<div class="pg-grid"><section class="kpanel"><h3 class="kp-h">단계</h3><ol class="vsteps" id="pg-steps"></ol></section>'
        '<div class="pg-side"><section class="kpanel" id="pg-node"><h3 class="kp-h">선택한 구성요소</h3><div class="kp-b" id="pg-node-body"></div></section>'
        '<section class="kpanel"><h3 class="kp-h">이 시점까지의 감사 이벤트</h3><div class="kp-b"><table class="trace"><thead><tr><th>#</th><th>이벤트</th><th>상태</th></tr></thead><tbody id="pg-events"></tbody></table></div></section></div></div>'
        '<p class="muted pg-note">왼쪽 상자는 여러분이 쓰는 앱 코드, 오른쪽 상자는 런타임이 강제하는 부분입니다. 점선은 정책을 읽는 관계입니다. 정적인 그림은 <a href="#c1">런타임 작동 원리</a>에 있습니다.</p>'
        f'<script type="application/json" id="pg-data">{data}</script></div>'
    )


PLAY = playground_html()
