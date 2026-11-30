SVC = os.path.join(S, "svc")
APP = os.path.join(SVC, "app")
PG = os.path.join(S, "pg")
OT = os.path.join(S, "otel")
BLOCKS = json.load(open(os.path.join(S, "blocks", "blocks.json"), encoding="utf-8"))


def file_text(path):
    return open(path, encoding="utf-8").read().rstrip("\n")


ARCH_SVG = """
<figure class="diagram"><svg viewBox="0 0 960 600" role="img" aria-label="motif-agent 구성요소 아키텍처">
<defs><marker id="ah" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" class="ah"/></marker></defs>
<rect x="20" y="20" width="620" height="110" rx="10" class="g-app"/>
<text x="36" y="44" class="t-h">앱 코드 (일반 Python)</text>
<rect x="36" y="58" width="138" height="56" rx="7" class="bx"/><text x="105" y="82" class="t-c">@agent</text><text x="105" y="100" class="t-s">에이전트 함수</text>
<rect x="186" y="58" width="138" height="56" rx="7" class="bx"/><text x="255" y="82" class="t-c">@block</text><text x="255" y="100" class="t-s">앱 블록 · 표준 블록 25</text>
<rect x="336" y="58" width="138" height="56" rx="7" class="bx"/><text x="405" y="82" class="t-c">@register</text><text x="405" y="100" class="t-s">도구</text>
<rect x="486" y="58" width="138" height="56" rx="7" class="bx"/><text x="555" y="82" class="t-c">@verifier</text><text x="555" y="100" class="t-s">검증기</text>
<rect x="20" y="160" width="620" height="100" rx="10" class="g-sdk"/>
<text x="36" y="184" class="t-h">motif.agent.sdk</text>
<rect x="36" y="196" width="190" height="50" rx="7" class="bx"/><text x="131" y="218" class="t-c">Context</text><text x="131" y="235" class="t-s">invoke · call · verify · release</text>
<rect x="238" y="196" width="180" height="50" rx="7" class="bx"/><text x="328" y="218" class="t-c">Runtime</text><text x="328" y="235" class="t-s">development · local · run()</text>
<rect x="430" y="196" width="194" height="50" rx="7" class="bx"/><text x="527" y="218" class="t-c">SecurityConfig · 감사 발행기</text><text x="527" y="235" class="t-s">SECURE 조립 · AuditEmitter</text>
<rect x="20" y="290" width="620" height="150" rx="10" class="g-core"/>
<text x="36" y="314" class="t-h">motif.agent.core</text>
<rect x="36" y="326" width="140" height="50" rx="7" class="bx"/><text x="106" y="348" class="t-c">Kernel</text><text x="106" y="365" class="t-s">기본 거부 · Permit</text>
<rect x="186" y="326" width="140" height="50" rx="7" class="bx"/><text x="256" y="348" class="t-c">ManagedEffect</text><text x="256" y="365" class="t-s">효과 저널 계약</text>
<rect x="336" y="326" width="140" height="50" rx="7" class="bx"/><text x="406" y="348" class="t-c">ReceiptAuthority</text><text x="406" y="365" class="t-s">서명 판정 기록</text>
<rect x="486" y="326" width="140" height="50" rx="7" class="bx"/><text x="556" y="348" class="t-c">ReleaseGate</text><text x="556" y="365" class="t-s">송출 판정</text>
<rect x="36" y="384" width="140" height="44" rx="7" class="bx"/><text x="106" y="405" class="t-c">PolicyHolder</text><text x="106" y="420" class="t-s">서명된 정책 번들</text>
<rect x="186" y="384" width="140" height="44" rx="7" class="bx"/><text x="256" y="405" class="t-c">ApprovalLedger</text><text x="256" y="420" class="t-s">승인 1회 소비</text>
<rect x="336" y="384" width="140" height="44" rx="7" class="bx"/><text x="406" y="405" class="t-c">OpenRuns</text><text x="406" y="420" class="t-s">실행 범위 상태</text>
<rect x="486" y="384" width="140" height="44" rx="7" class="bx"/><text x="556" y="405" class="t-c">Labels</text><text x="556" y="420" class="t-s">정보 흐름</text>
<rect x="670" y="20" width="270" height="230" rx="10" class="g-ext"/>
<text x="686" y="44" class="t-h">motif.agent.ext (선택 의존성)</text>
%%EXT_BADGES%%
<text x="686" y="236" class="t-s2">core 계약을 구현해 꽂힘</text>
<rect x="670" y="266" width="270" height="150" rx="10" class="g-ext"/>
<text x="686" y="290" class="t-h">motif.agent.bridge</text>
%%BRIDGE_BADGES%%
<text x="686" y="404" class="t-s2">외부 SDK 호출을 커널로</text>
<rect x="20" y="480" width="920" height="100" rx="10" class="g-out"/>
<text x="36" y="504" class="t-h">외부 시스템</text>
<rect x="36" y="516" width="160" height="48" rx="7" class="bx"/><text x="116" y="545" class="t-c">모델 API</text>
<rect x="212" y="516" width="160" height="48" rx="7" class="bx"/><text x="292" y="545" class="t-c">사내 도구 · DB</text>
<rect x="388" y="516" width="160" height="48" rx="7" class="bx"/><text x="468" y="545" class="t-c">감사 저장소</text>
<rect x="564" y="516" width="160" height="48" rx="7" class="bx"/><text x="644" y="545" class="t-c">OTel Collector</text>
<rect x="740" y="516" width="184" height="48" rx="7" class="bx"/><text x="832" y="537" class="t-c">devtools · viewer</text><text x="832" y="553" class="t-s">매니페스트 · trace</text>
<path d="M330 130 V156" class="ar" marker-end="url(#ah)"/>
<path d="M330 260 V286" class="ar" marker-end="url(#ah)"/>
<path d="M166 440 V512" class="ar" marker-end="url(#ah)"/><text x="174" y="472" class="t-s2">어댑터 (Permit 소비 후)</text>
<path d="M300 440 V512" class="ar" marker-end="url(#ah)"/>
<path d="M670 120 C655 120 655 380 646 380" class="ar dash" marker-end="url(#ah)"/>
<path d="M670 340 C658 340 658 400 646 400" class="ar dash" marker-end="url(#ah)"/>
</svg><figcaption>실선은 호출 방향, 점선은 확장이 core 계약에 꽂히는 지점입니다. 앱과 확장은 core를 거치지 않고 외부 시스템에 닿을 수 없습니다(어댑터는 커널이 Permit을 소비하며 부릅니다).</figcaption></figure>
"""

exec(open(os.path.join(S, "diagrams.py"), encoding="utf-8").read())
ARCH_SVG = ARCH_SVG.replace("%%EXT_BADGES%%", badges_svg(["FileEffectJournal", "FileHeadAnchor", "JsonlAuditSink", "SqliteAuditSink", "OtelBridge", "Ed25519 서명", "KeyRing", "analyzer", "replay", "LangChain", "providers.openai"], 686, 56, 238)[0])
ARCH_SVG = ARCH_SVG.replace("%%BRIDGE_BADGES%%", badges_svg(["MediatedHttp", "HttpxBridge", "MediatedBoto", "model_proxy", "Ruleset", "요청 검사기"], 686, 302, 238)[0])

SEQ_LANES = ["앱", "Context", "커널", "효과 저널", "어댑터", "검증기", "송출 게이트", "감사"]
SEQ_MESSAGES = [
    ("앱", "Context", "runtime.run(실행ID)", "call"),
    ("Context", "감사", "run.started", "call"),
    ("앱", "Context", "도구(ctx, 효과ID, 값)", "call"),
    ("Context", "효과 저널", "intent_recorded", "call"),
    ("Context", "커널", "authorize(경로)", "call"),
    ("커널", "커널", "범위·등록·규칙·권한", "self"),
    ("커널", "Context", "Permit", "reply"),
    ("Context", "효과 저널", "authorized · dispatched", "call"),
    ("Context", "커널", "execute(Permit, 값)", "call"),
    ("커널", "어댑터", "만료·바인딩·digest·가드 확인 후 호출", "call"),
    ("어댑터", "커널", "결과", "reply"),
    ("Context", "효과 저널", "confirmed", "call"),
    ("Context", "감사", "operation.completed", "call"),
    ("앱", "어댑터", "ctx.invoke(모델): 같은 인가·실행, 저널 기록 없음", "note"),
    ("앱", "Context", "ctx.release(값)", "call"),
    ("Context", "검증기", "요구 차원 검증", "call"),
    ("검증기", "Context", "서명된 Receipt", "reply"),
    ("Context", "감사", "verification.completed", "call"),
    ("Context", "송출 게이트", "봉인한 Receipt 집합 + 정책", "call"),
    ("송출 게이트", "Context", "RELEASE / BLOCK / ABSTAIN …", "reply"),
    ("Context", "감사", "release.decided", "call"),
    ("Context", "앱", "ReleaseResult", "reply"),
    ("앱", "Context", "실행 블록 종료", "call"),
    ("Context", "감사", "run.completed", "call"),
]
SEQ_SVG = sequence_svg(SEQ_LANES, SEQ_MESSAGES, "요청 한 번의 시퀀스 다이어그램")
def doc_link(page, label):
    return f'<a href="#{page}">{label}</a>'


OVERVIEW = doc("con", "런타임", "런타임 작동 원리", "에이전트 코드는 평범한 Python입니다. 외부와 닿는 지점 세 곳(모델·조회 호출, 도구 호출, 답 내보내기)만 런타임을 지나고, 그 세 곳에 같은 정책과 검증이 걸립니다.",
    '<h2 id="v-c1-architecture">구성요소와 정본 문서</h2>' + ARCH_SVG
    + table(["구성요소", "하는 일", "정본 문서"], [
        ["중재 커널", "등록된 경로만 허용하고 일회용 Permit으로 실행", doc_link("c2", "Permit과 중재 커널")],
        ["효과 저널", "도구 호출을 실행 전에 기록하고 결과 상태를 추적", doc_link("c3", "Effect Journal과 복구")],
        ["검증기와 Receipt", "값을 판정하고 서명된 판정 기록을 발급", doc_link("c4", "검증과 Receipt")],
        ["송출 게이트", "정책이 요구한 차원의 Receipt를 확인해 내보낼지 결정", doc_link("c5", "Release Gate의 송출 판정")],
        ["감사", "중재한 호출과 판정을 이벤트로 기록", doc_link("audit", "감사 이벤트")]])
    + '<h2 id="v-c1-layers">계층과 의존 방향</h2><div class=\'motion\' data-scenes=\'0\'></div>'
    + "<details class='more'><summary>계층별 책임 표</summary>" + table(["계층", "책임", "가져올 수 있는 것"], [
        ["앱 코드", "에이전트·블록·도구·검증기. 일반 Python", "<code>motif.agent.sdk</code>, <code>motif.agent.blocks</code>, <code>motif.agent.ext</code>"],
        ["<code>motif.agent.sdk</code>", "공개 API, 실행 수명주기, SECURE 구성 검증·조립, 감사 발행", "<code>motif.agent.core</code>"],
        ["<code>motif.agent.core</code>", "커널, 정책, Receipt, 송출 게이트, 효과 저널 계약, 승인, 라벨, 실행 식별자", "표준 라이브러리"],
        ["<code>motif.agent.ext</code>", "core 계약의 구현: 영속 저장소, 감사 저장소, OTel, 서명, 분석기", "<code>motif.agent.core</code> + 선택 의존성"],
        ["<code>motif.agent.bridge</code>", "외부 SDK·프로세스 경계를 커널 경로로 바꾸는 장치", "<code>motif.agent.core</code> + 전송 라이브러리"],
        ["<code>motif.agent.blocks</code>", "표준 블록 25종과 짝 검증기", "<code>motif.agent.sdk</code>"],
        ["<code>motif.agent.devtools</code>, <code>motif.viewer</code>", "매니페스트, CLI, 뷰어. 실행 통제에는 관여하지 않음", "core, sdk, ext, viewer"]]) + "</details>"
    + '<h2 id="v-c1-flow">요청 한 번의 흐름</h2>' + SEQ_SVG
    + "<p>각 단계의 검사와 거부 사유는 정본 문서에 있고, 이 흐름에서 남는 이벤트는 " + doc_link("audit", "감사 이벤트") + "에 있습니다. 직접 눌러 보며 따라가려면 " + doc_link("play", "플레이그라운드") + "를 여세요.</p>"
    + '<h2 id="v-c1-boundaries">보장 범위와 경계</h2>'
    + table(["헷갈리기 쉬운 것", "보장하는 것", "보장하지 않는 것", "정본"], [
        ["정책 평가와 실행 권한", "정책과 규칙을 통과해야 Permit이 발급되고, Permit 없이는 어댑터가 실행되지 않습니다. 등록되지 않은 경로는 기본 거부입니다.", "Permit은 소지자 토큰입니다. 정책을 통과했다는 사실이 Permit을 쓰는 쪽의 신원을 증명하지는 않습니다.", doc_link("c2", "Permit")],
        ["호출 중재와 프로세스 격리", "<code>ctx</code>를 거친 모델·조회·도구 호출은 모두 커널을 지납니다. <code>ctx</code>를 거치지 않는 방법이 SDK에 없습니다.", "에이전트 코드가 <code>ctx</code> 밖에서 직접 HTTP를 부르는 것은 막지 못합니다. 같은 프로세스 안에서 격리하지 않습니다.", doc_link("c2", "Permit")],
        ["실행 실패와 결과의 불확실성", "도구 호출은 실행 전에 의도를 기록하고, 결과가 불확실하면(<code>unknown</code>) 자동으로 다시 실행하지 않습니다.", "한 번만 실행됐다는 보장은 멱등 어댑터와 안정된 키가 있을 때만 성립합니다. 모델 호출은 저널에 기록하지 않습니다.", doc_link("c3", "Effect Journal")],
        ["검증 판정과 사실 여부", "요구된 차원마다 서명된 Receipt가 있어야 송출됩니다. 검증기가 예외를 던지면 UNKNOWN이고 FAIL과 UNKNOWN은 통과로 바뀌지 않습니다.", "검증기 로직이 옳은지는 보장하지 않습니다. 개발 구성의 서명 키는 공개되어 있어 위조할 수 있습니다.", doc_link("c4", "Receipt")],
        ["송출 정책과 외부 효과", "요구된 검증을 통과하지 못한 답은 나가지 않습니다. 정책이 요구한 검증은 <code>ctx.verify</code>를 빠뜨려도 송출 시점에 다시 실행됩니다.", "송출을 막아도 이미 실행된 도구 효과를 되돌리지 않습니다. 정책이 아무 차원도 요구하지 않으면 무엇이든 나갑니다.", doc_link("c5", "Release Gate")],
        ["감사 가능성과 변조 방지", "중재한 호출과 판정은 감사 이벤트로 남고, SECURE 구성에서는 기록에 실패하면 실행이 막힙니다.", "감사 저장소는 위변조 방지 로그가 아닙니다. 프롬프트와 응답 본문은 기록하지 않습니다.", doc_link("audit", "감사 이벤트")]]))

AUDIT_EVENTS = [
    ("run.started", "실행이 열림(<code>runtime.run</code> 진입)"),
    ("run.completed", "실행이 정상 종료"),
    ("run.failed", "실행이 예외나 취소로 종료. <code>reason_code</code>는 <code>cancelled</code> 또는 예외 클래스 이름"),
    ("block.started", "<code>@block</code> 진입"),
    ("block.completed", "<code>@block</code> 정상 종료"),
    ("block.failed", "<code>@block</code>이 예외로 종료"),
    ("operation.authorized", "커널 실행 가드를 통과해 어댑터를 부르기 직전"),
    ("operation.denied", "커널이 호출을 거부. <code>reason_code</code>가 거부 사유"),
    ("operation.completed", "모델·조회 호출이 끝났거나 도구 효과가 confirmed로 끝남"),
    ("operation.failed", "호출이 예외로 끝났거나 도구 효과가 failed·unknown으로 끝남. <code>reason_code</code>는 예외 클래스 이름, <code>effect_failed</code>, <code>unknown_outcome</code>"),
    ("verification.completed", "검증기 판정과 Receipt 발급"),
    ("release.decided", "송출 판정. <code>decision</code>과 <code>reason_code</code>가 결과"),
    ("effect.transitioned", "도구 효과의 상태 전이. <code>decision</code>이 새 상태, <code>attributes.effect_id</code>가 효과 ID"),
    ("approval.consumed", "승인 1회가 소비됨. <code>decision</code>은 <code>consumed</code>"),
    ("policy.changed", "런타임 정책 버전이 바뀜. <code>attributes.previous_policy_version</code>에 이전 버전"),
]

AUDIT = doc("con", "런타임", "감사 이벤트", "런타임은 중재한 호출과 판정을 감사 이벤트로 남깁니다. 이 페이지는 이벤트의 종류와 필드, 기록에 실패했을 때의 동작, 기록하지 않는 것을 정의합니다.",
    "<h2>이벤트 종류</h2>" + table(["이벤트", "남는 때"], [[f"<code>{name}</code>", meaning] for name, meaning in AUDIT_EVENTS])
    + "<h2>필드</h2>" + table(["필드", "내용"], [
        ["<code>event_id</code>, <code>timestamp</code>, <code>event_type</code>, <code>run_id</code>", "모든 이벤트에 있습니다. <code>timestamp</code>는 시간대가 있는 값입니다"],
        ["<code>agent_id</code>, <code>principal_id</code>, <code>node_id</code>, <code>operation_id</code>, <code>parent_operation_id</code>", "이벤트가 속한 에이전트·요청자·노드·연산. 해당하지 않으면 비어 있습니다"],
        ["<code>target</code>", "연산의 경로 <code>종류:자원.동작</code> 같은 이벤트의 대상"],
        ["<code>decision</code>, <code>reason_code</code>", "결정과 사유 코드. 코드의 뜻은 " + doc_link("d5", "사유 코드") + "에 있습니다"],
        ["<code>policy_version</code>", "이벤트 시점의 정책 버전"],
        ["<code>trace_id</code>, <code>span_id</code>", "트레이스 연결을 구성했을 때 채워집니다(" + doc_link("e3", "OpenTelemetry") + ")"],
        ["<code>replayed</code>", "저널 기반 백엔드가 이미 기록된 효과 결과를 다시 실행하지 않고 재사용했을 때 true"],
        ["<code>attributes</code>", "문자열 값만 가진 부가 정보. 예: <code>effect_id</code>"],
        ["<code>schema_version</code>", "기록 형식의 버전"]])
    + "<h2>한 실행에서 남는 이벤트</h2><p>튜토리얼 " + doc_link("a8", "A8") + "에서 만든 에이전트를 한 번 실행했을 때 기록된 순서입니다(<code>RecordedEvents</code>로 확인).</p>"
    + table(["순서", "이벤트", "뜻"], [
        ["1", "<code>run.started</code>", "실행이 열림"], ["2", "<code>block.started</code>", "블록 진입"],
        ["3", "<code>effect.transitioned</code> ×3", "도구 효과를 intent_recorded → authorized → dispatched 순으로 먼저 기록"],
        ["4", "<code>operation.authorized</code>", "커널 실행 가드 통과, 어댑터 호출 직전"],
        ["5", "<code>effect.transitioned</code>, <code>operation.completed</code>", "도구 결과 confirmed"],
        ["6", "<code>operation.authorized</code>, <code>operation.completed</code>", "모델 호출"],
        ["7", "<code>block.completed</code>", "블록 종료"], ["8", "<code>verification.completed</code>", "검증기 판정과 Receipt 발급"],
        ["9", "<code>release.decided</code>", "송출 판정"], ["10", "<code>run.completed</code>", "실행 종료"]])
    + "<h2>기록에 실패하면</h2><ul class='plain'><li>SECURE 구성에서 감사 저장소가 실패하면 실행이 막힙니다. 첫 이벤트부터 실패하면 어떤 도구 효과도 실행되지 않습니다(" + doc_link("e2", "PostgreSQL") + "에서 확인).</li>"
    "<li>송출 판정을 기록하지 못하면 결과는 <code>block audit_unavailable</code>입니다.</li>"
    "<li>관측자와 트레이스 연결은 실패해도 실행과 감사 기록을 바꾸지 않습니다. 경고 로그만 남습니다.</li></ul>"
    + "<h2>기록하지 않는 것과 한계</h2><ul class='plain'><li>이벤트에는 프롬프트·응답·도구 인자가 없습니다. 무엇이 일어났는지만 남습니다. 본문이 필요하면 <code>motif.agent.ext.replay.Recorder</code>를 씁니다.</li>"
    "<li><code>attributes</code>에는 앱이 고른 식별자(실행 ID, 효과 ID, 노드 이름)가 그대로 들어갑니다. 사용자 입력으로 만들지 마세요.</li>"
    "<li>감사 저장소는 위변조 방지 로그가 아닙니다. 저장소 테이블에 UPDATE·DELETE 권한을 주지 마세요.</li></ul>"
    + "<h2>이벤트를 보는 방법</h2>" + table(["하려는 일", "문서"], [
        ["JSONL 파일로 쓰고 한 실행을 호출 트리로 보기", doc_link("a8", "A8. 기록 확인하기")],
        ["그래프에 실행을 겹쳐 보기", doc_link("viewer", "뷰어")],
        ["PostgreSQL에 저장하기", doc_link("e2", "PostgreSQL 감사 저장소")],
        ["OTel span과 지표로 내보내기", doc_link("e3", "OpenTelemetry")]]))

ext_rows = [
    ["모델·조회 어댑터", "<code>async (content: bytes, operation: Operation) -&gt; bytes</code>", "<code>Runtime.local(adapters={경로: 어댑터})</code>. dict 함수는 <code>json_adapter(fn)</code>", "<code>examples/deploy/model.py</code>"],
    ["블록 프로바이더", "<code>ModelProvider(name, complete)</code>, <code>SearchProvider</code>, <code>MasterProvider</code>, <code>SqlProvider(name, query)</code> 등", "<code>Runtime.development(providers=[...])</code>, 블록 인자", "E2의 <code>postgres_source</code>"],
    ["도구", "<code>@register(resource, action, *, encode, decode, recovery)</code>", "<code>registered=[...]</code>", "튜토리얼 A4"],
    ["검증기", "<code>verifier_id</code>, <code>verifier_version</code>, <code>dimension_id</code>, <code>async verify(calls, subject, evidence)</code>. 선택 속성 <code>method</code>, <code>independent_of_generator</code>", "<code>verifiers=[...]</code>", "튜토리얼 A3"],
    ["정책", "<code>PolicyLayer</code>(요구 차원·허용/금지 권한·수정 허용·사람 검토), 서명된 <code>PolicyBundle</code>", "<code>policy_layers=</code> 또는 <code>SecurityConfig(policy_holder=)</code>", "<code>examples/deploy/issue_bundle.py</code>"],
    ["커널 규칙", "<code>(operation: Operation) -&gt; str | None</code>. 문자열이면 그 사유로 거부", "<code>Runtime.local(rules=[...])</code>", ""],
    ["권한 디렉터리", "<code>permissions_of(principal) -&gt; frozenset[Permission]</code>", "<code>SecurityConfig(principal_directory=)</code>", "<code>examples/deploy/secure_runtime.py</code>의 <code>StaticDirectory</code>"],
    ["감사 저장소", "<code>append(event: AuditEvent) -&gt; None</code>. 실패는 <code>AuditUnavailable</code>", "<code>Runtime.local(audit=)</code>", "E2의 <code>PostgresAuditSink</code>"],
    ["감사 관측자", "<code>observe(event: AuditEvent) -&gt; None</code>. 예외는 무시됨", "<code>observers=[...]</code>", "E3의 <code>OtelBridge</code>"],
    ["트레이스 연결", "<code>link(run_id, operation_id, parent_operation_id) -&gt; (trace_id, span_id) | None</code>, 선택 <code>activate(run_id, operation_id)</code>", "<code>Runtime.local(trace_link=)</code>", "E3"],
    ["결과 관측자", "<code>observe_result(observation)</code>. 개발 구성 전용", "<code>result_observers=[...]</code>", ""],
    ["효과 저널", "<code>begin</code>, <code>append</code>, <code>state_of</code>, <code>meta_of</code>, <code>history</code>, <code>unfinished</code>", "<code>Runtime.local(journal=)</code>", "<code>FileEffectJournal</code>"],
    ["앵커·카운터", "<code>HeadAnchor.load/record</code>, <code>MonotonicCounter</code>", "<code>FileEffectJournal(anchor=)</code>, <code>FileHeadAnchor(counter=)</code>", "<code>examples/deploy/secure_runtime.py</code>"],
    ["진단 보관", "<code>put(key, value)</code>, <code>get(key)</code>", "<code>Runtime.local(diagnostic_records=)</code>", "<code>JsonRecordStore</code>"],
    ["외부 SDK 요청 검사", "<code>(described: Mapping) -&gt; None</code>. 거부는 <code>RequestRefused</code>", "<code>MediatedHttp(resource, origins=, inspect=)</code>", "<code>Ruleset</code>, <code>examples/seams</code>"],
    ["LangChain", "<code>LangChainModel</code>, <code>LangChainTool</code>, <code>MediatedChatModel</code>, <code>mediated_tool</code>", "<code>providers=[...]</code>", "<code>motif.agent.ext.langchain</code>"]]
E1 = doc("ref", "레퍼런스", "확장 인터페이스", "프레임워크를 바꾸지 않고 기능을 붙이는 자리입니다. 모두 Protocol(구조적 타입)이라 상속 없이 메서드만 맞추면 됩니다.",
    "<h2>확장점 목록</h2>" + table(["확장점", "구현할 형태", "넘기는 곳", "예"], ext_rows)
    + "<h2>확장을 만들 때의 규칙</h2><ul class='plain'><li>확장(<code>motif.agent.ext</code>, <code>motif.agent.bridge</code>)은 <code>motif.agent.sdk</code>를 가져오지 않습니다. 컨텍스트는 <code>motif.agent.core.effects.MediatedContext</code>로 받습니다. 앱 코드에서 만드는 확장은 이 제약이 없습니다.</li><li>감사 저장소는 SECURE에서 실패하면 실행을 막습니다. 일시 장애에 재시도하지 말고 <code>AuditUnavailable</code>을 올리세요. 재시도는 기록 순서를 흐립니다.</li><li>관측자와 트레이스 연결은 실패해도 실행이 바뀌지 않게 설계되어 있습니다. 반대로 실행을 막아야 하는 검사는 관측자가 아니라 커널 규칙이나 검증기로 넣습니다.</li><li>감사 이벤트에는 payload·프롬프트·응답이 없습니다. 확장이 이를 다시 모으려 하지 마세요(<a href=\"#audit\">감사 이벤트</a>).</li><li>장수 객체(런타임, 저장소)에 실행별 항목을 쌓지 마세요. 상한 없는 컨테이너는 메모리 상한 규칙 위반입니다.</li></ul>")

pg_schema = file_text(os.path.join(PG, "schema.sql"))
E2 = doc("ext", "운영", "PostgreSQL 감사 저장소와 SQL 소스", "PostgreSQL을 두 곳에 붙입니다. <code>query_sql</code> 블록의 SQL 소스와 감사 저장소입니다. 로컬 PostgreSQL 16 서버와 psycopg 3.3에서 실행해 확인했습니다.",
    "<h2>스키마와 역할</h2><p>프레임워크의 정책 검사와 별도로 DB 권한에서도 막히게 역할을 나눕니다. 질의용 역할은 열 단위 SELECT와 읽기 전용 트랜잭션만, 감사용 역할은 INSERT만 가집니다.</p>" + snippet(pg_schema, "text", "schema.sql")
    + shell("psql -h 127.0.0.1 -p 55432 -U postgres -v ON_ERROR_STOP=1 -f schema.sql")
    + "<h2>query_sql용 SQL 소스</h2><p><code>SqlProvider(name, query)</code>의 <code>query</code>는 <code>SqlQuery(sql, maximum_rows, parameters)</code>를 받아 <code>{\"columns\": [...], \"rows\": [[...]]}</code>를 돌려줍니다. 행 수는 <code>maximum_rows</code>를 넘으면 안 되므로 <code>fetchmany</code>로 자릅니다. 값은 스칼라만 허용되므로 <code>numeric</code> 등은 문자열로 바꿉니다.</p>"
    + snippet(file_text(os.path.join(PG, "pg_sql.py")), "python", "pg_sql.py") + snippet(file_text(os.path.join(PG, "run_query_sql.py")), "python", "run_query_sql.py")
    + shell("uv run --with 'psycopg[binary]>=3.2' python run_query_sql.py", "('customer', 'total') (('kim', '129000.00'), ('park', '87000.00'))\nblocks/query_sql/service.py: sql: column_not_allowed\nblocks/query_sql/service.py: sql: not_a_select, limit_missing_or_too_large")
    + "<p>정책을 우회해 DB에 직접 붙어도 역할 권한이 막습니다.</p>" + shell("psql ... -U agent_reader -c \"select card_number from orders limit 1\"\npsql ... -U agent_reader -c \"update orders set total=0 where id=1\"", "ERROR:  permission denied for table orders\nERROR:  cannot execute UPDATE in a read-only transaction")
    + "<h2>감사 저장소</h2><p><code>AuditSink</code>는 <code>append(event)</code> 하나입니다. 레코드는 <code>audit_record(event)</code>로 만들면 JSONL 저장소와 같은 형식이 됩니다. 실패는 <code>AuditUnavailable</code>로 올립니다.</p>"
    + snippet(file_text(os.path.join(PG, "pg_audit.py")), "python", "pg_audit.py")
    + "<p><code>examples/deploy/secure_runtime.py</code>의 <code>build_runtime(..., audit=PostgresAuditSink(dsn))</code>로 넘깁니다.</p>" + snippet(file_text(os.path.join(PG, "run_pg_audit.py")), "python", "run_pg_audit.py")
    + shell("uv run --with 'psycopg[binary]>=3.2' python run_pg_audit.py pg-run-1\npsql ... -At -c \"select event_type, count(*) from audit_events where run_id like 'pg-run-1%' group by 1 order by 1\"",
        "pg-run-1 release ok\nblock.completed|2\nblock.started|2\neffect.transitioned|4\noperation.authorized|2\noperation.completed|2\nrelease.decided|1\nrun.completed|1\nrun.started|1\nverification.completed|1")
    + "<h3>DB가 기록을 거부하면</h3><p>INSERT 권한을 회수하고 실행하면 첫 이벤트에서 실행이 막히고 어떤 도구 효과도 실행되지 않습니다(저널 줄 수 변화 없음).</p>"
    + shell("psql ... -c \"REVOKE INSERT ON audit_events FROM agent_audit\"\nuv run --with 'psycopg[binary]>=3.2' python run_pg_audit.py pg-run-2", "pg-run-2 AuditWriteFailed sdk/audit.py: append: the audit sink did not record run.started")
    + "<h2>운영 주의</h2><ul class='plain'><li><code>append</code>는 동기 호출이고 이벤트 루프 스레드에서 불립니다. 이벤트마다 DB 왕복 지연이 요청 지연에 더해집니다(요청 한 번에 이벤트 약 16개). 지연이 문제면 같은 호스트의 JSONL 저장소를 쓰고 별도 수집기로 옮깁니다.</li><li>연결이 끊기면 연결을 버리고 다음 이벤트에서 다시 연결합니다. 끊긴 순간의 이벤트는 실패로 처리되어 그 실행은 막힙니다.</li><li>감사 저장소의 한계는 <a href=\"#audit\">감사 이벤트</a>에 있습니다. 테이블에는 INSERT만 허용하세요.</li><li><code>query_sql</code>은 <code>parameters</code>를 넘길 수 있지만, 열 제한이 있는 정책에서는 파라미터 표현이 거부될 수 있습니다. 이 예제는 파라미터 없이 검증했습니다.</li></ul>")

otel_setup = file_text(os.path.join(OT, "otel_setup.py"))
collector_excerpt = file_text(os.path.join(OT, "collector_excerpt.txt"))
E3 = doc("ext", "운영", "OpenTelemetry로 트레이스 내보내기", "감사 이벤트를 OTel span과 지표로 내보냅니다. OTel Collector 0.104를 띄우고 OTLP HTTP로 실제 전송해 확인했습니다.",
    "<h2>무엇이 나가나</h2>" + table(["종류", "이름", "단위"], [
        ["span", "<code>agent.run</code>", "실행 하나(루트)"], ["span", "<code>agent.block &lt;노드 ID&gt;</code>", "블록"], ["span", "<code>agent.operation &lt;종류:자원.동작&gt;</code>", "모델·도구 호출"],
        ["span", "<code>agent.verification &lt;차원&gt;</code>", "검증"], ["span event", "<code>effect.transitioned</code>, <code>release.decided</code> 등", "span 안의 이벤트"],
        ["지표", "<code>agent.events</code>", "이벤트 수(counter)"], ["지표", "<code>agent.operation.duration</code>", "연산 시간(histogram, 초)"]])
    + "<h2>설치와 설정</h2><ol class='steps plainsteps'><li>선택 의존성 <code>otel</code>과 OTel SDK, OTLP 내보내기 패키지를 설치합니다. 컨테이너 이미지에도 같은 패키지를 설치합니다." + shell("python -m pip install 'motif-agent[otel]' opentelemetry-sdk opentelemetry-exporter-otlp-proto-http") + "<p class='expect'>이 문서의 검증은 <code>uv run --with opentelemetry-exporter-otlp-proto-http</code>로 임시 설치해 실행했습니다.</p></li>"
    + "<li>TracerProvider와 MeterProvider를 만들고 <code>OtelBridge</code>에 넘깁니다." + snippet(otel_setup, "python", "otel_setup.py") + "</li>"
    + "<li>브리지를 <code>observers</code>와 <code>trace_link</code>에 <b>함께</b> 넘깁니다. 그래야 감사 기록의 <code>trace_id</code>가 span과 같아지고, 어댑터 안의 HTTP 계측 span이 연산 span의 자식이 됩니다." + snippet("runtime = build_runtime(data, keys, observers=(bridge,), trace_link=bridge)", "python") + "</li>"
    + "<li>Collector 설정입니다(검증용 debug 출력)." + snippet(file_text(os.path.join(OT, "collector.yaml")), "text", "collector.yaml") + shell("docker run -d --name otelcol -p 4318:4318 \\\n  -v $PWD/collector.yaml:/etc/otelcol/config.yaml:ro otel/opentelemetry-collector:0.104.0") + "</li>"
    + "<li>실행합니다." + snippet(file_text(os.path.join(OT, "run_otel.py")), "python", "run_otel.py") + shell("uv run --with 'opentelemetry-exporter-otlp-proto-http>=1.27' python run_otel.py", "release ok\ntrace ids in audit: ['e46f7f0e1341bd393e0a31ec16e5a232']\nopen spans after run: 0") + "</li></ol>"
    + "<h2>Collector가 받은 것</h2><p>같은 실행의 Collector 출력 발췌입니다. 감사 기록의 <code>trace_id</code>와 span의 Trace ID가 같습니다.</p>" + snippet(collector_excerpt, "text", "docker logs otelcol (발췌)")
    + "<h2>운영 주의</h2><ul class='plain'><li>브리지는 감사 이벤트의 속성(<code>attributes</code>)을 모두 <code>agent.attr.*</code> span 속성으로 내보냅니다. 감사 이벤트에는 payload가 없지만, 앱이 고른 식별자(실행 ID, 효과 ID, 노드 이름)는 그대로 나갑니다.</li><li>실행 종료 이벤트가 오기 전까지 실행별 span을 열어 둡니다. 종료 이벤트가 없는 실행이 쌓이면 <code>max_open_runs</code>(기본 1024)에서 오래된 실행을 닫습니다. <code>runtime.run</code>으로 연 실행은 항상 종료 이벤트가 있습니다.</li><li>브리지가 예외를 던져도 감사 기록과 결정은 바뀌지 않습니다. 경고 로그만 남습니다.</li><li>k8s에서는 <code>OTEL_EXPORTER_OTLP_ENDPOINT</code>를 Collector 서비스 주소로 설정합니다. 위 <code>otel_setup.py</code>가 이 변수를 읽습니다.</li></ul>")


def short_signature(text):
    for prefix in ("motif.agent.sdk.runtime.", "collections.abc.", "typing.", "motif.agent.blocks.repository.model.", "motif.agent.blocks.repository.search.", "motif.agent.blocks.repository.sql.", "motif.agent.blocks.repository.master.", "decimal.", "datetime."):
        text = text.replace(prefix, "")
    return text


def block_page(entry):
    verifiers = entry["verifiers"] or []
    ver_rows = [[f"<code>{E(v['name'])}</code>", f"<code>{E(v['signature'])}</code>"] for v in verifiers]
    contract = entry["response_contract"]
    contract_html = "<p>외부 응답 계약이 없습니다.</p>" if contract is None else snippet(contract if isinstance(contract, str) else json.dumps(contract, ensure_ascii=False, indent=2), "text", "응답 JSON 형태")
    body = (
        "<h2>개요</h2>" + table(["항목", "내용"], [["역할(role)", f"<code>{E(entry['role'])}</code>"], ["외부 호출", E(entry["external_call"])], ["가져오기", f"<code>from motif.agent.blocks.{E(entry['name'] if entry['name'] != 'classify_batch' else 'classify')} import {E(entry['name'])}</code>"]])
        + "<h2>시그니처</h2>" + snippet(short_signature(entry["signature"]), "python")
        + "<h2>외부 응답 계약</h2>" + contract_html
        + "<h2>짝 검증기</h2>" + (table(["검증기", "생성자"], ver_rows) if ver_rows else "<p>짝 검증기가 없습니다.</p>")
        + "<h2>실패</h2><p>" + E(entry["failure"]) + "</p>"
        + "<h2>실행 예제</h2>" + snippet(entry["example"].rstrip("\n"), "python", f"{entry['name']}.py") + shell(f"uv run python {entry['name']}.py", entry["output"].rstrip("\n"))
        + '<a class="next" href="#blocks">← 표준 블록 목록</a>'
    )
    return doc("ref", "표준 블록", E(entry["name"]), E(entry["description"]), body)


BLOCK_VIEWS = {f"b-{e['name']}": block_page(e) for e in BLOCKS}
BLOCK_TITLES = {f"b-{e['name']}": e["name"] for e in BLOCKS}
catalog_rows = "".join(
    f'<tr data-q="{E((e["name"] + " " + e["description"] + " " + e["external_call"] + " " + " ".join(v["name"] for v in e["verifiers"] or [])).lower())}"><td><a href="#b-{e["name"]}"><code>{E(e["name"])}</code></a></td><td>{E(e["description"])}</td><td>{E(e["external_call"])}</td><td>{", ".join("<code>" + E(v["name"]) + "</code>" for v in e["verifiers"] or []) or "—"}</td></tr>'
    for e in BLOCKS)
BLOCKS_INDEX = doc("ref", "레퍼런스", "표준 블록", "<code>motif.agent.blocks</code>의 25개 블록입니다. 블록마다 시그니처, 외부 응답 계약, 짝 검증기, 실패 조건, 실제로 실행한 예제와 출력이 있습니다.",
    "<h2>블록 목록</h2>"
    + '<div class="filters"><input type="search" id="bq" placeholder="블록 이름·설명·검증기로 검색" aria-label="블록 검색"></div>'
    + '<div class="tablewrap"><table id="btable"><thead><tr><th>블록</th><th>하는 일</th><th>외부 호출</th><th>짝 검증기</th></tr></thead><tbody>' + catalog_rows + "</tbody></table></div>"
    + "<h2>세 가지 사용 수준</h2><p>블록은 내부 구현을 몰라도 쓰도록 만들었습니다. 기본 사용은 최소 인자만 받고, 고급 사용은 처리 전략과 동작을 바꾸며, 확장 사용은 직접 만든 공급자·규칙·파서·검증기를 연결합니다. 기본 사용에는 고급 설정이 필요 없습니다.</p><p>모델을 쓰는 블록은 <code>chat_model</code> 하나면 됩니다. 문자열을 받아 문자열을 돌려주는 어떤 LLM 함수든 감싸면, 블록이 지시문·입력·설정·응답 JSON Schema로 프롬프트를 만들고 답에서 JSON 객체를 꺼냅니다. 블록별 응답 형식을 몰라도 됩니다.</p>" + snippet("from motif.agent.blocks.classify import classify\nfrom motif.agent.blocks.repository.model import chat_model\n\n\nasync def ask(prompt: str) -> str:\n    return await my_llm_client.complete(prompt)\n\n\nllm = chat_model(\"llm\", ask)\nruntime = Runtime.development(providers=[llm])\nasync with runtime.run(\"run-1\") as ctx:\n    chosen = await classify(ctx, \"환불해 주세요\", [\"refund\", \"delivery\"], model=llm)", "python", "basic.py") + table(["블록", "기본 사용", "고급 설정", "확장 지점"], [
        ['<a href="#b-answer"><code>answer</code></a>', "<code>answer(ctx, llm, question, documents)</code>", "<code>prompt, attempts, parameters</code>", "<code>ModelProvider + response_schema, CitationVerifier</code>"],
        ['<a href="#b-calculate"><code>calculate</code></a>', "<code>calculate(ctx, &quot;price * 3&quot;, {&quot;price&quot;: &quot;1.10&quot;})</code>", "—", "<code>CalculationVerifier</code>"],
        ['<a href="#b-chunk"><code>chunk</code></a>', "<code>chunk(ctx, parsed)</code>", "<code>size, overlap, document_id</code>", "—"],
        ['<a href="#b-clarify"><code>clarify</code></a>', "<code>clarify(ctx, [Slot(name, question)], filled)</code>", "<code>limit</code>", "—"],
        ['<a href="#b-classify"><code>classify</code></a>', "<code>classify(ctx, text, [&quot;refund&quot;, &quot;delivery&quot;], model=llm)</code>", "<code>rules, embedder, multiple, minimum_similarity, prompt, attempts</code>", "<code>Label(description), embedding_model, AllowedLabelVerifier</code>"],
        ['<a href="#b-classify_batch"><code>classify_batch</code></a>', "<code>classify_batch(ctx, texts, [&quot;refund&quot;, &quot;delivery&quot;], model=llm)</code>", "<code>rules, batch_size, prompt, attempts</code>", "<code>Label(description)</code>"],
        ['<a href="#b-dispatch_tool"><code>dispatch_tool</code></a>', "<code>dispatch_tool(ctx, tools, name, effect_id, arguments)</code>", "—", "<code>@block, @agent, register</code>"],
        ['<a href="#b-extract"><code>extract</code></a>', "<code>extract(ctx, text, [&quot;city&quot;], model=llm)</code>", "<code>patterns, prompt, attempts</code>", "<code>EntityType(description), SpanInSourceVerifier</code>"],
        ['<a href="#b-generate"><code>generate</code></a>', "<code>generate(ctx, llm, prompt, input)</code>", "<code>maximum_length, parameters, attempts</code>", "<code>GroundingVerifier, CitationVerifier</code>"],
        ['<a href="#b-guardrail"><code>guardrail</code></a>', "<code>guardrail(ctx, text, [length_check(maximum=500)], stage=&quot;input&quot;)</code>", "<code>pattern_check, model_check</code>", "<code>GuardrailCheck, GuardrailVerifier</code>"],
        ['<a href="#b-link_entity"><code>link_entity</code></a>', "<code>link_entity(ctx, mention, kind, master=master)</code>", "<code>minimum_score, parameters</code>", "<code>MasterProvider, MasterCodeVerifier</code>"],
        ['<a href="#b-mask_pii"><code>mask_pii</code></a>', "<code>mask_pii(ctx, text)</code>", "<code>mask</code>", "<code>patterns, PiiVerifier</code>"],
        ['<a href="#b-merge_ranked"><code>merge_ranked</code></a>', "<code>merge_ranked(ctx, [by_words, by_vector])</code>", "<code>weights, k, limit</code>", "—"],
        ['<a href="#b-normalize"><code>normalize</code></a>', "<code>normalize(ctx, text)</code>", "—", "<code>steps</code>"],
        ['<a href="#b-pack_context"><code>pack_context</code></a>', "<code>pack_context(ctx, documents, budget=3000)</code>", "<code>limit, per_document</code>", "<code>measure</code>"],
        ['<a href="#b-parse_document"><code>parse_document</code></a>', "<code>parse_document(ctx, pdf, provider=pymupdf_provider())</code>", "<code>media_type, prompt</code>", "<code>ParserProvider</code>"],
        ['<a href="#b-query_sql"><code>query_sql</code></a>', "<code>query_sql(ctx, sql, source=db, policy=policy)</code>", "<code>maximum_rows, parameters</code>", "<code>SqlProvider, SqlPolicyVerifier</code>"],
        ['<a href="#b-render_template"><code>render_template</code></a>', "<code>render_template(ctx, template, values)</code>", "—", "—"],
        ['<a href="#b-rerank"><code>rerank</code></a>', "<code>rerank(ctx, query, documents, provider=reranker)</code>", "<code>limit, prompt</code>", "<code>RerankProvider, cross_encoder_provider</code>"],
        ['<a href="#b-resolve_date"><code>resolve_date</code></a>', "<code>resolve_date(ctx, expression, today=today)</code>", "<code>model, prompt, attempts</code>", "<code>DateVerifier</code>"],
        ['<a href="#b-retrieve"><code>retrieve</code></a>', "<code>retrieve(ctx, query, source=index)</code>", "<code>limit, minimum_score, parameters</code>", "<code>SearchProvider</code>"],
        ['<a href="#b-route"><code>route</code></a>', "<code>route(ctx, classification, routes, fallback=&quot;human&quot;)</code>", "<code>rules, minimum_confidence, destinations, model</code>", "<code>RouteRule</code>"],
        ['<a href="#b-structured_output"><code>structured_output</code></a>', "<code>structured_output(ctx, llm, input, Invoice)</code>", "<code>prompt, attempts, response_schema</code>", "<code>parse, SchemaVerifier</code>"],
        ['<a href="#b-text_to_sql"><code>text_to_sql</code></a>', "<code>text_to_sql(ctx, question, model=llm, policy=policy)</code>", "<code>schema, prompt, attempts</code>", "<code>SqlPolicy(columns, functions), SqlPolicyVerifier</code>"],
        ['<a href="#b-track_state"><code>track_state</code></a>', "<code>track_state(ctx, state, updates)</code>", "<code>known, clear</code>", "—"],
    ]) + "<ul class='plain'><li>확장 사용: 직접 만든 <code>ModelProvider</code>는 <code>ModelRequest(instruction, input, parameters, response_schema)</code>를 받습니다. <code>response_schema</code>를 공급사의 구조화 출력 기능에 그대로 넘기면 됩니다.</li><li>검색·마스터·SQL 공급자 함수는 JSON 대신 <code>Document</code>, <code>MasterRecord</code>, <code>Rows</code>를 그대로 돌려줘도 됩니다.</li><li><code>structured_output</code>은 dataclass 하나로 응답 스키마와 파서를 만듭니다. 지원하지 않는 타입은 모델을 부르기 전에 거부하고, 모델이 틀린 필드는 <code>response.items[0]: is missing name</code>처럼 경로로 알려 줍니다.</li><li>모델·검색·SQL 호출은 모두 런타임을 거치므로, 블록마다 몇 번 호출했고 재시도가 있었는지는 감사 기록과 <code>motif-agent trace</code>의 operation span으로 봅니다. 공급자를 런타임에 등록하지 않으면 빠진 경로와 <code>providers=[...]</code>로 고치는 방법을 오류 메시지가 알려 줍니다.</li></ul>"
    + "<h2>모든 블록의 공통 규칙</h2><ul class='plain'><li>라벨, 규칙, 질문 문구는 호출 인자입니다. 모델을 쓰는 블록과 검증기는 기본 지시문(영어)과 응답 JSON Schema를 갖고, <code>prompt</code>로 지시문만 바꿉니다. 응답 형식은 스키마가 정하므로 지시문에 형식을 적지 않아도 됩니다.</li><li>모델을 쓰는 블록은 응답이 계약과 다르면 블록 전용 예외(<code>SdkError</code> 하위)를 내고, <code>attempts</code>만큼 같은 요청을 다시 보냅니다. 오류 내용을 모델에 돌려주지는 않습니다. 임베딩·재정렬·문서 파싱·guardrail 판정기는 재시도가 없습니다.</li><li>인자가 맞지 않으면 <code>ValueError</code>입니다.</li><li>짝 검증기는 <code>dimension_id</code>를 생성자로 받고, 앱이 그 차원을 레지스트리에 등록합니다. 블록을 거치지 않은 값도 송출 단계에서 다시 검사합니다.</li><li>요약처럼 프롬프트만 다른 작업은 <code>generate</code>를 앱의 <code>@block(role=...)</code>으로 감쌉니다.</li><li>블록 결과(<code>Document</code>, <code>Classification</code>, <code>Decimal</code>, 날짜 등)를 <code>ctx.verify</code>, <code>ctx.release</code>, 근거(evidence)로 넘길 때는 <code>from motif.agent.blocks import json_value</code>로 JSON 값으로 바꿉니다. <code>Classification</code>과 <code>ResolvedDate</code>는 짝 검증기가 읽는 <code>label</code>, <code>date</code> 필드로 바뀝니다.</li><li>공급자를 만든 쪽은 <code>await provider.probe(request)</code>로 런타임과 같은 JSON 왕복과 같은 응답 검사를 미리 돌려 계약 위반을 시험에서 찾습니다. 응답 규약 위반 예외는 모두 <code>ResponseInvalid</code>를 상속합니다.</li><li>예제의 모델·검색·파서는 <code>Scripted</code>나 작은 함수로 대체했습니다. <code>parse_document</code>, <code>rerank</code>는 실제 pymupdf·docling·cross-encoder 없이 가짜 공급자로 실행했습니다.</li></ul>")

EXTRA_VIEWS = {"c1": OVERVIEW, "audit": AUDIT, "e1": E1, "e2": E2, "e3": E3, "blocks": BLOCKS_INDEX}
