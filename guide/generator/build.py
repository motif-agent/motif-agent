import difflib
import html
import json
import os
import re

from pygments import lex
from pygments.lexers import BashLexer, PythonLexer, TOMLLexer
from pygments.token import STANDARD_TYPES

S = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(S, "..", ".."))
EXAMPLES = os.path.abspath(os.environ.get("MOTIF_EXAMPLES_DIR", os.path.join(REPO, "..", "examples", "examples")))
T = os.path.join(S, "tut")
OUT = json.load(open(os.path.join(S, "outputs.json"), encoding="utf-8"))
REPRO = open(os.path.join(S, "errs", "repro.txt"), encoding="utf-8").read()
LEXERS = {"python": PythonLexer, "bash": BashLexer, "toml": TOMLLexer}
E = html.escape


def css_class(tokentype):
    while tokentype not in STANDARD_TYPES:
        tokentype = tokentype.parent
    return STANDARD_TYPES[tokentype]


def highlight(code, lang):
    if lang not in LEXERS:
        return [E(line) for line in code.split("\n")]
    lines = [""]
    for tokentype, value in lex(code, LEXERS[lang](stripnl=False, ensurenl=False)):
        cls = css_class(tokentype)
        parts = value.split("\n")
        for index, part in enumerate(parts):
            if index:
                lines.append("")
            if part:
                lines[-1] += f'<span class="{cls}">{E(part)}</span>' if cls else E(part)
    return lines


def read(directory, name):
    return open(os.path.join(T, directory, name), encoding="utf-8").read().rstrip("\n")


def added_lines(previous, current):
    if previous is None:
        return set()
    a, b = previous.split("\n"), current.split("\n")
    found = set()
    for tag, _, _, j1, j2 in difflib.SequenceMatcher(None, a, b).get_opcodes():
        if tag in ("replace", "insert"):
            found.update(range(j1 + 1, j2 + 1))
    return found


def pre(code, lang, added=frozenset(), pane=None, wrap=False):
    rows = highlight(code, lang)
    body = "".join(
        f'<span class="ln{" add" if n in added else ""}" data-n="{n}">{row or " "}</span>'
        for n, row in enumerate(rows, start=1)
    )
    attrs = f' data-pane="{pane}"' if pane else ""
    return f'<pre class="code{" wrap" if wrap else ""}"{attrs}><code>{body}</code></pre>'


def snippet(code, lang, title=None):
    head = f'<div class="snip-head"><span>{E(title or lang)}</span><button class="copy ibtn" type="button" aria-label="복사" title="복사"><svg class="ico" viewBox="0 0 24 24" data-ico="copy"></svg></button></div>'
    return f'<div class="snip">{head}{pre(code, lang, wrap=lang == "text")}</div>'


def shell(command, output=None):
    text = command if output is None else command + "\n" + output
    return snippet(text, "bash" if output is None else "text", "터미널")


def output_text(entries):
    chunks = []
    for label, command, text in entries:
        chunks.append(f"# {label}\n$ {command}\n{text}")
    return "\n\n".join(chunks)


def find_lines(code, needle, count):
    for n, line in enumerate(code.split("\n"), start=1):
        if needle in line:
            return f"{n}-{n + count - 1}"
    raise ValueError(f"build.py: find_lines: {needle!r} not found")


def panel(files, outputs):
    tabs, panes = [], []
    for index, (name, lang, code, added) in enumerate(files):
        badge = ' <i class="new">새 파일</i>' if added == "new" else (f' <i class="chg">+{len(added)}</i>' if added else "")
        tabs.append(f'<button type="button" class="tab{" on" if index == 0 else ""}" data-tab="{E(name)}">{E(name)}{badge}</button>')
        panes.append(pre(code, lang, set() if added == "new" else added, pane=name))
    if outputs:
        tabs.append('<button type="button" class="tab" data-tab="출력">출력</button>')
        panes.append(pre(outputs, "text", pane="출력"))
    return (
        '<aside class="codepanel"><div class="tabs-row">' + "".join(tabs)
        + '<button class="copy ibtn" type="button" data-copy-active aria-label="복사" title="복사"><svg class="ico" viewBox="0 0 24 24" data-ico="copy"></svg></button></div>'
        + '<div class="panes">' + "".join(panes) + "</div></aside>"
    )


def step_list(steps, files):
    sources = {name: code for name, _, code, _ in files}
    items = []
    for step in steps:
        attrs = ""
        if "file" in step:
            attrs = f' data-file="{E(step["file"])}"'
            if "find" in step:
                attrs += f' data-lines="{find_lines(sources[step["file"]], step["find"], step.get("n", 1))}"'
        if "toc" in step:
            attrs += f' data-toc="{E(step["toc"])}"'
        items.append(f'<li class="step"{attrs}>{step["html"]}</li>')
    return '<ol class="steps">' + "".join(items) + "</ol>"


def o(key):
    return OUT[key]["text"]


def doc(badge_class, badge, title, lead, body):
    return f'<div class="doc"><div class="pagehead"><span class="badge b-{badge_class}">{badge}</span><h1>{title}</h1><p class="lead">{lead}</p></div>{body}</div>'


def guarantee(yes, no):
    return ('<div class="gbox"><div class="g yes"><b>보장하는 것</b><ul>' + "".join(f"<li>{x}</li>" for x in yes)
            + '</ul></div><div class="g no"><b>보장하지 않는 것</b><ul>' + "".join(f"<li>{x}</li>" for x in no) + "</ul></div></div>")


def table(head, rows):
    plain = lambda cell: len(re.sub("<[^>]+>", "", cell))
    if len(head) == 2 and len(rows) > 1 and sum(plain(r[1]) for r in rows) / len(rows) > 70:
        return '<dl class="deflist">' + "".join(f"<div><dt>{r[0]}</dt><dd>{r[1]}</dd></div>" for r in rows) + "</dl>"
    return ('<div class="tablewrap"><table><thead><tr>' + "".join(f"<th>{h}</th>" for h in head) + "</tr></thead><tbody>"
            + "".join("<tr>" + "".join(f"<td>{c}</td>" for c in row) + "</tr>" for row in rows) + "</tbody></table></div>")


def flow(items):
    return '<div class="flow">' + '<span class="arr">→</span>'.join(f'<div class="node"><b>{a}</b><span>{b}</span></div>' for a, b in items) + "</div>"


exec(open(os.path.join(S, "tutorial_parts.py"), encoding="utf-8").read())

C1 = doc("con", "개념", "C1. 전체 그림", "에이전트 코드는 평범한 Python입니다. 외부와 닿는 지점 세 곳(모델·조회 호출, 도구 호출, 답 내보내기)만 런타임을 지나고, 그 세 곳에 같은 정책과 검증이 걸립니다.",
    "<h2>호출 경로</h2><p>어느 방식으로 에이전트를 만들어도 관리 대상 호출은 같은 커널을 지납니다. 아래 모션은 그 흐름을 보여 줍니다.</p><div class='motion' data-scenes='1'></div>"
    + flow([("에이전트 함수", "일반 Python"), ("Context", "ctx.invoke · 도구 · ctx.release"), ("중재 커널", "규칙·권한·Permit·가드"), ("어댑터", "모델·검색·도구 구현")])
    + "<h2>송출 경로</h2>"
    + flow([("ctx.release(값)", "송출 후보"), ("검증기", "차원별 판정 → Receipt"), ("송출 게이트", "정책 대비 판정"), ("ReleaseResult", "release · block · abstain …")])
    + "<h2>한 실행에서 일어나는 일</h2><p>A8에서 만든 에이전트를 한 번 실행했을 때 기록된 감사 이벤트 순서입니다(<code>RecordedEvents</code>로 확인).</p>"
    + table(["순서", "이벤트", "뜻"], [
        ["1", "<code>run.started</code>", "실행이 열림"], ["2", "<code>block.started</code>", "블록 진입"],
        ["3", "<code>effect.transitioned</code> ×3", "도구 효과를 intent_recorded → authorized → dispatched 순으로 먼저 기록"],
        ["4", "<code>operation.authorized</code>", "커널 실행 가드 통과, 어댑터 호출 직전"],
        ["5", "<code>effect.transitioned</code>, <code>operation.completed</code>", "도구 결과 confirmed"],
        ["6", "<code>operation.authorized</code>, <code>operation.completed</code>", "모델 호출"],
        ["7", "<code>block.completed</code>", "블록 종료"], ["8", "<code>verification.completed</code>", "검증기 판정과 Receipt 발급"],
        ["9", "<code>release.decided</code>", "송출 판정"], ["10", "<code>run.completed</code>", "실행 종료"]])
    + "<h2>구성요소</h2>" + table(["구성요소", "하는 일", "자세히"], [
        ["중재 커널", "등록된 경로만 허용하고 일회용 Permit으로 실행", '<a href="#c2">C2</a>'],
        ["효과 저널", "도구 호출을 실행 전에 기록하고 결과 상태를 추적", '<a href="#c3">C3</a>'],
        ["검증기와 Receipt", "값을 판정하고 서명된 판정 기록을 발급", '<a href="#c4">C4</a>'],
        ["송출 게이트", "정책이 요구한 차원의 Receipt를 확인해 내보낼지 결정", '<a href="#c5">C5</a>']])
    + guarantee(["모델·조회·도구 호출은 모두 커널을 지납니다. <code>ctx</code>를 거치지 않는 방법이 SDK에 없습니다.", "정책이 요구한 검증은 <code>ctx.verify</code>를 빠뜨려도 송출 시점에 다시 실행됩니다."],
                ["에이전트 코드가 <code>ctx</code> 밖에서 직접 HTTP를 부르는 것은 막지 못합니다. 같은 프로세스 안에서 격리하지 않습니다.", "검증을 요구하지 않은 에이전트의 답은 그대로 나갑니다."]))

C2 = doc("con", "개념", "C2. 중재 커널과 Permit", "모든 모델·조회·도구 호출은 커널에서 두 단계를 거칩니다. 인가(authorize)로 일회용 Permit을 받고, 실행(execute)에서 그 Permit을 소비하며 다시 확인합니다.",
    "<h2>한눈에 보기</h2><p>정상 호출 하나가 인가와 실행을 지나는 과정, 그리고 등록 안 된 경로와 Permit 재사용이 거부되는 순간을 이어서 보여 줍니다.</p><div class='motion' data-scenes='2'></div><h2>인가: Permit 발급 전 검사</h2>" + table(["순서", "검사", "거부 사유"], [
        ["0", "노드 호출 범위(<code>calls</code>) 안인지. SDK가 커널 전에 확인", "<code>node_scope</code>"],
        ["1", "경로 <code>(종류, 자원, 동작)</code>에 어댑터가 등록되어 있는지", "<code>unregistered_operation</code>"],
        ["2", "규칙: 정책 금지·허용 권한, 주체 권한, 위임, 테넌트, 승인 등", "<code>policy_denied</code>, <code>permission_denied</code>, <code>cross_tenant</code> 등"],
        ["3", "실행이 열려 있는지", "<code>run_not_open</code>"],
        ["4", "미사용 Permit이 상한(기본 4096) 미만인지. 차 있으면 만료분을 정리해 보고 거부", "<code>permit_capacity_exceeded</code>"]])
    + "<h2>실행: Permit 소비와 재확인</h2>" + table(["순서", "검사", "거부 사유"], [
        ["1", "처음 쓰는 Permit인지(한 번 쓰면 삭제)", "<code>permit_unknown_or_consumed</code>"],
        ["2", "발급받은 실행자가 쓰는지(도구 호출)", "<code>executor_mismatch</code>"],
        ["3", "실행이 아직 열려 있는지", "<code>run_not_open</code>"],
        ["4", "TTL 30초 안인지", "<code>permit_expired</code>"],
        ["5", "인가 이후 어댑터 교체나 정책 버전 변경이 없었는지", "<code>binding_changed</code>"],
        ["6", "실제 요청 바이트의 digest가 인가받은 값과 같은지", "<code>payload_mismatch</code>"],
        ["7", "실행 가드(정책 번들 상태, 감사 기록 등). 가드가 예외를 던지면", "가드의 사유, <code>execution_guard_failed</code>"]])
    + '<div class="callout">거부는 예외 <code>MediationDenied</code>로 올라오고 <code>reason</code> 속성에 위 사유 코드가 들어 있습니다. 감사에는 <code>operation.denied</code>와 같은 사유 코드가 남습니다.</div>'
    + guarantee(["등록되지 않은 경로는 실행되지 않습니다(기본 거부).", "Permit은 한 번만 쓰이고, 인가받은 값과 다른 바이트로는 실행되지 않습니다.", "정책이나 어댑터가 바뀌면 그 전에 받은 Permit은 쓸 수 없습니다."],
                ["Permit은 소지자 토큰입니다. 실행자 확인은 실수로 넘어간 Permit만 막습니다.", "가드를 통과한 뒤 어댑터가 시작되면 그 사이의 폐기·만료는 이미 시작된 호출을 멈추지 않습니다."]))

C3 = doc("con", "개념", "C3. 효과 저널", "도구 호출(<code>TOOL_CALL</code>)은 실행하기 전에 의도를 기록하고, 상태를 바꿀 때마다 기록합니다. 그래서 중간에 프로세스가 죽어도 무엇이 실행됐을 수 있는지 알 수 있습니다.",
    "<h2>상태 전이</h2>" + flow([("intent_recorded", "의도 기록"), ("authorized", "Permit 발급"), ("dispatched", "어댑터 호출 직전"), ("confirmed / failed / unknown", "결과")])
    + table(["현재 상태", "갈 수 있는 상태", "언제"], [
        ["intent_recorded", "authorized, abandoned", "인가 성공 / 인가 거부"],
        ["authorized", "dispatched, abandoned", "실행 직전 / 재시작 복구"],
        ["dispatched", "confirmed, failed, unknown", "성공 / 확실히 실행 안 됨 / 그 밖의 예외"],
        ["unknown", "confirmed, failed, human_review, authorized", "상태 조회 결과 / 멱등 키 재시도"],
        ["failed", "authorized", "재시도"], ["confirmed, human_review, abandoned", "(끝)", ""]])
    + "<h2>결과 판정</h2>" + table(["어댑터 결과", "상태", "도구 호출이 돌려주는 것"], [
        ["값 반환", "confirmed", "결과 값"], ["<code>DefinitelyNotExecuted</code>, 디스패치 전 거부(<code>MediationDenied</code>, 승인 거절 <code>DeniedBeforeDispatch</code>)", "failed", "<code>ToolOutcomeUnconfirmed</code> 예외"],
        ["그 밖의 예외(타임아웃, 연결 끊김, 어댑터 안의 <code>MediationDenied</code> 등)", "unknown", "<code>ToolOutcomeUnconfirmed</code> 예외"],
        ["취소(<code>CancelledError</code>)", "unknown", "취소가 그대로 올라감. 감사에는 <code>operation.failed</code>(<code>cancelled</code>)"]])
    + "<h2>재시작 복구와 재시도</h2><ul class='plain'><li>재시작 시 <code>dispatched</code>였던 효과는 <code>unknown</code>, 그 전 단계였던 효과는 <code>abandoned</code>가 됩니다.</li>"
    "<li><code>unknown</code>은 경로의 복구 방식이 멱등 키(<code>IDEMPOTENT_KEY</code>)일 때만 같은 요청으로 재시도할 수 있습니다.</li>"
    "<li>상태 조회(<code>STATUS_LOOKUP</code>) 방식이면 조회 결과로 confirmed, failed, human_review 중 하나가 됩니다.</li>"
    "<li>복구 방식은 <code>@register(..., recovery=RecoveryMode.IDEMPOTENT_KEY)</code>처럼 경로마다 선언합니다. 기본은 없음(<code>NONE</code>)입니다.</li></ul>"
    + guarantee(["같은 효과 ID로는 한 번만 기록을 시작할 수 있습니다.", "결과가 불확실하면 자동으로 다시 실행하지 않습니다.", "영속 저널을 쓰면 재시작 후에도 상태가 남습니다."],
                ["모델 호출과 <code>INVOKE</code> 경로는 저널에 기록하지 않습니다. 외부를 바꾸는 동작은 반드시 도구로 등록하세요.", "사실상 한 번 실행은 멱등 어댑터와 안정된 키가 있을 때만입니다.", "개발 구성의 저널은 메모리라 재시작하면 사라집니다."]))

C4 = doc("con", "개념", "C4. 검증과 Receipt", "검증기는 값을 판정하고, 런타임은 그 판정을 서명된 기록(Receipt)으로 남깁니다. 송출 게이트는 검증기를 믿는 대신 이 Receipt를 확인합니다.",
    "<h2>검증 한 번의 흐름</h2><ol class='plain'><li>차원에 등록된 검증기를 모두 찾습니다. 없으면 <code>SdkError</code>입니다.</li><li>각 검증기가 값(<code>subject</code>)을 판정합니다. 검증기는 중재된 <code>calls</code>로만 모델(<code>calls.invoke</code>)이나 조회(<code>calls.lookup</code>)를 부를 수 있습니다.</li><li>판정마다 Receipt를 발급하고 <code>verification.completed</code>를 기록합니다.</li><li><code>ctx.verify</code>는 판정들을 하나로 합쳐 돌려줍니다.</li></ol>"
    + "<h2>Receipt에 담기는 것</h2>" + table(["필드", "뜻"], [
        ["subject_digest", "판정한 값의 digest. 값이 바뀌면 다른 Receipt입니다"], ["verifier_id, verifier_version, dimension_id", "누가 어떤 차원을 판정했는지"],
        ["verdict", "PASS, FAIL, UNKNOWN, NOT_APPLICABLE"], ["policy_version", "발급 당시 런타임 정책 버전. 다르면 POLICY_MISMATCH"],
        ["issued_at, expires_at", "수명 5분"], ["method, independent_of_generator", "판정 방식(결정적·모델·사람)과 생성기와의 독립성"], ["tag", "서명"]])
    + "<h2>판정 합치기</h2>" + table(["검증기들의 판정", "ctx.verify 결과"], [["FAIL이 하나라도 있음", "FAIL"], ["FAIL 없이 UNKNOWN이 있음", "UNKNOWN"], ["NOT_APPLICABLE이 있음", "NOT_APPLICABLE"], ["모두 PASS", "PASS"]])
    + "<p>같은 차원에 PASS 검증기와 FAIL 검증기를 함께 등록하고 실행하면 결과는 <code>block failed:&lt;차원&gt;</code>입니다(재현함).</p>"
    + guarantee(["검증기가 예외를 던지면 UNKNOWN으로 기록됩니다. 실패를 통과로 바꾸지 않습니다.", "FAIL과 UNKNOWN Receipt는 수명이 지나도 같은 실행·같은 값의 송출을 계속 막습니다.", "진단은 Receipt 밖에 있어 어떤 결정에도 쓰이지 않습니다."],
                ["검증기 로직이 옳은지는 보장하지 않습니다.", "취소(<code>CancelledError</code>)는 Receipt 없이 그대로 전파됩니다.", "개발 구성의 서명은 공개 개발 키라 위조할 수 있습니다."]))

C5 = doc("con", "개념", "C5. 송출 판정", "<code>ctx.release(값)</code>은 정책이 요구한 차원마다 그 값에 대한 Receipt를 확인하고, 가장 강한 보류 사유를 결과로 돌려줍니다.",
    "<h2>한눈에 보기</h2><p>Receipt 발급, 게이트 통과, 검증 뒤 값이 바뀐 경우의 재검증과 차단을 차례로 보여 줍니다.</p><div class='motion' data-scenes='3'></div><h2>판정 순서</h2><ol class='plain'><li>정보 흐름 라벨 검사(라벨을 쓰는 경우).</li><li>현재 정책을 읽고, 정책이 요구하는 차원 중 이 값에 대한 Receipt가 없는 검증기를 실행해 Receipt를 발급합니다.</li><li>그 사이 정책 버전이 바뀌었으면 다시 판단합니다. 최대 3번이며 그래도 바뀌면 <code>policy_changed</code>로 막습니다.</li><li>Receipt 집합을 봉인하고 게이트가 평가합니다.</li><li><code>release.decided</code>를 기록합니다. 기록이 실패하면 결과는 <code>block audit_unavailable</code>입니다.</li></ol>"
    + "<h2>차원별 평가</h2>" + table(["상황", "결정", "reason", "재현"], [
        ["위조된 Receipt가 섞임", "BLOCK", "<code>forged_receipt:&lt;차원&gt;</code>", ""],
        ["유효한 FAIL", "BLOCK (정책이 수정 허용이면 REVISE)", "<code>failed:&lt;차원&gt;</code>", "✓"],
        ["이 차원의 Receipt가 없음", "ABSTAIN (사람 검토 차원이면 HUMAN_REVIEW)", "<code>missing_receipt:&lt;차원&gt;</code>", "✓"],
        ["Receipt는 있으나 이 값에 대한 것이 없음", "BLOCK", "<code>subject_mismatch:&lt;차원&gt;</code>", ""],
        ["유효한 UNKNOWN", "ABSTAIN 또는 HUMAN_REVIEW", "<code>unknown:&lt;차원&gt;</code>", "✓"],
        ["이 값의 Receipt가 모두 무효(만료·폐기·정책 불일치 등)", "ABSTAIN", "<code>invalid_receipt:&lt;차원&gt;:[상태]</code>", ""],
        ["NOT_APPLICABLE이고 차원이 이를 허용하지 않음", "ABSTAIN 또는 HUMAN_REVIEW", "<code>unknown:&lt;차원&gt;</code>", ""],
        ["PASS가 방식·독립성·최대 나이 요구를 못 맞춤", "ABSTAIN 또는 HUMAN_REVIEW", "<code>insufficient_assurance:&lt;차원&gt;</code>", ""],
        ["모든 요구 충족", "RELEASE", "<code>ok</code>", "✓"]])
    + "<h2>여러 사유가 겹치면</h2><p>BLOCK → HUMAN_REVIEW → REVISE → ABSTAIN 순으로 가장 강한 것 하나를 고릅니다. 같은 강도면 사유 문자열 순서로 정합니다. 막히면 <code>content</code>는 <code>None</code>입니다.</p>"
    + "<h2>결정별로 앱이 할 일</h2>" + table(["결정", "앱이 할 일"], [
        ["RELEASE", "<code>content</code>를 사용자에게 보냅니다"], ["BLOCK", "대체 답을 보내거나 실패로 처리합니다. 진단 <code>code</code>는 보여도 됩니다"],
        ["REVISE", "값을 고쳐 다시 <code>ctx.release</code>합니다. 새 값은 다시 검증됩니다"], ["ABSTAIN", "판단 불가입니다. 재시도하거나 보류합니다"], ["HUMAN_REVIEW", "사람 검토 대기열로 보냅니다"]])
    + guarantee(["요구된 차원의 유효한 PASS 없이 RELEASE가 나오지 않습니다.", "검증한 값과 내보내는 값이 다르면 내보내는 값으로 다시 검증합니다."],
                ["정책이 아무 차원도 요구하지 않으면 무엇이든 RELEASE입니다.", "Receipt 수명(5분)이 지난 PASS는 다시 발급하지 않고 <code>invalid_receipt</code>로 보류합니다."]))

D1 = doc("ref", "레퍼런스", "D1. Runtime", "런타임을 만드는 두 진입점과 실행을 여는 방법입니다.",
    "<h2>Runtime.development(...)</h2><p>개발용 기본값으로 <code>Runtime.local</code>을 부릅니다. 보안 구성은 <code>SecurityConfig.development()</code>, 정책 레이어는 <code>development</code> 하나입니다.</p>"
    + table(["인자", "타입", "기본값", "설명"], [
        ["models", "<code>Mapping[str, async (dict) → dict]</code>", "없음", "이름 → 모델 함수. <code>(MODEL_CALL, 이름, \"complete\")</code> 경로로 등록"],
        ["providers", "<code>Sequence</code>", "()", "<code>route</code>와 <code>adapter</code>를 가진 객체(표준 블록 프로바이더, LangChain 연결)"],
        ["agents", "<code>Sequence</code>", "()", "<code>@agent</code> 함수. <code>requires</code>가 정책 레이어가 됨"],
        ["registered", "<code>Sequence</code>", "()", "<code>@register</code> 도구"],
        ["verifiers", "<code>Sequence[Verifier]</code>", "()", "검증기"],
        ["registry", "<code>AssuranceRegistry | None</code>", "None", "없으면 agents·verifiers의 차원을 자동 등록"],
        ["observers", "<code>Sequence[EventObserver]</code>", "()", "감사 이벤트 관측자(<code>observe(event)</code>)"],
        ["result_observers", "<code>Sequence[ResultObserver]</code>", "()", "블록 반환값·송출 후보 관측자. SECURE에서는 거부"]])
    + "<h2>Runtime.local(...)</h2><p>모든 구성을 직접 정하는 진입점입니다. <code>security</code>를 주지 않으면 SECURE이고, 필요한 구성이 빠지면 생성 시점에 <code>SecurityConfigurationError</code>입니다.</p>"
    + table(["인자", "설명"], [
        ["registry, verifiers", "필수. 검증 차원 레지스트리와 검증기"], ["policy_layers", "정책 레이어 목록"], ["security", "<code>SecurityConfig</code>. 기본 SECURE"],
        ["adapters", "<code>{(종류, 자원, 동작): 어댑터}</code>. 어댑터는 <code>async (bytes, Operation) → bytes</code>"], ["recovery", "경로별 <code>RecoveryMode</code>"],
        ["rules", "커널 규칙 추가"], ["fidelity, faults", "원격 호출 흉내(<code>\"remote\"</code>)와 장애 주입"], ["clock, audit_clock", "런타임 시계와 감사 시계"],
        ["journal", "효과 저널(영속 저널 등)"], ["destinations, declassifiers, source_labels", "정보 흐름 라벨 구성"], ["audit, observers, trace_link", "감사 저장소, 관측자, 트레이스 연결"],
        ["result_observers", "개발 구성 전용 결과 관측자"], ["agents, registered", "development와 같음"], ["diagnostic_records", "진단 영구 보관 저장소(<code>put</code>/<code>get</code>)"],
        ["limits", "<code>RuntimeLimits</code>"], ["run_sequence", "실행 순번 발급기"]])
    + "<h2>RuntimeLimits</h2>" + table(["필드", "기본값", "넘으면"], [
        ["max_open_runs", "1024", "<code>run_capacity_exceeded</code>"], ["max_suspended_runs", "1024", "<code>suspended_capacity_exceeded</code>(중단 실행만 센다. 그만큼 중단돼 있으면 새 실행 거부)"],
        ["max_outstanding_permits", "4096", "<code>permit_capacity_exceeded</code>"], ["max_evidence_records", "65536", "<code>evidence_capacity_exceeded</code>"]])
    + "<h2>runtime.run(external_id, principal=..., *, closing_seconds=30.0)</h2><p>실행을 여는 비동기 컨텍스트 관리자입니다. 같은 ID가 열려 있으면 <code>run_id_active</code>로 거부합니다. 나갈 때 진행 중인 연산을 <code>closing_seconds</code>까지 기다리고 <code>run.completed</code> 또는 <code>run.failed</code>를 남깁니다. 실행 안팎의 상태 전이는 아래와 같습니다.</p><div class='motion' data-scenes='4'></div>"
    + snippet('async with runtime.run("question-1") as ctx:\n    result = await support_agent(ctx, "연차는 며칠인가요?")', "python")
    + "<h2>그 밖의 속성</h2>" + table(["이름", "설명"], [["posture", "<code>SecurityPosture</code>(development 또는 secure)"], ["policy_version", "감사·Receipt에 쓰는 정책 버전"], ["security_report()", "보호 항목별 상태 보고"], ["recall_diagnostics(receipt_id)", "감사 기록의 <code>receipt_id</code>로 진단 조회"]]))

D2 = doc("ref", "레퍼런스", "D2. Context", "에이전트가 받는 <code>ctx</code>의 메서드입니다. <code>runtime.run</code> 블록 밖에서 부르면 <code>RunNotActive</code>입니다.",
    "<h2>메서드</h2>" + table(["메서드", "돌려주는 것", "설명", "실패"], [
        ["<code>await ctx.invoke(kind, resource, action, value)</code>", "JSON 값", "모델(<code>MODEL_CALL</code>)·조회(<code>INVOKE</code>) 호출. 저널 기록 없음", "<code>MediationDenied</code>, <code>TOOL_CALL</code>이면 <code>SdkError</code>"],
        ["<code>await ctx.call(resource, action, value, *, effect_id)</code>", "<code>EffectOutcome</code>", "도구 호출. 효과 저널 기록. <code>@register</code> 도구는 내부에서 이것을 씀", "효과 ID 중복 시 <code>IllegalTransition</code>"],
        ["<code>await ctx.verify(dimension, value, evidence=(), *, verifier_id=None)</code>", "<code>Verdict</code>", "차원의 검증기를 실행하고 Receipt 발급", "검증기 없음 시 <code>SdkError</code>"],
        ["<code>await ctx.release(value)</code>", "<code>ReleaseResult</code>", "송출 판정(C5)", "예외 대신 결과로 돌려줌"],
        ["<code>ctx.scoped(operation_id, *, node_id=None)</code>", "<code>Context</code>", "같은 실행의 자식 범위 컨텍스트", ""],
        ["<code>ctx.annotate(name, value)</code>", "None", "<code>@block</code> 안에서만. 짧은 소문자 코드, 블록당 8개", "<code>SdkError</code>"],
        ["<code>ctx.read</code>, <code>ctx.label</code>, <code>ctx.read_signed</code>, <code>ctx.declassify</code>", "", "정보 흐름 라벨(라벨 구성 시)", ""]])
    + "<h2>읽기 전용 속성</h2>" + table(["속성", "설명"], [["run_id", "외부 실행 ID"], ["principal", "요청자·행위자·서비스·테넌트"], ["scope_operation_id", "현재 범위의 연산 ID(최상위는 None)"]]))

D3 = doc("ref", "레퍼런스", "D3. 데코레이터", "네 데코레이터는 함수에 노드 정보를 붙이는 얇은 포장입니다. 모두 <code>description=\"...\"</code>을 받고, 매니페스트와 뷰어에 보입니다.",
    table(["데코레이터", "시그니처", "하는 일"], [
        ["<code>@agent</code>", "<code>agent(*, requires=(), description=None, calls=None)</code>", "<code>requires</code> 차원을 정책 레이어로 만들고, 실행 시 정책이 이를 포함하는지 확인"],
        ["<code>@block</code>", "<code>block(*, grants=(), role=None, description=None, calls=None)</code>", "새 범위에서 실행하고 <code>block.*</code> 이벤트 기록. <code>grants</code> 차원이 PASS가 아니면 <code>VerificationFailed</code>"],
        ["<code>@register</code>", "<code>register(resource, action, *, encode=None, decode=None, recovery=None, description=None)</code>", "도구로 등록. 호출 형태 <code>await 도구(ctx, effect_id, *args)</code>. confirmed가 아니면 <code>ToolOutcomeUnconfirmed</code>"],
        ["<code>@verifier</code>", "<code>verifier(dimension, *, verifier_id=None, version=\"1\", description=None)</code>", "함수를 검증기로. 동기 <code>(subject, evidence)</code>와 비동기 <code>(calls, subject, evidence)</code> 모두 가능"]])
    + "<p><code>@agent</code>, <code>@block</code>과 <code>@register</code>는 <code>async def</code> 함수만 받습니다. 동기 함수는 꾸밀 때 <code>SdkError</code>(<code>... must be an async function (async def)</code>)입니다.</p>"
    + "<h2>호출 범위 calls</h2><p><code>[(OperationKind, 자원, 동작), ...]</code>입니다. <code>None</code>이면 제한 없음, 빈 목록이면 아무것도 못 부릅니다. 바깥 노드와 교집합으로 쌓이고, 범위 밖 호출은 <code>MediationDenied(\"node_scope\")</code>입니다.</p>"
    + "<h2>겹쳐 쓰기</h2><p><code>@register</code>를 <code>@agent</code>나 <code>@block</code> <b>바깥</b>에 쓰면 그 노드가 정책의 권한을 갖습니다. 안쪽에 쓰면 <code>SdkError</code>입니다.</p>")

D4 = doc("ref", "레퍼런스", "D4. 결과 타입", "호출 결과로 받는 값들입니다. 모두 <code>motif.agent.sdk</code>에서 가져옵니다.",
    "<h2>ReleaseResult</h2>" + table(["필드", "타입", "설명"], [["decision", "<code>ReleaseDecision</code>", "결정"], ["content", "<code>bytes | None</code>", "내보낸 값의 정본 JSON 바이트. 막히면 None"], ["reason", "<code>str</code>", "사유 코드(D5)"], ["diagnostics", "<code>tuple[Diagnostic, ...]</code>", "송출을 막은 차원의 진단"]])
    + "<h2>ReleaseDecision</h2>" + table(["값", "문자열"], [["RELEASE", "release"], ["ABSTAIN", "abstain"], ["BLOCK", "block"], ["REVISE", "revise"], ["HUMAN_REVIEW", "human_review"]])
    + "<h2>Verdict</h2>" + table(["값", "뜻"], [["PASS", "통과"], ["FAIL", "실패"], ["UNKNOWN", "판단 불가(검증기 예외 포함)"], ["NOT_APPLICABLE", "해당 없음. 차원이 허용할 때만 통과로 인정"]])
    + "<h2>Diagnostic, VerificationResult</h2>" + table(["타입", "필드", "제약"], [["<code>Diagnostic</code>", "code, target, detail (모두 str)", "필드당 200자로 자름"], ["<code>VerificationResult</code>", "verdict, diagnostics", "진단 최대 10개, 넘으면 마지막이 <code>diagnostics_omitted</code>"]])
    + "<h2>EffectOutcome, EffectState</h2>" + table(["타입", "내용"], [["<code>EffectOutcome</code>", "effect_id, state, result(bytes | None), succeeded"], ["<code>EffectState</code>", "intent_recorded, authorized, dispatched, confirmed, failed, unknown, human_review, abandoned"]]))

REASONS = [
    ("인가·실행", "unregistered_operation", "경로에 등록된 어댑터가 없음. 모델 이름·동작 오타 포함", "<code>models</code>·<code>registered</code>·<code>adapters</code>에 등록, 동작 이름 확인", "✓"),
    ("인가·실행", "node_scope", "노드의 <code>calls</code> 범위 밖 호출", "<code>calls</code>에 경로 추가", "✓"),
    ("인가·실행", "policy_denied", "정책이 권한을 금지하거나 허용 목록 밖", "정책 레이어의 권한 확인", ""),
    ("인가·실행", "permission_denied", "주체(요청자·서비스·에이전트)에게 권한 없음", "권한 디렉터리 확인", ""),
    ("인가·실행", "cross_tenant, tenant_unspecified", "테넌트 경계 위반 또는 테넌트 미지정", "주체와 자원의 테넌트 확인", ""),
    ("인가·실행", "run_not_open", "닫힌 실행으로 호출", "실행 블록 안에서 호출", ""),
    ("인가·실행", "permit_capacity_exceeded", "미사용 Permit 상한 초과", "동시 호출 수를 줄이거나 <code>max_outstanding_permits</code> 조정", ""),
    ("인가·실행", "permit_unknown_or_consumed", "이미 쓴 Permit을 다시 씀", "호출마다 새로 인가", ""),
    ("인가·실행", "executor_mismatch", "다른 실행자가 Permit 사용", "", ""),
    ("인가·실행", "permit_expired", "인가 후 30초 안에 실행하지 않음", "인가와 실행 사이 지연 제거", ""),
    ("인가·실행", "binding_changed", "인가 후 어댑터 교체나 정책 변경", "다시 호출", ""),
    ("인가·실행", "payload_mismatch", "실행 바이트가 인가받은 값과 다름", "", ""),
    ("인가·실행", "execution_guard_failed", "실행 가드가 예외를 던짐", "가드(정책 번들·감사) 상태 확인", ""),
    ("실행 입장", "run_id_active", "같은 외부 ID의 실행이 이미 열림", "질문마다 새 실행 ID", "✓"),
    ("실행 입장", "run_id_suspended", "같은 ID가 중단 상태", "재개하거나 <code>abandon_suspended</code>", ""),
    ("실행 입장", "run_capacity_exceeded, suspended_capacity_exceeded", "열린·중단 실행 상한 초과", "<code>RuntimeLimits</code> 조정", ""),
    ("송출", "ok", "모든 요구 충족", "", "✓"),
    ("송출", "failed:&lt;차원&gt;", "유효한 FAIL", "진단을 보고 값 수정", "✓"),
    ("송출", "unknown:&lt;차원&gt;", "UNKNOWN(검증기 예외 포함) 또는 허용 안 된 NOT_APPLICABLE", "검증기 로그 확인", "✓"),
    ("송출", "missing_receipt:&lt;차원&gt;", "요구 차원에 검증기가 없어 Receipt 없음", "<code>verifiers</code>에 등록", "✓"),
    ("송출", "subject_mismatch:&lt;차원&gt;", "Receipt가 다른 값에 대한 것", "", ""),
    ("송출", "invalid_receipt:&lt;차원&gt;:[상태]", "Receipt가 만료·폐기·정책 불일치 등으로 무효", "다시 송출(새 Receipt 발급)", ""),
    ("송출", "insufficient_assurance:&lt;차원&gt;", "PASS가 방식·독립성·나이 요구 미충족", "요구에 맞는 검증기 사용", ""),
    ("송출", "human_review:&lt;차원&gt;", "사람 검토 차원이 미결", "검토 대기열로", ""),
    ("송출", "forged_receipt:&lt;차원&gt;", "서명이 맞지 않는 Receipt", "보안 사고로 조사", ""),
    ("송출", "receipt_set_unauthenticated:&lt;사유&gt;", "봉인 집합 검증 실패", "", ""),
    ("송출", "policy_changed", "판정 중 정책이 3번 넘게 바뀜", "다시 송출", ""),
    ("송출", "audit_unavailable", "SECURE에서 감사 기록 실패", "감사 저장소 확인", ""),
    ("송출", "release_policy_unavailable", "송출 정책을 읽을 수 없음", "정책 구성 확인", ""),
    ("감사 reason_code", "effect_failed, unknown_outcome", "도구 효과가 failed 또는 unknown으로 끝남", "C3 참고", "✓"),
    ("감사 reason_code", "cancelled, 예외 클래스 이름", "실행 취소 또는 예외로 실패", "", "✓"),
]
def reason_table(category):
    rows = [r for r in REASONS if r[0] == category]
    return ('<div class="tablewrap"><table class="rtable"><thead><tr><th>코드</th><th>뜻</th><th>해결</th><th>재현</th></tr></thead><tbody>'
            + "".join(f'<tr data-q="{E(re.sub("<[^>]+>", "", " ".join(r)).lower())}"><td><code>{r[1]}</code></td><td>{r[2]}</td><td>{r[3]}</td><td class="c">{r[4]}</td></tr>' for r in rows)
            + "</tbody></table></div>")


D5 = doc("ref", "레퍼런스", "D5. 사유 코드 사전", "거부와 보류의 사유 코드입니다. 커널 거부는 <code>MediationDenied.reason</code>, 송출은 <code>ReleaseResult.reason</code>, 감사는 <code>reason_code</code>에 들어갑니다. '재현' 표시는 이 문서를 만들며 실제로 실행해 확인한 코드입니다.",
    '<div class="filters"><input type="search" id="rq" placeholder="사유 코드 검색 (예: scope, receipt)" aria-label="사유 코드 검색"></div>'
    + "".join(f"<h2>{c}</h2>" + reason_table(c) for c in dict.fromkeys(r[0] for r in REASONS))
    + "<h2>아직 없는 코드</h2><p class='muted'>승인(<code>approval_*</code>), 정책 번들, 위임 증명 관련 사유는 다음 범위에서 추가합니다.</p>")


def repro(name):
    for line in REPRO.splitlines():
        if line.startswith(f"[{name}] "):
            return line[len(name) + 3:]
    raise ValueError(f"build.py: repro: {name} missing")


TROUBLE = [
    ("막혀야 할 답이 그대로 나간다", "release ok", "에이전트가 검증 차원을 요구하지 않았습니다. 요구가 없으면 송출 게이트는 막을 근거가 없습니다.", "<code>@agent(requires=[차원])</code>을 붙이고 그 차원의 검증기를 등록합니다.", "a2"),
    ("실행 블록 밖에서 ctx를 썼다", repro("used_after_close"), "<code>async with runtime.run(...)</code> 블록이 끝난 뒤의 <code>ctx</code>입니다.", "모든 호출을 실행 블록 안으로 옮깁니다.", None),
    ("requires 선언이 정책에 없다", repro("requires_not_registered"), "<code>@agent(requires=...)</code> 에이전트를 런타임의 <code>agents</code>에 넘기지 않았습니다.", "<code>Runtime.development(agents=[에이전트])</code>로 넘깁니다.", None),
    ("검증기가 없다는 오류", repro("verify_unknown_dimension"), "<code>ctx.verify</code>한 차원에 등록된 검증기가 없습니다.", "<code>verifiers</code>에 그 차원의 검증기를 넘기고 차원 이름 철자를 확인합니다.", None),
    ("결과가 abstain missing_receipt", repro("requires_without_verifier"), "<code>requires</code>는 있으나 그 차원의 검증기가 없습니다.", "검증기를 등록합니다. 매니페스트 진단 <code>required_dimension_without_verifier</code>로 미리 알 수 있습니다.", None),
    ("결과가 abstain unknown", repro("verifier_crashes") + "\n로그: sdk/authoring.py: outcome_of: verifier failed (예외 트레이스백 포함)", "검증기가 예외를 던져 UNKNOWN이 됐습니다.", "로그의 트레이스백으로 검증기를 고칩니다. 판단 불가를 의도했다면 UNKNOWN을 명시적으로 돌려줍니다.", None),
    ("unregistered_operation", repro("unregistered_route"), "부른 경로에 어댑터가 없습니다. <code>Runtime.development(models=...)</code>는 동작 <code>\"complete\"</code>만 등록하므로 다른 동작 이름도 이 오류입니다.", "모델 이름과 동작을 확인합니다. 다른 동작은 <code>Runtime.local(adapters=...)</code>로 등록합니다.", None),
    ("node_scope", OUT["a5x"]["last"], "노드의 <code>calls</code>에 없는 경로를 불렀습니다.", "<code>calls</code>에 경로를 추가합니다.", "a5"),
    ("도구를 invoke로 불렀다", repro("tool_via_invoke"), "<code>TOOL_CALL</code>은 효과 저널을 거쳐야 합니다.", "<code>@register</code> 도구나 <code>ctx.call(..., effect_id=...)</code>를 씁니다.", None),
    ("효과 ID 중복", OUT["a4x"]["last"], "같은 효과 ID로 도구를 두 번 불렀습니다. 한 실행에서 같은 단계를 반복한 경우가 흔합니다.", "질문마다 새 실행을 엽니다. 한 실행에서 반복해야 하면 효과 ID에 단계 순번을 붙입니다.", "a4"),
    ("같은 실행 ID가 이미 열려 있다", repro("same_run_id_twice"), "같은 외부 ID의 실행이 아직 열려 있습니다.", "동시에 여는 실행마다 다른 ID를 씁니다.", None),
    ("도구 결과 미확정", repro("tool_raises"), "도구가 예외를 던져 효과가 unknown으로 끝났습니다. 자동 재시도하지 않습니다.", "외부 시스템에서 실제 반영 여부를 확인합니다. 멱등 키나 상태 조회 복구 방식을 선언하면 재시도·조정할 수 있습니다(C3).", None),
    ("블록 grants 검증 실패", repro("grants_fail"), "<code>@block(grants=...)</code> 차원이 PASS가 아닙니다.", "블록 결과를 고치거나, 실패를 예외로 다루지 않으려면 <code>grants</code> 대신 송출 단계 검증(<code>requires</code>)을 씁니다.", None),
    ("Scripted 응답 없음", repro("scripted_empty"), "<code>Scripted()</code>에 응답을 하나도 주지 않았습니다.", "응답을 하나 이상 넘깁니다.", None),
    ("모델 경로 중복", repro("duplicate_route"), "<code>models</code>와 <code>providers</code>가 같은 경로를 등록했습니다.", "둘 중 하나만 씁니다.", None),
    ("Runtime.local이 바로 실패한다", repro("secure_without_config"), "<code>security</code>를 주지 않으면 SECURE 구성이고, 정책 번들 등 필수 구성이 없습니다.", "개발 중에는 <code>Runtime.development</code>를 씁니다.", None),
    ("agent run: 알 수 없는 에이전트", OUT["a8_bad"]["text"] + "\n(종료 코드 2)", "<code>--agent</code> 이름이 <code>AgentApp.agents</code>의 함수 이름과 다릅니다.", "메시지의 <code>available</code> 목록에서 고릅니다.", "a8"),
    ("모델 함수의 예외가 그대로 올라온다", repro("model_raises"), "모델 호출 예외는 감싸지 않고 전파됩니다. 감사에는 <code>operation.failed</code>와 예외 클래스 이름이 남습니다.", "에이전트에서 잡아 대체 답을 내거나, 표준 블록의 <code>attempts</code>로 재시도합니다.", None),
]
TS = doc("ts", "문제 해결", "문제 해결", "증상별로 실제 오류 메시지, 원인, 해결을 정리했습니다. 모든 메시지는 이 문서를 만들며 직접 재현한 출력입니다.",
    '<div class="filters"><input type="search" id="tq" placeholder="오류 메시지나 증상으로 검색" aria-label="문제 검색"></div>'
    + "".join(
        f'<section class="issue" data-q="{E((t + " " + m).lower())}"><h3>{E(t)}</h3>' + snippet(m, "text", "메시지")
        + f'<dl><dt>원인</dt><dd>{c}</dd><dt>해결</dt><dd>{f}</dd></dl>' + (f'<a class="muted" href="#{link}">관련 튜토리얼 →</a>' if link else "") + "</section>"
        for t, m, c, f, link in TROUBLE))

HOME = (
    '<div class="doc"><div class="hero"><h1>motif-agent 개발자 가이드</h1>'
    '<p class="lead">일반 Python 함수로 쓴 에이전트의 모델·도구 호출과 최종 답에 같은 정책과 검증을 거는 런타임입니다. 이 가이드는 그 위에서 에이전트를 만드는 개발자를 위한 것입니다. 튜토리얼 하나를 끝내면 검증된 답만 내보내는 에이전트와 그 시험, 실행 기록을 갖게 됩니다.</p>'
    '<div class="actions"><a class="button primary" href="#a0">튜토리얼 시작</a><a class="button" href="#c1">작동 원리 보기</a></div></div>'
    '<div class="quick"><div class="qtext"><h2>5분 빠른 시작</h2><p>모델을 한 번 부르고 답을 내보내는 에이전트입니다. 저장소를 설치한 뒤 두 파일을 만들고 실행하면 <code>release ok</code>가 나옵니다.</p>'
    + shell("uv run python run_support.py", o("a1")) + '<a class="next" href="#a1">한 줄씩 설명 보기 →</a></div>'
    + snippet(read("a1", "support_agent.py"), "python", "support_agent.py") + "</div>"
    '<h2>무엇을 읽을까</h2><div class="cards">'
    '<a class="card" href="#a0"><span class="badge b-tut">튜토리얼</span><b>처음부터 만들기</b><span>사내 문의 응답 에이전트를 8단계로 만듭니다.</span></a>'
    '<a class="card" href="#c1"><span class="badge b-con">개념</span><b>작동 원리</b><span>커널, 효과 저널, Receipt, 송출 판정이 무엇을 보장하는지.</span></a>'
    '<a class="card" href="#d1"><span class="badge b-ref">레퍼런스</span><b>API와 사유 코드</b><span>Runtime, Context, 데코레이터, 결과 타입, 사유 코드 사전.</span></a>'
    '<a class="card" href="#ts"><span class="badge b-ts">문제 해결</span><b>오류 메시지로 찾기</b><span>실제 메시지 18종과 원인, 해결.</span></a>'
    '<a class="card" href="#quickstart"><span class="badge b-dep">배포</span><b>퀵스타트</b><span>docker compose로 SECURE 에이전트, 게이트웨이, 감사 DB, 평가를 함께 띄웁니다.</span></a>'
    '<a class="card" href="#e1"><span class="badge b-ext">확장</span><b>확장점과 연동</b><span>16개 확장점, PostgreSQL, OpenTelemetry.</span></a>'
    '<a class="card" href="#blocks"><span class="badge b-ref">레퍼런스</span><b>표준 블록 22종</b><span>블록마다 시그니처, 응답 계약, 검증기, 실행 예제.</span></a>'
    '<a class="card" href="#c0"><span class="badge b-con">개념</span><b>아키텍처</b><span>패키지 계층과 배포 구성 그림.</span></a></div>'
    '<h2>에이전트 안에서 쓰는 호출 네 가지</h2>'
    + table(["호출", "용도", "자세히"], [["<code>ctx.invoke(...)</code>", "모델·조회 호출", '<a href="#c2">C2</a>'], ["<code>await 도구(ctx, effect_id, ...)</code>", "도구 호출. 효과 저널에 기록", '<a href="#c3">C3</a>'], ["<code>ctx.verify(차원, 값)</code>", "값 검증", '<a href="#c4">C4</a>'], ["<code>ctx.release(값)</code>", "검증된 값만 내보내기", '<a href="#c5">C5</a>']])
    + "</div>"
)

exec(open(os.path.join(S, "extra_pages.py"), encoding="utf-8").read())
CODE_RUN = re.compile(r"(?:<code>[^<]*</code>\s*(?:·|,|/)\s*){2,}<code>[^<]*</code>")


def tidy(html_text):
    return CODE_RUN.sub(lambda m: '<span class="codelist">' + " ".join(re.findall(r"<code>[^<]*</code>", m.group(0))) + "</span>", html_text)

exec(open(os.path.join(S, "playground.py"), encoding="utf-8").read())
exec(open(os.path.join(S, "showcase.py"), encoding="utf-8").read())
exec(open(os.path.join(S, "tools_pages.py"), encoding="utf-8").read())
exec(open(os.path.join(S, "quickstart_page.py"), encoding="utf-8").read())

NAV = [
    ("튜토리얼", [("a0", "A0. 이 튜토리얼에 대해", "flag")] + [(p["id"], p["title"], "dot") for p in PARTS]),
    ("개념", [("play", "아키텍처 플레이그라운드", "spark"), ("c0", "C0. 아키텍처", "arch"), ("c1", "C1. 전체 그림", "layers"), ("c2", "C2. 커널과 Permit", "key"), ("c3", "C3. 효과 저널", "list"), ("c4", "C4. 검증과 Receipt", "check"), ("c5", "C5. 송출 판정", "send")]),
    ("배포", [("quickstart", "Q. 퀵스타트", "box")]),
    ("도구", [("viewer", "V1. 뷰어", "grid"), ("eval", "V2. 평가", "check")]),
    ("확장", [("e1", "E1. 확장점", "plug"), ("e2", "E2. PostgreSQL", "db"), ("e3", "E3. OpenTelemetry", "pulse")]),
    ("레퍼런스", [("d1", "D1. Runtime", "box"), ("d2", "D2. Context", "box"), ("d3", "D3. 데코레이터", "box"), ("d4", "D4. 결과 타입", "box"), ("d5", "D5. 사유 코드 사전", "search"), ("blocks", "D6. 표준 블록", "grid")]),
    ("문제 해결", [("ts", "증상별 해결", "alert")]),
]
VIEWS = {"home": HOME, "a0": A0, "c1": C1, "c2": C2, "c3": C3, "c4": C4, "c5": C5, "d1": D1, "d2": D2, "d3": D3, "d4": D4, "d5": D5, "ts": TS}
for p in PARTS:
    VIEWS[p["id"]] = tutorial(p)
VIEWS.update(EXTRA_VIEWS)
VIEWS.update(BLOCK_VIEWS)
VIEWS["play"] = PLAY
VIEWS.update(TOOL_VIEWS)
VIEWS["quickstart"] = QUICKSTART
TITLES = {v: t for _, items in NAV for v, t, _ in items}
TITLES.update(BLOCK_TITLES)
TITLES["home"] = "홈"
NAV_OF = {v: ("blocks" if v.startswith("b-") else v) for v in VIEWS}

nav_html = "".join(
    f'<li class="nav-section"><span>{g}</span><ul>' + "".join(
        f'<li><a class="nav-link" href="#{v}" data-v="{v}"><svg class="ico" viewBox="0 0 24 24" data-ico="{i}"></svg><span>{E(t)}</span></a></li>' for v, t, i in items) + "</ul></li>"
    for g, items in NAV)
nav_order = [v for _, items in NAV for v, _, _ in items]
order = nav_order + [v for v in VIEWS if v not in nav_order]
views_html = tidy("".join(f'<section class="view" id="v-{v}" data-title="{E(TITLES[v])}" data-nav="{NAV_OF[v]}">{VIEWS[v]}</section>' for v in order))

template = open(os.path.join(S, "template.html"), encoding="utf-8").read()
page = template.replace("%%NAV%%", nav_html).replace("%%VIEWS%%", views_html).replace("%%ORDER%%", json.dumps(order)).replace("%%MOTION%%", open(os.path.join(S, "motion.js"), encoding="utf-8").read()).replace("%%I18N%%", open(os.path.join(S, "i18n_en.json"), encoding="utf-8").read() if os.path.exists(os.path.join(S, "i18n_en.json")) else "{}")
open(os.path.join(S, "..", "index.html"), "w", encoding="utf-8").write(page)
print("views", len(VIEWS), "bytes", len(page))
