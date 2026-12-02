"""Diagram definitions. Coordinates are hand-placed; labels are bilingual."""

from .kit import Diagram, Sequence, tw

REGISTRY = {}


def diagram(fn):
    REGISTRY[fn.__name__] = fn
    return fn


def pick(lang):
    return lambda en, ko: ko if lang == "ko" else en


@diagram
def architecture(lang):
    t = pick(lang)
    d = Diagram("dg-architecture", 860, 448,
                t("Runtime components", "런타임 구성 요소"),
                t("The application configures a Runtime. A Context routes managed calls through the mediation kernel to adapters and sends candidates through verifiers to the release gate. The journal and audit sink record state and events.",
                  "애플리케이션이 Runtime을 구성합니다. Context는 관리되는 호출을 중재 커널을 거쳐 어댑터로, 후보 결과를 검증기를 거쳐 송출 게이트로 보냅니다. 저널과 감사 sink가 상태와 이벤트를 기록합니다."),
                lang, min_width=780)
    d.region(16, 16, 828, 84, t("APPLICATION", "애플리케이션"), "group")
    d.region(16, 124, 624, 284, t("MOTIF RUNTIME", "MOTIF 런타임"), "trust")
    appmod = d.node(40, 40, 130, 46, "App · Module", t("declarations", "선언"), "app")
    deliver = d.node(470, 40, 140, 46, t("Delivery", "전달 경로"), t("your code", "애플리케이션 코드"), "app", sub_mono=False)
    runtime = d.node(40, 168, 120, 48, "Runtime", t("config · lifecycle", "설정 · 수명주기"), "comp", sub_mono=False)
    context = d.node(40, 266, 120, 48, "Context", t("one per run", "run마다 하나"), "comp", sub_mono=False)
    verifiers = d.node(290, 168, 130, 48, t("Verifiers", "검증기"), t("verdicts", "판정"), "comp", sub_mono=False)
    gate = d.node(470, 168, 140, 48, t("Release gate", "송출 게이트"), t("policy decision", "정책 판정"), "gate", sub_mono=False)
    kernel = d.node(290, 266, 130, 48, t("Mediation kernel", "중재 커널"), t("route · scope · policy", "경로 · 범위 · 정책"), "core", sub_mono=False)
    adapter = d.node(470, 266, 140, 48, t("Adapter", "어댑터"), t("approved call", "승인된 호출"), "comp", sub_mono=False)
    journal = d.store(290, 346, 130, 48, t("Effect journal", "효과 저널"), t("tool state", "도구 상태"))
    audit = d.store(676, 160, 168, 56, t("Audit sink", "감사 sink"), t("run · operation · release", "run · operation · release"))
    provider = d.node(676, 262, 168, 56, t("Providers", "모델 · 도구 제공자"), t("external", "외부 시스템"), "ext", sub_mono=False)

    d.edge([appmod.pt("b", 36), runtime.pt("t", 36)], "flow", label=t("configure", "구성"), lx=appmod.cx + 46, ly=114, anchor="start", mono=False)
    d.edge([runtime.pt("b"), context.pt("t")], "flow", label=t("opens run", "run 열기"), lx=runtime.cx + 10, ly=244, anchor="start", mono=False)
    trunk = 200
    d.edge([context.pt("r"), kernel.pt("l")], "flow", label="ctx.model · call", lx=168, ly=306, anchor="start", mono=True)
    d.edge([context.pt("r"), (trunk, context.cy), (trunk, verifiers.cy), verifiers.pt("l")], "data")
    d.label(trunk + 10, verifiers.cy - 8, "ctx.release", "start", True, "accent")
    d.edge([kernel.pt("r"), adapter.pt("l")], "flow", label="permit", mono=True)
    d.edge([verifiers.pt("r"), gate.pt("l")], "data", label=t("receipts", "receipt"), mono=False)
    d.edge([gate.pt("t"), deliver.pt("b")], "data", label=t("decision", "판정"), lx=gate.cx + 10, ly=142, anchor="start", mono=False)
    d.edge([adapter.pt("r"), provider.pt("l")], "flow", label=t("call", "호출"), mono=False)
    d.edge([kernel.pt("b"), journal.pt("t")], "rec", label=t("intent · state", "의도 · 상태"), lx=kernel.cx + 10, ly=337, anchor="start", mono=False)
    d.edge([(640, audit.cy), audit.pt("l")], "rec")
    d.legend(40, 430, [("flow", t("managed call", "관리되는 호출")), ("data", t("candidate · decision", "후보 · 판정")), ("rec", t("record", "기록"))])
    return d


@diagram
def first_run(lang):
    t = pick(lang)
    d = Diagram("dg-first-run", 860, 540,
                t("One run, end to end", "run 한 번의 흐름"),
                t("The application calls the agent. The agent calls the model through the Context. The mediation kernel authorizes the route and dispatches the adapter. The agent submits the candidate to the release gate and the application receives the ReleaseResult.",
                  "애플리케이션이 에이전트를 호출합니다. 에이전트는 Context로 모델을 호출하고, 중재 커널이 경로를 승인한 뒤 어댑터를 실행합니다. 에이전트가 후보를 송출 게이트에 제출하면 애플리케이션이 ReleaseResult를 받습니다."),
                lang, min_width=780)
    lanes = [("app", t("Application", "애플리케이션"), "app.arun", "app"),
             ("agent", t("Agent", "에이전트"), "answer", "comp"),
             ("ctx", "Context", "ctx", "comp"),
             ("kernel", t("Mediation kernel", "중재 커널"), t("authorize", "승인"), "core"),
             ("adapter", t("Adapter", "어댑터"), "local", "comp"),
             ("gate", t("Release gate", "송출 게이트"), t("decide", "판정"), "gate")]
    s = Sequence(d, lanes, 10, 140, top=14, head_h=48, head_w=124)
    y = 108
    s.activate("app", y - 16, 470)
    s.activate("agent", y - 6, 458)
    s.msg("app", "agent", y, 'arun("answer")')
    y += 46
    s.activate("ctx", y - 12, y + 110)
    s.msg("agent", "ctx", y, 'ctx.model("local", …)')
    y += 38
    s.activate("kernel", y - 12, y + 62, core=True)
    s.msg("ctx", "kernel", y, t("authorize route", "경로 승인"), mono=False)
    y += 34
    s.activate("adapter", y - 12, y + 14)
    s.msg("kernel", "adapter", y, t("dispatch · permit", "dispatch · permit"), mono=False)
    y += 28
    s.msg("adapter", "kernel", y, t("response", "응답"), "reply", mono=False)
    y += 28
    s.msg("kernel", "ctx", y, t("candidate", "후보"), "reply", mono=False)
    y += 28
    s.msg("ctx", "agent", y, t("candidate", "후보"), "reply", mono=False)
    y += 46
    s.activate("ctx", y - 12, y + 62)
    s.msg("agent", "ctx", y, "ctx.release(candidate)")
    y += 34
    s.activate("gate", y - 12, y + 14, core=True)
    s.msg("ctx", "gate", y, t("evaluate", "평가"), mono=False)
    y += 28
    s.msg("gate", "ctx", y, t("decision", "판정"), "reply", mono=False)
    y += 28
    s.msg("ctx", "agent", y, "ReleaseResult", "reply")
    y += 38
    s.msg("agent", "app", y, "ReleaseResult", "reply")
    d.text(s.x("app") - 60, y + 34, t("RELEASE → deliver result.value", "RELEASE → result.value 전달"), "dg-l ok", "start", True)
    return d


@diagram
def scope_decision(lang):
    t = pick(lang)
    d = Diagram("dg-scope", 700, 226,
                t("Call-scope decision", "호출 범위 판정"),
                t("A route listed in the agent's calls is authorized and its adapter runs. A route outside calls raises MediationDenied before the adapter is called.",
                  "agent의 calls에 있는 경로는 승인되어 어댑터가 실행됩니다. calls 밖의 경로는 어댑터를 호출하기 전에 MediationDenied가 발생합니다."),
                lang, min_width=620)
    start = d.node(20, 40, 150, 48, "ctx.model(route)", t("inside the agent", "agent 안"), "app", mono=True, sub_mono=False)
    q = d.decision(290, 64, 160, 88, t("in calls?", "calls에 있는가?"))
    permit = d.node(430, 40, 110, 48, "Permit", t("single use", "일회용"), "core", sub_mono=False)
    adapter = d.node(580, 40, 100, 48, t("Adapter", "어댑터"), "local", "comp")
    denied = d.term(195, 152, 190, 48, "MediationDenied", "bad", sub=t("adapter not called", "어댑터 호출 안 됨"))
    d.edge([start.pt("r"), q.pt("l")], "flow")
    d.edge([q.pt("r"), permit.pt("l")], "ok", label="local", mono=True, tone="ok")
    d.edge([permit.pt("r"), adapter.pt("l")], "ok")
    d.edge([q.pt("b"), denied.pt("t")], "deny", label="backup", lx=q.cx + 10, ly=134, anchor="start", mono=True, tone="bad")
    return d


@diagram
def release_decision(lang):
    t = pick(lang)
    d = Diagram("dg-release-decision", 700, 226,
                t("Release decision", "송출 판정"),
                t("The required check answer.present evaluates the candidate. PASS releases the value to the application. FAIL blocks it and withholds the value.",
                  "필수 검사 answer.present가 후보를 평가합니다. PASS이면 값이 애플리케이션으로 송출되고, FAIL이면 차단되어 값이 보류됩니다."),
                lang, min_width=620)
    start = d.node(20, 40, 150, 48, "ctx.release", t("candidate", "후보"), "app", mono=True, sub_mono=False)
    q = d.decision(305, 64, 190, 88, "answer.present")
    ok = d.term(450, 40, 150, 48, "release", "ok", sub="result.value")
    bad = d.term(215, 152, 180, 48, "block", "bad", sub=t("value withheld · reason", "값 보류 · reason"))
    d.edge([start.pt("r"), q.pt("l")], "flow")
    d.edge([q.pt("r"), ok.pt("l")], "ok", label="PASS", mono=True, tone="ok")
    d.edge([q.pt("b"), bad.pt("t")], "deny", label="FAIL", lx=q.cx + 10, ly=134, anchor="start", mono=True, tone="bad")
    return d


def _stages(d, x, y, w, items, pitch=64):
    """Vertical stack of check stages; each shows the reason it can raise."""
    boxes = []
    for index, (title, reasons, kind) in enumerate(items):
        yy = y + index * pitch
        box = d.node(x, yy, w, 46, title, kind=kind, align="l")
        top = yy + (27 if len(reasons) == 1 else 20)
        for line, reason in enumerate(reasons):
            d.text(x + w - 14, top + 14 * line, reason, "dg-l bad", "end", True)
        boxes.append(box)
    return boxes


@diagram
def mediation(lang):
    t = pick(lang)
    d = Diagram("dg-mediation", 860, 488,
                t("Authorization and dispatch", "승인과 dispatch"),
                t("authorize checks the route, the configured rules and the run, then issues a single-use permit. Dispatch consumes the permit, checks expiry, binding and payload digest, runs execution guards and calls the adapter. A failed check raises MediationDenied and the adapter is not called.",
                  "authorize는 경로, 설정된 규칙과 run을 확인한 뒤 일회용 permit을 발급합니다. dispatch는 permit을 소비하고 만료, 바인딩, payload digest를 확인하고 실행 가드를 거쳐 어댑터를 호출합니다. 확인에 실패하면 MediationDenied가 발생하고 어댑터는 호출되지 않습니다."),
                lang, min_width=780)
    d.region(16, 16, 388, 372, "AUTHORIZE", "trust", tag="kernel.authorize")
    d.region(456, 16, 388, 372, "DISPATCH", "trust", tag="kernel.execute")
    op = d.node(40, 46, 340, 46, "Operation", t("route · principal · run · payload digest", "경로 · principal · run · payload digest"), "app", sub_mono=False)
    lbox = _stages(d, 40, 112, 340, [
        (t("Route has an adapter", "경로에 어댑터가 있음"), ["unregistered_operation"], "comp"),
        (t("Configured rules allow", "설정된 규칙이 허용"), [t("rule reason", "규칙의 reason")], "comp"),
        (t("Run is open", "run이 열려 있음"), ["run_not_open"], "comp"),
        (t("Issue permit", "permit 발급"), ["permit_capacity_exceeded"], "gate")], pitch=62)
    rbox = _stages(d, 480, 46, 340, [
        (t("Consume permit", "permit 소비"), ["permit_unknown_or_consumed"], "comp"),
        (t("Permit still valid", "permit이 유효함"), ["permit_expired", "binding_changed"], "comp"),
        (t("Payload digest matches", "payload digest 일치"), ["payload_mismatch"], "comp"),
        (t("Execution guards pass", "실행 가드 통과"), ["execution_guard_failed"], "comp")], pitch=62)
    adapter = d.node(480, 322, 340, 46, t("Adapter", "어댑터"), t("receives the approved call", "승인된 호출을 받음"), "ok", sub_mono=False)
    d.edge([op.pt("b"), lbox[0].pt("t")], "flow")
    for column in (lbox, rbox):
        for a, b in zip(column, column[1:]):
            d.edge([a.pt("b"), b.pt("t")], "flow")
    d.edge([rbox[-1].pt("b"), adapter.pt("t")], "ok")
    d.edge([lbox[-1].pt("r"), (430, lbox[-1].cy), (430, rbox[0].cy), rbox[0].pt("l")], "data")
    d.label(430, 232, "permit", "middle", True, "accent")
    denied = d.term(300, 420, 260, 46, "MediationDenied", "bad", sub=t("the adapter is not called", "어댑터는 호출되지 않음"))
    d.edge([(210, 388), (210, 443), (300, 443)], "deny")
    d.edge([(650, 388), (650, 443), (560, 443)], "deny")
    d.label(202, 412, t("any failed check", "확인 실패"), "end", False, "bad")
    return d


@diagram
def verification(lang):
    t = pick(lang)
    d = Diagram("dg-verification", 860, 330,
                t("From evidence to a release decision", "근거에서 송출 판정까지"),
                t("A verifier evaluates a candidate snapshot and evidence snapshots for one dimension and returns a verdict. The runtime records a receipt bound to the candidate and its context. The release gate applies the active policy to the receipts and returns release, revise, abstain, block or human_review.",
                  "검증기는 후보 snapshot과 근거 snapshot을 한 차원에서 평가해 판정을 냅니다. 런타임은 후보와 맥락에 묶인 receipt를 기록하고, 송출 게이트가 활성 정책을 receipt에 적용해 release, revise, abstain, block, human_review 중 하나를 냅니다."),
                lang, min_width=780)
    cand = d.node(16, 70, 112, 46, t("Candidate", "후보"), "Snapshot", "app", sub_mono=True)
    evid = d.node(16, 150, 112, 46, t("Evidence", "근거"), "Snapshot[]", "app", sub_mono=True)
    ver = d.node(184, 110, 124, 48, t("Verifier", "검증기"), t("one dimension", "한 차원"), "comp", sub_mono=False)
    rec = d.node(364, 110, 124, 48, "Receipt", t("signed verdict", "서명된 판정"), "comp", sub_mono=False)
    gate = d.node(544, 110, 124, 48, t("Release gate", "송출 게이트"), t("applies policy", "정책 적용"), "gate", sub_mono=False)
    pol = d.node(528, 28, 156, 46, t("Active policy", "활성 정책"), t("required dimensions", "필수 차원"), "app", sub_mono=False)
    d.edge([cand.pt("r"), (156, cand.cy), (156, ver.cy - 8), ver.pt("l", -8)], "flow")
    d.edge([evid.pt("r"), (156, evid.cy), (156, ver.cy + 8), ver.pt("l", 8)], "flow")
    d.edge([ver.pt("r"), rec.pt("l")], "data", label=t("verdict", "판정"), mono=False)
    d.edge([rec.pt("r"), gate.pt("l")], "data", label=t("receipts", "receipt"), mono=False)
    d.edge([pol.pt("b", 0), gate.pt("t")], "flow")
    outs = [("release", "ok"), ("revise", "info"), ("abstain", "warn"), ("human_review", "warn"), ("block", "bad")]
    bus = 706
    boxes = [d.term(736, 40 + index * 52, 108, 36, name, tone) for index, (name, tone) in enumerate(outs)]
    d.edge([gate.pt("r"), (bus, gate.cy)], "flow", end=False)
    d.edge([(bus, boxes[0].cy), (bus, boxes[-1].cy)], "flow", end=False, radius=0)
    for box, (name, tone) in zip(boxes, outs):
        kind = {"ok": "ok", "info": "data", "warn": "warn", "bad": "deny"}[tone]
        d.edge([(bus, box.cy), box.pt("l")], kind)
    d.caption(16, 250, t("VERDICTS", "판정 값"))
    x = 16
    for name, tone in [("PASS", "ok"), ("FAIL", "bad"), ("UNKNOWN", "warn"), ("NOT_APPLICABLE", "quiet")]:
        w = tw(name, 11.5, True) + 22
        d.add("node", f'<rect x="{x}" y="262" width="{w:.1f}" height="26" rx="13" class="dg-node {tone}"/>')
        d.text(x + w / 2, 279, name, "dg-l ink", "middle", True)
        x += w + 10
    return d


@diagram
def effect_states(lang):
    t = pick(lang)
    d = Diagram("dg-effect-states", 860, 352,
                t("Effect journal states", "효과 저널 상태"),
                t("A journaled tool call moves from intent_recorded to authorized to dispatched. A dispatched effect ends as confirmed or failed, or stays unknown. An unknown effect is resolved to confirmed, failed or human_review. A failed or unknown effect can return to authorized through ctx.retry. Records that never reached dispatch can be abandoned.",
                  "저널을 쓰는 도구 호출은 intent_recorded, authorized, dispatched 순서로 진행합니다. dispatched 효과는 confirmed 또는 failed로 끝나거나 unknown으로 남습니다. unknown 효과는 confirmed, failed, human_review로 해소합니다. failed 또는 unknown 효과는 ctx.retry로 authorized에 돌아갈 수 있습니다. dispatch된 적 없는 기록은 abandoned가 될 수 있습니다."),
                lang, min_width=780)
    d.add("region", '<path d="M356 12V340" class="dg-div"/>')
    d.caption(346, 28, t("NOT EXECUTED", "실행 전"), "end")
    d.caption(366, 28, t("MAY HAVE EXECUTED", "실행됐을 수 있음"))
    intent = d.term(16, 150, 144, 40, "intent_recorded", "quiet")
    auth = d.term(200, 150, 124, 40, "authorized", "info")
    disp = d.term(388, 150, 124, 40, "dispatched", "info")
    conf = d.term(572, 150, 108, 40, "confirmed", "ok")
    fail = d.term(388, 44, 124, 40, "failed", "bad")
    unk = d.term(388, 256, 124, 40, "unknown", "warn")
    hum = d.term(734, 256, 114, 40, "human_review", "warn")
    aband = d.term(16, 44, 130, 40, "abandoned", "quiet")
    d.edge([intent.pt("r"), auth.pt("l")], "flow")
    d.edge([auth.pt("r"), disp.pt("l")], "flow")
    d.edge([disp.pt("r"), conf.pt("l")], "ok")
    d.edge([disp.pt("t"), fail.pt("b")], "deny")
    d.edge([disp.pt("b"), unk.pt("t")], "warn", label=t("timeout · lost response", "timeout · 응답 유실"), lx=disp.cx + 10, ly=230, anchor="start", mono=False)
    bus = 706
    d.edge([unk.pt("r"), (bus, unk.cy)], "flow", end=False)
    d.edge([(bus, unk.cy), (bus, fail.cy), fail.pt("r")], "flow")
    d.edge([(conf.cx, unk.cy), conf.pt("b")], "flow")
    d.edge([(bus, unk.cy), hum.pt("l")], "flow")
    d.label(unk.r + 10, unk.cy + 18, "resolve_effect", "start", True)
    d.edge([fail.pt("l"), (auth.cx + 18, fail.cy), (auth.cx + 18, auth.y)], "data", label="ctx.retry", lx=(auth.cx + 18 + 388) / 2, ly=fail.cy - 7, mono=True, tone="accent")
    d.edge([unk.pt("l"), (auth.cx, unk.cy), (auth.cx, auth.b)], "data", label="ctx.retry", lx=(auth.cx + 388) / 2, ly=unk.cy - 7, mono=True, tone="accent")
    d.edge([(auth.cx - 18, auth.y), (auth.cx - 18, aband.cy), aband.pt("r")], "rec")
    d.edge([(intent.cx - 7, intent.y), (intent.cx - 7, aband.b)], "rec")
    d.label(intent.cx + 4, 118, t("never dispatched", "dispatch된 적 없음"), "start", False)
    d.legend(16, 330, [("flow", t("progress", "진행")), ("data", t("retry", "재시도")), ("rec", t("recovery", "복구"))])
    return d


@diagram
def run_lifecycle(lang):
    t = pick(lang)
    d = Diagram("dg-run-lifecycle", 860, 256,
                t("Run lifecycle and audit events", "run 수명주기와 감사 이벤트"),
                t("The application opens a run with a principal. Managed operations and the release decision happen inside the run and emit audit events. The run closes with run.completed or run.failed. The application delivers a released value after the run.",
                  "애플리케이션이 principal로 run을 엽니다. 관리되는 작업과 송출 판정은 run 안에서 일어나며 감사 이벤트를 남깁니다. run은 run.completed 또는 run.failed로 닫히고, 애플리케이션은 run 이후에 송출된 값을 전달합니다."),
                lang, min_width=780)
    d.region(8, 16, 724, 100, "RUN", "trust")
    nodes = [("start", t("Open run", "run 열기"), "runtime.run(id)", "comp", 20),
             ("ops", t("Managed operations", "관리되는 작업"), "ctx.model · ctx.call", "core", 200),
             ("release", t("Release", "송출 판정"), "ctx.release", "gate", 380),
             ("close", t("Close run", "run 닫기"), "async with", "comp", 560)]
    boxes = {}
    for key, title, sub, kind, x in nodes:
        boxes[key] = d.node(x, 44, 160, 56, title, sub, kind, sub_mono=True)
    deliver = d.node(750, 44, 94, 56, t("Deliver", "전달"), t("your code", "내 코드"), "app", sub_mono=False)
    order = ["start", "ops", "release", "close"]
    for a, b in zip(order, order[1:]):
        d.edge([boxes[a].pt("r"), boxes[b].pt("l")], "flow")
    d.edge([boxes["close"].pt("r"), deliver.pt("l")], "ok")
    d.add("region", '<rect x="8" y="148" width="844" height="88" rx="10" class="dg-region flat" style="stroke-dasharray:none"/>')
    d.caption(24, 166, t("AUDIT TRACE", "감사 추적"))
    events = [("start", ["run.started"]),
              ("ops", ["operation.authorized", "operation.completed"]),
              ("release", ["verification.completed", "release.decided"]),
              ("close", ["run.completed", "run.failed"])]
    for key, names in events:
        x = boxes[key].cx
        d.edge([(x, boxes[key].b), (x, 148)], "rec")
        for line, name in enumerate(names):
            d.text(x, 194 + 15 * line, name, "dg-l", "middle", True)
    return d


@diagram
def trust_boundary(lang):
    t = pick(lang)
    d = Diagram("dg-trust-boundary", 860, 392,
                t("Enforcement boundary", "강제 적용 경계"),
                t("Calls sent through the Context or a configured bridge pass the mediation kernel before an adapter reaches a provider. Candidates submitted to the release gate are checked before delivery. Direct SDK, HTTP and delivery paths bypass Motif and remain the application's responsibility.",
                  "Context나 설정된 bridge를 거친 호출은 어댑터가 제공자에 닿기 전에 중재 커널을 통과합니다. 송출 게이트에 제출한 후보는 전달 전에 검사됩니다. SDK나 HTTP를 직접 호출하거나 직접 전달하는 경로는 Motif를 거치지 않으며 애플리케이션의 책임입니다."),
                lang, min_width=780)
    d.region(8, 62, 172, 270, t("APPLICATION", "애플리케이션"), "group")
    d.region(204, 62, 384, 270, t("MOTIF ENFORCES", "MOTIF가 강제"), "trust")
    d.region(628, 62, 224, 270, t("OUTSIDE", "외부"), "ext")
    agent = d.node(24, 120, 140, 156, t("Agent code", "에이전트 코드"), t("credentials · network", "자격 증명 · 네트워크"), "app", sub_mono=False)
    r1, r2 = 130, 270
    gate = d.node(316, r1 - 24, 136, 48, t("Release gate", "송출 게이트"), "ctx.release", "gate", sub_mono=True)
    users = d.node(660, r1 - 24, 160, 48, t("Users · services", "사용자 · 서비스"), t("receive the delivery", "전달 대상"), "ext", sub_mono=False)
    ctx = d.node(220, r2 - 24, 110, 48, "Context", t("or bridge", "또는 bridge"), "comp", sub_mono=False)
    kernel = d.node(348, r2 - 24, 114, 48, t("Kernel", "커널"), t("mediation", "중재"), "core", sub_mono=False)
    adapter = d.node(480, r2 - 24, 90, 48, t("Adapter", "어댑터"), None, "comp")
    provider = d.node(660, r2 - 24, 160, 48, t("Providers", "제공자"), t("models · tools · APIs", "모델 · 도구 · API"), "ext", sub_mono=False)
    d.edge([agent.pt("r", r1 - agent.cy), gate.pt("l")], "data", label=t("candidate", "후보"), mono=False, lx=264, ly=r1 - 8)
    d.edge([gate.pt("r"), users.pt("l")], "ok", label=t("released", "송출됨"), mono=False, lx=556, ly=r1 - 8, tone="ok")
    d.edge([agent.pt("r", r2 - agent.cy), ctx.pt("l")], "flow")
    d.edge([ctx.pt("r"), kernel.pt("l")], "flow")
    d.edge([kernel.pt("r"), adapter.pt("l")], "flow")
    d.edge([adapter.pt("r"), provider.pt("l")], "flow", label=t("approved", "승인됨"), mono=False, lx=620, ly=r2 - 8)
    d.edge([agent.pt("t", 20), (agent.cx + 20, 36), (users.cx, 36), users.pt("t")], "deny", label=t("direct delivery · not gated", "직접 전달 · 게이트 우회"), mono=False, lx=470, ly=30, tone="bad")
    d.edge([agent.pt("b", 20), (agent.cx + 20, 356), (provider.cx, 356), provider.pt("b")], "deny", label=t("direct SDK · HTTP · not mediated", "SDK · HTTP 직접 호출 · 중재 안 됨"), mono=False, lx=470, ly=350, tone="bad")
    d.legend(24, 382, [("flow", t("managed call", "관리되는 호출")), ("data", t("candidate", "후보")), ("deny", t("unmanaged path", "관리 밖 경로"))])
    return d


@diagram
def audit_flow(lang):
    t = pick(lang)
    d = Diagram("dg-audit-flow", 860, 292,
                t("Audit and trace data flow", "감사와 추적 데이터 흐름"),
                t("The runtime writes audit events through a sink to audit.jsonl. Tracing exports spans to spans.jsonl. The trace command reads both files. A required audit write that fails stops a managed call or withholds a release with audit_unavailable.",
                  "런타임이 sink로 감사 이벤트를 audit.jsonl에 씁니다. 추적은 span을 spans.jsonl로 내보냅니다. trace 명령이 두 파일을 읽습니다. 필수 감사 쓰기가 실패하면 관리되는 호출이 중단되거나 audit_unavailable로 송출이 보류됩니다."),
                lang, min_width=780)
    rt = d.node(16, 64, 184, 52, "Runtime", t("run · operation · release", "run · operation · release"), "core", sub_mono=False)
    tr = d.node(16, 160, 184, 52, "@observe · OtelBridge", t("spans", "span"), "comp", sub_mono=False, mono=True)
    sink = d.node(250, 64, 176, 52, "JsonlAuditSink", t("events", "이벤트"), "comp", mono=True, sub_mono=False)
    prov = d.node(250, 160, 176, 52, "span_file_provider", t("spans", "span"), "comp", mono=True, sub_mono=False)
    aj = d.store(476, 60, 140, 60, "audit.jsonl", "JSON Lines")
    sj = d.store(476, 156, 140, 60, "spans.jsonl", "JSON Lines")
    cli = d.node(664, 106, 180, 60, "motif-agent trace", "--audit · --spans", "gate", mono=True, sub_mono=True)
    d.edge([rt.pt("r"), sink.pt("l")], "flow", label=t("events", "이벤트"), mono=False)
    d.edge([tr.pt("r"), prov.pt("l")], "flow", label=t("spans", "span"), mono=False)
    d.edge([sink.pt("r"), aj.pt("l")], "flow")
    d.edge([prov.pt("r"), sj.pt("l")], "flow")
    d.edge([aj.pt("r"), (640, aj.cy), (640, cli.cy - 12), cli.pt("l", -12)], "data")
    d.edge([sj.pt("r"), (640, sj.cy), (640, cli.cy + 12), cli.pt("l", 12)], "data")
    d.edge([sink.pt("t"), (sink.cx, 40), (rt.cx, 40), rt.pt("t")], "deny", label="audit_unavailable", lx=(sink.cx + rt.cx) / 2 + 10, ly=34, mono=True, tone="bad")
    d.text(cli.cx, 196, t("run tree", "run 트리"), "dg-s", "middle")
    d.edge([cli.pt("b"), (cli.cx, 182)], "data")
    for x, label in [(16, t("PRODUCE", "생성")), (250, t("WRITE", "기록")), (476, t("STORE", "저장")), (664, t("INSPECT", "조회"))]:
        d.caption(x, 244, label)
    d.legend(16, 272, [("flow", t("write", "기록")), ("data", t("read", "조회")), ("deny", t("fail-closed", "fail-closed"))])
    return d


@diagram
def production(lang):
    t = pick(lang)
    d = Diagram("dg-production", 860, 448,
                t("Assemble a SECURE app", "SECURE 앱 구성"),
                t("An offline issuer signs a policy bundle. The service verifies it into a PolicyHolder and builds the app with the principal directory, receipt keys, an audit sink and an effect journal. Each request carries an authenticated PrincipalContext. The app writes audit events and effect state to persistent storage.",
                  "오프라인 발급자가 정책 번들에 서명합니다. 서비스는 번들을 검증해 PolicyHolder로 만들고, principal 디렉터리, receipt 키, 감사 sink, 효과 저널과 함께 앱을 구성합니다. 각 요청은 인증된 PrincipalContext를 전달하고, 앱은 감사 이벤트와 효과 상태를 영구 저장소에 기록합니다."),
                lang, min_width=780)
    d.region(8, 16, 180, 300, t("POLICY ISSUER", "정책 발급자"), "group", tag="offline")
    d.region(262, 16, 390, 384, t("YOUR SERVICE", "애플리케이션 서비스"), "group")
    d.region(704, 16, 148, 300, t("STORAGE", "저장소"), "ext")
    key = d.node(24, 52, 148, 48, t("Policy private key", "정책 개인 키"), "Ed25519", "app", sub_mono=True)
    sign = d.node(24, 140, 148, 48, "sign_policy", "version=1", "comp", mono=True, sub_mono=True)
    bundle = d.node(24, 228, 148, 48, t("Signed bundle", "서명된 번들"), "bytes", "quiet", sub_mono=True)
    holder = d.node(282, 52, 168, 52, "PolicyHolder", "load_policy(…)", "gate", mono=True, sub_mono=True)
    directory = d.node(282, 136, 168, 52, "PrincipalDirectory", t("tenant grants", "tenant 권한"), "comp", mono=True, sub_mono=False)
    keys = d.node(282, 220, 168, 52, "SigningKeys", t("receipt signer · verifier", "receipt 서명 · 검증"), "comp", mono=True, sub_mono=False)
    app = d.node(496, 52, 136, 220, "App.secure", "build_app", "core", mono=True, sub_mono=True)
    req = d.node(496, 316, 136, 48, t("Request", "요청"), t("authenticated", "인증됨"), "app", sub_mono=False)
    audit = d.store(716, 70, 128, 64, "AuditSink", "audit.jsonl")
    journal = d.store(716, 184, 128, 64, "EffectJournal", "effects.journal")
    d.edge([key.pt("b"), sign.pt("t")], "flow")
    d.edge([sign.pt("b"), bundle.pt("t")], "flow")
    d.edge([bundle.pt("r"), (230, bundle.cy), (230, holder.cy), holder.pt("l")], "data")
    d.label(230, 196, t("bundle · key", "번들 · 키"), "middle", False, "accent")
    for src in (holder, directory, keys):
        d.edge([src.pt("r"), (app.x, src.cy)], "flow")
    d.edge([req.pt("t"), app.pt("b")], "data", label="PrincipalContext", lx=req.cx + 10, ly=300, anchor="start", mono=True, tone="accent")
    d.edge([app.pt("r", audit.cy - app.cy), audit.pt("l")], "rec", label=t("events", "이벤트"), mono=False, lx=678, ly=audit.cy - 6)
    d.edge([app.pt("r", journal.cy - app.cy), journal.pt("l")], "rec", label=t("effect state", "효과 상태"), mono=False, lx=678, ly=journal.cy - 6)
    d.legend(24, 424, [("flow", t("configures", "구성")), ("data", t("signed policy · identity", "서명된 정책 · 신원")), ("rec", t("records", "기록"))])
    return d


@diagram
def config_objects(lang):
    t = pick(lang)
    d = Diagram("dg-config-objects", 860, 420,
                t("What an App is built from", "App을 이루는 구성 요소"),
                t("Decorators declare models, tools, checks and agents. App.secure takes a policy holder, a principal directory, signing keys, an audit sink and an effect journal. The app builds one Runtime from them.",
                  "데코레이터가 모델, 도구, 검사, 에이전트를 선언합니다. App.secure는 정책 holder, principal 디렉터리, 서명 키, 감사 sink, 효과 저널을 받습니다. App은 이들로 Runtime 하나를 만듭니다."),
                lang, min_width=780)
    d.caption(16, 30, t("DECLARE", "선언"))
    d.caption(640, 30, t("CONFIGURE · App.secure(…)", "구성 · App.secure(…)"))
    d.region(318, 44, 216, 352, "App", "trust")
    decl = [("app.model", t("model function", "모델 함수")), ("@app.tool", t("effectful tool", "효과가 있는 도구")),
            ("@app.check", t("verifier · dimension", "검증기 · 차원")), ("@app.agent", "calls · requires")]
    left = []
    for index, (name, sub) in enumerate(decl):
        left.append(d.node(16, 56 + index * 78, 200, 52, name, sub, "comp", mono=True, sub_mono=False))
    runtime = d.node(344, 190, 164, 64, "Runtime", t("built once, lazily", "한 번 생성"), "core", mono=True, sub_mono=False)
    cfg = [("policy", "PolicyHolder"), ("principals", "PrincipalDirectory"), ("keys", "SigningKeys"),
           ("audit", "AuditSink"), ("journal", "EffectJournal")]
    right = []
    for index, (param, obj) in enumerate(cfg):
        right.append(d.node(640, 56 + index * 64, 204, 48, obj, f"{param}=", "app", mono=True, sub_mono=True))
    for box in left:
        d.edge([box.pt("r"), (276, box.cy), (276, runtime.cy), runtime.pt("l")], "flow")
    for box in right:
        d.edge([box.pt("l"), (586, box.cy), (586, runtime.cy), runtime.pt("r")], "data")
    d.legend(16, 408, [("flow", t("declared on the app", "app에 선언")), ("data", t("passed to App.secure", "App.secure에 전달"))])
    return d


@diagram
def bridges(lang):
    t = pick(lang)
    d = Diagram("dg-bridges", 860, 330,
                t("Managed paths for SDK clients and frameworks", "SDK 클라이언트와 프레임워크의 관리 경로"),
                t("HTTP clients, the Anthropic SDK, LangChain models and MCP tools reach a provider through Motif wrappers that route every call through the mediation kernel and an adapter. A client used without a wrapper bypasses mediation.",
                  "HTTP 클라이언트, Anthropic SDK, LangChain 모델, MCP 도구는 Motif 래퍼를 거쳐 모든 호출이 중재 커널과 어댑터를 통해 제공자에 닿습니다. 래퍼 없이 쓰는 클라이언트는 중재를 거치지 않습니다."),
                lang, min_width=780)
    d.region(8, 16, 300, 252, t("WRAPPED IN A RUN", "run 안에서 래핑"), "group")
    items = [("HTTP", "app.http(name).client(ctx)"), ("Anthropic", "ctx.anthropic(…)"),
             ("LangChain", "MediatedChatModel"), ("MCP", t("managed tool route", "관리되는 도구 경로"))]
    boxes = []
    for index, (name, sub) in enumerate(items):
        boxes.append(d.node(24, 48 + index * 54, 268, 44, name, sub, "comp", align="l", sub_mono=index < 3))
    kernel = d.node(380, 120, 132, 60, t("Mediation kernel", "중재 커널"), t("route · scope · policy", "경로 · 범위 · 정책"), "core", sub_mono=False)
    adapter = d.node(580, 120, 100, 60, t("Adapter", "어댑터"), None, "comp")
    provider = d.node(716, 108, 128, 84, t("Provider origins", "제공자 origin"), "origins=[…]", "ext", sub_mono=True)
    bus = 336
    d.edge([(292, boxes[0].cy), (bus, boxes[0].cy)], "flow", end=False)
    for box in boxes[1:]:
        d.edge([box.pt("r"), (bus, box.cy)], "flow", end=False)
    d.edge([(bus, boxes[0].cy), (bus, boxes[-1].cy)], "flow", end=False, radius=0)
    d.edge([(bus, kernel.cy), kernel.pt("l")], "flow")
    d.edge([kernel.pt("r"), adapter.pt("l")], "flow", label="permit", mono=True, lx=546, ly=kernel.cy - 8)
    d.edge([adapter.pt("r"), provider.pt("l")], "flow")
    direct = d.node(24, 286, 268, 36, t("Client used directly", "래퍼 없이 직접 쓰는 클라이언트"), None, "app")
    d.edge([direct.pt("r"), (provider.cx, direct.cy), provider.pt("b")], "deny", label=t("not mediated", "중재 안 됨"), mono=False, tone="bad", lx=480, ly=direct.cy - 8)
    return d


@diagram
def readme_architecture(lang):
    t = pick(lang)
    d = Diagram("dg-readme", 900, 392,
                t("Motif runtime: every call is mediated, only passing results are released",
                  "Motif 런타임: 모든 호출을 중재하고, 통과한 결과만 송출"),
                t("Agent calls pass the mediation kernel and its permit before an adapter reaches a provider. A denied call raises MediationDenied. Candidates are verified into receipts and the release gate releases or blocks them. The audit trail and effect journal record both paths.",
                  "에이전트 호출은 어댑터가 제공자에 닿기 전에 중재 커널과 permit을 통과하고, 거부된 호출은 MediationDenied가 됩니다. 후보 결과는 검증되어 receipt가 되고 송출 게이트가 송출하거나 차단합니다. 감사 추적과 효과 저널이 두 경로를 기록합니다."),
                lang, min_width=760)
    d.region(176, 32, 556, 332, "MOTIF RUNTIME", "trust")
    agent = d.node(16, 96, 132, 196, t("Agent code", "에이전트 코드"), t("your Python", "내 Python"), "app", sub_mono=False)
    r1, r2 = 124, 244
    kernel = d.node(200, r1 - 26, 140, 52, t("Mediation kernel", "중재 커널"), t("permit per call", "호출마다 permit"), "core", sub_mono=False)
    adapter = d.node(416, r1 - 26, 100, 52, t("Adapter", "어댑터"), None, "comp")
    denied = d.term(200, 172, 140, 28, "MediationDenied", "bad")
    ver = d.node(356, r2 - 26, 96, 52, t("Verifiers", "검증기"), None, "comp")
    rec = d.node(484, r2 - 26, 84, 52, "Receipt", None, "comp")
    gate = d.node(600, r2 - 26, 112, 52, t("Release gate", "송출 게이트"), None, "gate")
    block = d.term(600, 172, 112, 28, "block", "bad")
    band = d.node(200, 300, 512, 38, t("Audit trail · Effect journal", "감사 추적 · 효과 저널"), None, "store")
    prov = d.node(776, r1 - 26, 108, 52, t("Providers", "제공자"), t("models · tools", "모델 · 도구"), "ext", sub_mono=False)
    app = d.node(776, r2 - 26, 108, 52, t("Your app", "애플리케이션"), t("delivers", "전달"), "app", sub_mono=False)
    d.edge([agent.pt("r", r1 - agent.cy), kernel.pt("l")], "flow", label=t("call", "호출"), mono=False, lx=164, ly=r1 - 8)
    d.edge([kernel.pt("r"), adapter.pt("l")], "flow", label="permit", mono=True)
    d.edge([adapter.pt("r"), prov.pt("l")], "flow")
    d.edge([(kernel.cx, kernel.b), (kernel.cx, denied.y)], "deny")
    d.edge([agent.pt("r", r2 - agent.cy), ver.pt("l")], "data", label=t("candidate", "후보"), mono=False, lx=214, ly=r2 - 8)
    d.edge([ver.pt("r"), rec.pt("l")], "data")
    d.edge([rec.pt("r"), gate.pt("l")], "data")
    d.edge([gate.pt("t"), block.pt("b")], "deny")
    d.edge([gate.pt("r"), app.pt("l")], "ok", label="release", mono=True, tone="ok")
    for source in (denied, rec, gate):
        d.edge([source.pt("b") if source is not denied else (denied.cx, denied.b), (source.cx, band.y)], "rec")
    d.caption(200, 88, t("MEDIATE EVERY CALL", "모든 호출을 중재"), ink=True)
    d.caption(356, 210, t("RELEASE WHAT PASSES", "통과한 결과만 송출"), ink=True)
    d.legend(16, 380, [("flow", t("managed call", "관리되는 호출")), ("data", t("candidate", "후보")), ("ok", t("released", "송출")), ("deny", t("withheld", "차단")), ("rec", t("recorded", "기록"))])
    return d


@diagram
def home_runtime(lang):
    t = pick(lang)
    d = Diagram("dg-home", 1090, 328,
                t("Mediated calls and controlled release", "호출 중재와 결과 송출"),
                t("The kernel evaluates an agent request before issuing a Permit for an adapter call. Journaled tool calls record intent before dispatch. Separately, the Release Gate checks required verification evidence for a proposed output. Each path emits audit events.",
                  "커널은 요청을 평가한 뒤 어댑터 호출용 Permit을 발급합니다. 저널을 사용하는 도구의 실행 의도는 호출 전에 기록됩니다. 송출 게이트는 후보 결과가 요구되는 검증 근거를 갖췄는지 평가합니다. 각 경로에서 감사 이벤트를 기록합니다."),
                lang, min_width=860)
    d.caption(24, 26, t("CALL MEDIATION", "호출 중재"), ink=True)
    y1, y2, h = 50, 266, 52
    cols = [(24, 170), (236, 190), (468, 150), (660, 190), (892, 150)]
    agent = d.node(cols[0][0], y1, cols[0][1], h, t("Agent request", "에이전트 요청"), kind="app")
    policy = d.node(cols[1][0], y1, cols[1][1], h, t("Policy evaluation", "정책 평가"), kind="core")
    with d.group("map-after-policy"):
        permit = d.node(cols[2][0], y1, cols[2][1], h, "Permit", kind="comp")
        execute = d.node(cols[3][0], y1, cols[3][1], h, t("Mediated execution", "중재 실행"), kind="comp")
    with d.group("map-state call-state"):
        state1 = d.term(cols[4][0], y1, cols[4][1], h, t("Authorized", "승인됨"), "quiet", mono=True, attrs=" data-runtime-call=\"\"")
    with d.group("map-after-policy"):
        journal = d.store(572, 122, 166, 44, t("Effect Journal", "효과 저널"))
        d.edge([(permit.cx, permit.b), (permit.cx, 144), (journal.x, 144)], "rec")
        d.edge([(journal.r, 144), (execute.cx, 144), (execute.cx, execute.b)], "rec")
    d.edge([agent.pt("r"), policy.pt("l")], "flow")
    with d.group("map-after-policy"):
        d.edge([policy.pt("r"), permit.pt("l")], "flow")
        d.edge([permit.pt("r"), execute.pt("l")], "flow")
        d.edge([execute.pt("r"), state1.pt("l")], "flow")
    with d.group("deny-edge"):
        d.edge([policy.pt("t", 40), (policy.cx + 40, 36), (state1.cx, 36), state1.pt("t")], "deny", label=t("no Permit", "Permit 없음"), lx=(policy.cx + 40 + state1.cx) / 2, ly=30, mono=False, tone="bad")
    with d.group("journal-label map-after-policy"):
        d.text(journal.r + 14, 148, t("tool effect state", "도구 효과 상태"), "dg-cap", "start")
    # audit trace band
    d.add("region", '<rect x="24" y="182" width="1018" height="40" rx="8" class="dg-region flat"/>')
    d.caption(40, 206, t("AUDIT TRACE", "감사 추적"), ink=True)
    d.text(176, 206, "operation.authorized  /  verification.completed  /  release.decided", "dg-l ink", "start", True, attrs=" data-runtime-event=\"\"")
    d.caption(24, 252, t("OUTPUT RELEASE", "결과 송출"), ink=True)
    cand = d.node(cols[0][0], y2, cols[0][1], h, t("Output candidate", "후보 결과"), kind="app")
    ver = d.node(cols[1][0], y2, cols[1][1], h, t("Verification", "검증"), kind="comp")
    rcpt = d.node(cols[2][0], y2, cols[2][1], h, "Receipt / PASS", kind="comp", mono=True, attrs=" data-runtime-receipt=\"\"")
    gate = d.node(cols[3][0], y2, cols[3][1], h, t("Release Gate", "송출 게이트"), kind="gate")
    with d.group("map-state release-state"):
        state2 = d.term(cols[4][0], y2, cols[4][1], h, t("Released", "송출됨"), "quiet", mono=True, attrs=" data-runtime-result=\"\"")
    d.edge([cand.pt("r"), ver.pt("l")], "data")
    d.edge([ver.pt("r"), rcpt.pt("l")], "data")
    d.edge([rcpt.pt("r"), gate.pt("l")], "data")
    d.edge([gate.pt("r"), state2.pt("l")], "flow")
    d.edge([(policy.cx, policy.b), (policy.cx, 182)], "rec")
    for box in (ver, rcpt, gate):
        d.edge([(box.cx, box.y), (box.cx, 222)], "rec", end=False)
    return d
