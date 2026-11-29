REQUIREMENTS = {
    "R1": "직원이 질문에 적은 개인정보(전화번호·이메일)는 외부 모델로 보내지 않는다",
    "R2": "답은 사내 규정을 근거로 만든다",
    "R3": "답에 개인정보가 섞이면 사용자에게 보내지 않고, 운영자는 그 이유를 안다",
    "R4": "무엇을 호출하고 무엇을 내보냈는지 모두 기록되고 나중에 확인할 수 있다",
}
T2 = os.path.join(S, "tut2")
OUT2 = json.load(open(os.path.join(S, "outputs2.json"), encoding="utf-8"))
SERVE = "uv run uvicorn app:api --port 8000"
QUESTIONS = {
    "f6": ["제 번호 010-1234-5678로 연락 주세요", "담당자가 누구인가요?"],
    "f4x": ["연차는 며칠인가요?", "반차도 되나요?"],
}


def read2(directory, name):
    return open(os.path.join(T2, directory, name), encoding="utf-8").read().rstrip("\n")


def curl(question):
    body = json.dumps({"question": question}, ensure_ascii=False)
    return f"curl -s localhost:8000/answer \\\n  -H 'content-type: application/json' \\\n  -d '{body}'"


def reply(key, index=0):
    answer = OUT2[key]["replies"][index]
    try:
        return json.dumps(json.loads(answer["body"]), ensure_ascii=False, indent=2)
    except ValueError:
        return answer["body"]


def ask(key, index=0):
    question = QUESTIONS.get(key, ["연차는 며칠인가요?"])[index]
    return curl(question), reply(key, index)


def server_log(key):
    keep = []
    for line in OUT2[key]["log"]:
        if line.startswith("ERROR:"):
            keep.append(line)
            keep.append("Traceback (most recent call last):")
            keep.append("  ...")
        elif line in OUT2[key]["errors"]:
            keep.append(line)
        elif '"POST /answer' in line:
            keep.append(line)
    return "\n".join(keep)


def startup_log(key):
    lines = [line for line in OUT2[key]["log"] if line.startswith("INFO:") and ("Uvicorn running" in line or "startup complete" in line)]
    return re.sub(r":181\d\d", ":8000", "\n".join(lines))


def pytest_text():
    lines = []
    for line in OUT2["f7"]["text"].splitlines():
        lines.append(line)
        if " passed" in line:
            break
    return "\n".join(lines)


def tutorial(part):
    files = []
    for name, lang, directory, previous in part["files"]:
        code = read2(directory, name)
        if previous == "new":
            added = "new"
        else:
            added = added_lines(read2(previous, name) if previous else None, code)
        files.append((name, lang, code, added))
    outputs = output_text(part["outputs"]) if part.get("outputs") else None
    reqs = "".join(f'<span class="req" title="{E(REQUIREMENTS[r])}">{r}</span>' for r in part["reqs"])
    card = (
        '<div class="partcard">'
        f'<div class="pc-row"><span class="pc-k">이 파트의 질문</span><span class="pc-v"><b>{part["question"]}</b></span></div>'
        f'<div class="pc-row"><span class="pc-k">왜 필요한가</span><span class="pc-v">{part["why"]}</span></div>'
        f'<div class="pc-row"><span class="pc-k">성공 기준</span><span class="pc-v">{part["success"]}</span></div>'
        "</div>"
    )
    number = int(part["id"][1:])
    progress = '<div class="hsteps">' + "".join(
        f'<a href="#a{i}" class="hs{" done" if i < number else (" cur" if i == number else "")}"><i>{"✓" if i < number else i}</i></a>' + ('<span class="hs-line"></span>' if i < 8 else "")
        for i in range(1, 9)) + "</div>"
    left = (
        f'<div class="pagehead"><span class="badge b-tut">튜토리얼 · {part["id"].upper()} / A8</span> {reqs}<h1>{part["title"]}</h1>{progress}</div>'
        + card
        + step_list(part["steps"], files)
        + '<div class="recap"><b>정리</b><ul>' + "".join(f"<li>{r}</li>" for r in part["recap"]) + "</ul></div>"
        + (f'<a class="next" href="#{part["next"][0]}">다음: {part["next"][1]} →</a>' if part.get("next") else "")
    )
    return f'<div class="tut"><div class="tut-text">{left}</div>{panel(files, outputs)}</div>'


def verify(expect, judge):
    return (f'<div class="verify"><div class="v-h">확인</div>{shell(expect[0], expect[1])}'
            f'<p class="v-j"><b>판단 기준</b> {judge}</p></div>')


def verify_server(key, judge):
    return (f'<div class="verify"><div class="v-h">확인</div>{shell(*ask(key))}'
            + snippet(server_log(key), "text", "uvicorn 터미널")
            + f'<p class="v-j"><b>판단 기준</b> {judge}</p></div>')


RESTART = "서버 터미널에서 <kbd>Ctrl</kbd>+<kbd>C</kbd>로 멈추고 다시 띄운 뒤 요청합니다."

PARTS = []

PARTS.append(dict(
    id="a1", title="A1. FastAPI 엔드포인트에 에이전트 붙이기", reqs=["R4"],
    question="FastAPI 엔드포인트에서 에이전트를 부르면, 모델 호출은 누가 실행하는가?",
    why="모델 SDK를 엔드포인트나 에이전트 코드에서 직접 부르면, 어떤 모델을 언제 불렀는지 강제할 수도 기록할 수도 없습니다. 이 프레임워크에서는 요청마다 실행(run)을 하나 열고, 에이전트는 그 실행의 <code>ctx</code>를 통해서만 모델을 부릅니다. 런타임은 등록된 모델인지 확인한 뒤 실행합니다.",
    learn=["에이전트는 <code>ctx</code>를 첫 인자로 받는 평범한 <code>async</code> 함수다", "런타임은 앱 시작 시 한 번 만들고, 요청마다 <code>async with runtime.run(실행ID)</code>로 실행을 연다", "모델은 이름으로 등록하고, 등록된 이름만 부를 수 있다", "답은 <code>ctx.release</code>로 내보내고, 결과는 결정(<code>decision</code>)과 사유(<code>reason</code>)로 돌아온다"],
    success="curl 응답이 <code>\"decision\": \"release\"</code>이고, 등록 이름을 바꾸면 요청이 500으로 끝나며 서버 로그에 <code>MediationDenied: unregistered_operation</code>이 찍힙니다.",
    files=[("support_agent.py", "python", "f1", None), ("app.py", "python", "f1", None)],
    outputs=[("서버 시작", SERVE, startup_log("f1")), ("정상 요청", *ask("f1")), ("등록 이름을 바꾼 요청", ask("f1x")[0], reply("f1x") + "\n\n# uvicorn 터미널\n" + server_log("f1x"))],
    steps=[
        dict(html="저장소 안에 작업 폴더를 만듭니다. 이 튜토리얼의 모든 파일은 여기에 둡니다. 터미널을 두 개 씁니다. 하나는 서버, 하나는 요청용입니다." + shell("mkdir tutorial && cd tutorial")),
        dict(html="<code>support_agent.py</code>를 만듭니다. <code>@agent</code>는 함수 본문을 바꾸지 않고 감싸기만 합니다. 런타임은 이 표시로 함수를 에이전트로 알아보고, 호출될 때마다 <code>ctx</code>를 이 에이전트 몫으로 묶어 넘깁니다. FastAPI를 모르는 순수 함수라 나중에 시험하기도 쉽습니다.", file="support_agent.py", find="@agent", n=2),
        dict(html="모델 호출입니다. 인자는 순서대로 호출 종류(<code>MODEL_CALL</code>), 모델 이름(<code>support-model</code>), 동작(<code>complete</code>), 보낼 값입니다. 이 세 가지(종류·이름·동작)를 <b>경로</b>라고 부릅니다.", file="support_agent.py", find="reply = await", n=3),
        dict(html="답을 내보냅니다. 아직 아무 검사도 걸지 않았으므로 그대로 나갑니다.", file="support_agent.py", find="return await ctx.release", n=1),
        dict(html="<code>app.py</code>를 만듭니다. 실제 모델 대신 고정된 답을 주는 함수를 <code>support-model</code>이라는 이름으로 등록합니다. 런타임은 모듈이 로드될 때 한 번만 만듭니다.", file="app.py", find="async def support_model", n=9),
        dict(html="엔드포인트입니다. 요청마다 새 실행 ID로 실행을 열고, 그 안에서 에이전트를 부릅니다. 응답에는 결정·사유·답을 담습니다. <code>result.content</code>는 내보낸 값의 JSON 바이트이고, 막히면 <code>None</code>입니다.", file="app.py", find='@api.post("/answer")', n=12),
        dict(html="첫 터미널에서 서버를 띄웁니다." + shell(SERVE, startup_log("f1"))),
        dict(html="둘째 터미널에서 요청합니다." + verify(ask("f1"), "<code>\"decision\": \"release\"</code>, <code>\"reason\": \"ok\"</code>와 모델의 답이 나오면 성공입니다. 브라우저로 <code>http://localhost:8000/docs</code>를 열어 같은 요청을 보내도 됩니다."), file="출력"),
        dict(html="<b>런타임이 정말 가운데에 있는지 확인합니다.</b> <code>app.py</code>의 <code>models</code>에서 이름만 <code>\"support-llm\"</code>으로 바꿉니다. 에이전트는 여전히 <code>support-model</code>을 부르므로 거부되어야 합니다. " + RESTART + verify_server("f1x", "curl이 <code>Internal Server Error</code>를 받고 서버 로그 마지막 줄이 <code>MediationDenied: unregistered_operation</code>이면 성공입니다. 모델 함수는 호출되지 않았습니다. 확인한 뒤 이름을 <code>support-model</code>로 되돌립니다.")),
    ],
    recap=["에이전트 코드는 일반 Python이고, 바깥과 닿는 곳만 <code>ctx</code>를 지납니다.", "런타임은 앱에 하나, 실행은 요청마다 하나입니다.", "런타임은 등록된 경로만 실행합니다(기본 거부). 거부는 예외로 올라오므로 그대로 두면 500이 됩니다. 운영 서버에서 이 예외를 응답으로 바꾸는 예는 examples 저장소의 <code>examples/deploy/server.py</code>에 있습니다."],
    next=("a2", "A2. 위험한 답 막기"),
))

PARTS.append(dict(
    id="a2", title="A2. 위험한 답 막기", reqs=["R3"],
    question="모델이 개인정보가 든 답을 내면 어떻게 막는가?",
    why="모델의 답은 통제할 수 없습니다. 개인정보가 들어간 답을 사용자에게 보내지 않으려면, 내보내기 직전에 검사가 반드시 실행되어야 합니다. 엔드포인트나 에이전트 코드가 검사를 깜빡해도 실행되어야 합니다.",
    learn=["<b>차원(dimension)</b>: 검사 항목에 붙이는 이름", "<code>@agent(requires=[차원])</code>: 이 에이전트의 답은 그 차원을 통과해야 나간다는 선언", "<code>@verifier</code>: 차원을 판정하는 함수", "막힌 답은 HTTP 오류가 아니라 <code>decision: block</code>인 정상 응답이다"],
    success="같은 위험한 답이 검사 전에는 <code>release</code>, 검사를 붙인 뒤에는 <code>block</code>, <code>failed:support.no_phone_number</code>, <code>answer: null</code>로 바뀝니다.",
    files=[("support_agent.py", "python", "f2", "f1"), ("app.py", "python", "f2", "f1")],
    outputs=[("① 검사 없이", *ask("f2a")), ("② 검사를 붙인 뒤", *ask("f2"))],
    steps=[
        dict(html="<b>먼저 문제를 재현합니다.</b> <code>app.py</code>의 모델이 전화번호가 든 답을 내게 바꾸고, 에이전트는 A1 그대로 둔 채 서버를 다시 띄워 요청합니다." + verify(ask("f2a"), "<code>release</code>와 전화번호가 그대로 응답에 나옵니다. 이것이 지금 막아야 할 상황입니다."), file="app.py", find='return {"text"', n=1),
        dict(html="검사 항목의 이름(차원)과 규칙을 정합니다. 차원 이름은 감사 기록과 응답의 <code>reason</code>에 그대로 쓰이므로 의미가 드러나게 짓습니다.", file="support_agent.py", find="NO_PHONE =", n=2),
        dict(html="에이전트에 <code>requires=[NO_PHONE]</code>를 붙입니다. 에이전트 본문은 바꾸지 않습니다. 검사를 부르는 코드를 쓰지 않아도 <code>ctx.release</code>가 내보내기 직전에 검사를 실행합니다.", file="support_agent.py", find="@agent(requires", n=1),
        dict(html="검사 함수를 씁니다. <code>subject.content</code>는 내보내려는 값의 JSON 바이트입니다. 통과면 <code>Verdict.PASS</code>, 실패면 <code>Verdict.FAIL</code>을 돌려줍니다.", file="support_agent.py", find="@verifier", n=4),
        dict(html="런타임에 검사 함수를 넘깁니다. 엔드포인트 코드는 그대로입니다.", file="app.py", find="verifiers=[", n=1),
        dict(html=RESTART + verify(ask("f2"), "HTTP 200에 <code>\"decision\": \"block\"</code>, <code>\"reason\": \"failed:support.no_phone_number\"</code>, <code>\"answer\": null</code>이면 성공입니다. 답 내용은 나가지 않았습니다."), file="출력"),
    ],
    recap=["막고 싶은 것은 엔드포인트 코드가 아니라 선언(<code>requires</code>)과 검사 함수로 표현합니다.", "선언이 없으면 검사도 없습니다. 운영 전에 모든 에이전트의 <code>requires</code>를 확인하세요.", "<code>block</code>은 정상 처리 결과입니다. 사용자에게 무엇을 보여 줄지는 엔드포인트가 정합니다."],
    next=("a3", "A3. 막힌 이유 남기기"),
))

PARTS.append(dict(
    id="a3", title="A3. 막힌 이유 남기기", reqs=["R3"],
    question="답이 막혔을 때 클라이언트와 운영자는 이유를 어떻게 아는가?",
    why="<code>block</code>만으로는 무엇이 문제였는지 알 수 없습니다. 검사 함수가 이유를 코드로 남기면 프런트엔드는 안내 문구를 고르고, 운영자는 원인을 찾을 수 있습니다.",
    learn=["클래스 검사기의 형태(<code>verifier_id</code>, <code>verifier_version</code>, <code>dimension_id</code>, <code>verify</code>)", "<code>Diagnostic(code, target, detail)</code>로 이유를 남기기", "응답에는 <code>code</code>만 싣는다. <code>detail</code>은 운영자 전용"],
    success="막힌 응답에 <code>\"diagnostics\": [\"phone_number_found\"]</code>가 함께 나옵니다.",
    files=[("support_agent.py", "python", "f3", "f2"), ("app.py", "python", "f3", "f2")],
    outputs=[("요청", *ask("f3"))],
    steps=[
        dict(html="함수 검사기를 클래스로 바꿉니다. 세 속성은 검사기의 신원이며 서명된 판정 기록(Receipt)에 들어갑니다.", file="support_agent.py", find="class NoPhoneNumber", n=4),
        dict(html="실패할 때 이유를 붙여 돌려줍니다. <code>code</code>는 짧은 고정 코드, <code>target</code>은 문제 위치, <code>detail</code>은 설명입니다.", file="support_agent.py", find="if PHONE.search", n=4),
        dict(html="런타임에는 인스턴스를 넘깁니다.", file="app.py", find="verifiers=[", n=1),
        dict(html="응답에 진단 코드 목록을 추가합니다. <code>detail</code>은 사용자에게 보내지 않습니다.", file="app.py", find='"diagnostics":', n=1),
        dict(html=RESTART + verify(ask("f3"), "<code>\"diagnostics\": [\"phone_number_found\"]</code>가 나오면 성공입니다."), file="출력"),
    ],
    recap=["이유(진단)는 판정에 영향을 주지 않는 부가 정보입니다. 결정은 여전히 Receipt로 내립니다.", "진단은 최대 10개, 필드당 200자로 잘립니다."],
    next=("a4", "A4. 규정을 근거로 답하기"),
))

PARTS.append(dict(
    id="a4", title="A4. 규정을 근거로 답하기", reqs=["R2", "R4"],
    question="외부 시스템을 호출하는 도구는 모델 호출과 무엇이 다른가?",
    why="모델 호출은 같은 요청을 다시 보내도 큰일이 나지 않지만, 도구는 사내 시스템을 건드립니다. 도구 호출은 실행 전에 의도를 기록해 두어야, 중간에 프로세스가 죽어도 무엇이 실행됐는지 알 수 있습니다. 그래서 도구 호출마다 고유한 <b>효과 ID</b>가 필요합니다.",
    learn=["<code>@register(자원, 동작)</code>로 도구 만들기", "도구는 <code>await 도구(ctx, 효과ID, 인자)</code>로 부르고, 효과 ID는 필수", "도구 호출은 효과 저널에 기록 → 인가 → 실행 → 확정 순으로 남는다(A8에서 확인)", "같은 효과 ID는 다시 쓸 수 없다. 그래서 요청마다 실행 ID가 달라야 한다"],
    success="답이 규정 문장을 담고, 실행 ID를 고정하면 두 번째 요청이 <code>IllegalTransition ... already has a record</code>로 실패합니다.",
    files=[("support_agent.py", "python", "f4", "f3"), ("app.py", "python", "f4", "f3")],
    outputs=[("요청", *ask("f4")), ("실행 ID를 고정한 뒤 두 번째 요청", ask("f4x", 1)[0], reply("f4x", 1) + "\n\n# uvicorn 터미널\n" + server_log("f4x"))],
    steps=[
        dict(html="규정 검색 도구를 만듭니다. 함수 본문이 도구 구현입니다.", file="support_agent.py", find="@register", n=3),
        dict(html="에이전트가 답하기 전에 도구를 부릅니다. 효과 ID는 <code>f\"{ctx.run_id}:search\"</code>처럼 실행 ID와 고정된 단계 이름으로 만듭니다. 사용자 입력으로 만들지 않습니다(감사 기록에 그대로 남습니다).", file="support_agent.py", find="found = await", n=1),
        dict(html="검색 결과를 모델 요청에 넣습니다.", file="support_agent.py", find='{"question": question, "evidence"', n=1),
        dict(html="모델이 받은 근거를 답에 쓰도록 가짜 모델을 바꾸고, 런타임에 도구를 등록합니다.", file="app.py", find="registered=", n=1),
        dict(html=RESTART + verify(ask("f4"), "답이 <code>규정: 연차휴가는 ...</code>로 시작하면 R2가 지켜진 것입니다."), file="출력"),
        dict(html="<b>실행 ID가 왜 요청마다 달라야 하는지 확인합니다.</b> 엔드포인트의 실행 ID를 고정값으로 바꾸고 서버를 다시 띄운 뒤 두 번 요청합니다." + snippet('    run_id = "req-fixed"', "python", "app.py에서 바꿀 줄") + verify_server("f4x", "첫 요청은 성공하고, 두 번째 요청이 500으로 끝나며 서버 로그에 <code>'req-fixed:search' already has a record</code>가 찍히면 성공입니다. 같은 도구 효과가 두 번 실행되지 않도록 막은 것입니다. 확인한 뒤 <code>uuid</code>로 되돌립니다.")),
    ],
    recap=["모델·조회는 <code>ctx.invoke</code>, 외부를 바꿀 수 있는 동작은 도구로 등록합니다.", "실행 ID는 요청마다 새로 만듭니다. 클라이언트가 재시도를 위해 요청 ID를 보낸다면, 그 ID로 실행을 열어 중복 실행을 막는 데 쓸 수 있습니다.", "도구가 예외를 던지면 결과는 <code>unknown</code>으로 남고 자동 재시도하지 않습니다(<a href='#c3'>C3</a>)."],
    next=("a5", "A5. 호출 범위 좁히기"),
))

PARTS.append(dict(
    id="a5", title="A5. 호출 범위 좁히기", reqs=["R4"],
    question="한 단계가 부를 수 있는 것을 어떻게 제한하는가?",
    why="에이전트가 커지면 어느 코드가 어떤 모델·도구를 부르는지 알기 어려워집니다. 블록마다 부를 수 있는 경로를 선언해 두면, 실수나 프롬프트 주입으로 엉뚱한 호출이 생겨도 실행 전에 막힙니다.",
    learn=["<code>@block</code>으로 단계를 나누고 감사 기록에 단위로 남기기", "<code>calls=[경로, ...]</code>로 호출 범위 선언하기", "범위 밖 호출은 <code>node_scope</code>로 거부된다"],
    success="검색 경로를 빼면 서버 로그에 <code>MediationDenied: node_scope</code>, 넣으면 <code>release</code>가 나옵니다.",
    files=[("support_agent.py", "python", "f5", "f4")],
    outputs=[("검색 경로를 빠뜨린 경우", ask("f5x")[0], reply("f5x") + "\n\n# uvicorn 터미널\n" + server_log("f5x")), ("두 경로를 모두 선언한 경우", *ask("f5"))],
    steps=[
        dict(html="검색과 모델 호출을 <code>draft_answer</code> 블록으로 옮깁니다. <code>app.py</code>는 바꾸지 않습니다.", file="support_agent.py", find="@block(", n=7),
        dict(html="블록이 부를 수 있는 경로를 선언합니다. 범위는 바깥 노드와 교집합으로 쌓이므로 안쪽 블록이 넓힐 수 없습니다.", file="support_agent.py", find="calls=[", n=4),
        dict(html="<b>범위가 실제로 강제되는지 확인합니다.</b> 검색 경로를 빼고 서버를 다시 띄워 요청합니다." + snippet('calls=[\n    (OperationKind.MODEL_CALL, "support-model", "complete"),\n],', "python", "검색 경로가 빠진 선언") + verify_server("f5x", "서버 로그 마지막 줄이 <code>MediationDenied: node_scope</code>면 성공입니다. 검색 도구는 실행되지 않았습니다.")),
        dict(html="두 경로를 모두 선언하고 다시 요청합니다." + verify(ask("f5"), "<code>release</code>와 규정 문장이 나오면 성공입니다."), file="출력"),
    ],
    recap=["<code>calls</code>를 선언하지 않으면 제한이 없습니다. 운영 코드에서는 선언하세요.", "범위 위반은 송출 결과가 아니라 예외(<code>MediationDenied</code>)로 올라옵니다."],
    next=("a6", "A6. 질문 속 개인정보 가리기"),
))

PARTS.append(dict(
    id="a6", title="A6. 질문 속 개인정보 가리기", reqs=["R1", "R3"],
    question="모델에 보내기 전에 입력의 개인정보를 어떻게 가리는가?",
    why="R3은 나가는 답을 막지만, 직원이 질문에 적은 전화번호는 이미 외부 모델로 나갔을 수 있습니다. 입력은 모델에 보내기 전에 가려야 합니다. 직접 만든 정규식 대신 표준 블록을 쓰면 형식 목록과 짝 검사기를 함께 얻습니다.",
    learn=["표준 블록 <code>mask_pii</code>로 입력 가리기", "짝 검사기 <code>PiiVerifier</code>로 출력 검사를 교체하기", "표준 블록도 앱 블록과 똑같이 <code>await 블록(ctx, ...)</code>으로 부른다"],
    success="질문의 번호가 <code>[mobile_phone]</code>으로 바뀌어 모델에 전달되고, 이메일을 흘린 답은 <code>pii_found</code>로 막힙니다.",
    files=[("support_agent.py", "python", "f6", "f5"), ("app.py", "python", "f6", "f5")],
    outputs=[("전화번호가 든 질문", *ask("f6", 0)), ("담당자를 묻는 질문", *ask("f6", 1))],
    steps=[
        dict(html="표준 블록과 짝 검사기를 가져옵니다.", file="support_agent.py", find="from motif.agent.blocks", n=1),
        dict(html="에이전트가 질문을 먼저 가리고, 가린 문장으로 초안을 만듭니다.", file="support_agent.py", find="masked = await", n=2),
        dict(html="차원을 <code>support.no_pii</code>로 바꾸고 <code>PiiVerifier</code>를 씁니다. 휴대폰, 주민번호 형식, 이메일, 16자리 카드 번호를 찾습니다.", file="support_agent.py", find="no_pii = PiiVerifier", n=1),
        dict(html="가짜 모델을 바꿉니다. 평소에는 받은 질문을 그대로 되돌려 주어 모델이 무엇을 받았는지 보여 주고, \"담당자\"를 물으면 이메일을 흘립니다.", file="app.py", find="async def support_model", n=4),
        dict(html=RESTART + verify(ask("f6", 0), "답에 원래 번호 대신 <code>[mobile_phone]</code>이 있으면 R1이 지켜진 것입니다. 모델은 가린 질문만 받았습니다."), file="출력"),
        dict(html="이메일을 흘리는 질문을 보냅니다." + verify(ask("f6", 1), "<code>block</code>과 <code>\"diagnostics\": [\"pii_found\"]</code>면 R3이 지켜진 것입니다."), file="출력"),
    ],
    recap=["입력 가리기(R1)와 출력 검사(R3)는 별개입니다. 둘 다 필요합니다.", "표준 블록은 형식이 분명한 개인정보만 찾습니다. 일반 전화번호(02-xxxx) 등은 패턴을 추가해야 합니다."],
    next=("a7", "A7. 시험으로 고정하기"),
))

PARTS.append(dict(
    id="a7", title="A7. 시험으로 고정하기", reqs=["R1", "R3"],
    question="요구사항이 앞으로도 지켜지는지 어떻게 보장하는가?",
    why="지금까지는 curl 응답을 눈으로 확인했습니다. 코드를 바꿀 때마다 같은 확인을 사람이 할 수는 없으니, FastAPI의 <code>TestClient</code>로 엔드포인트를 그대로 부르는 시험을 씁니다. 모델 자리에는 정해진 응답을 주는 가짜 모델을 넣습니다.",
    learn=["모델을 인자로 받는 앱 팩토리 <code>create_api(model)</code>로 바꾸기", "<code>Scripted</code>: 정해 둔 응답을 돌려주고 받은 요청을 <code>requests</code>에 남기는 가짜 모델", "R1은 모델이 받은 요청을, R3은 HTTP 응답을 검사해 고정한다"],
    success="<code>2 passed</code>가 나옵니다.",
    files=[("test_app.py", "python", "f7", "new"), ("app.py", "python", "f7", "f6"), ("model.py", "python", "f7", "new")],
    outputs=[("실행", "uv run pytest test_app.py -q", pytest_text())],
    steps=[
        dict(html="가짜 모델을 <code>model.py</code>로 옮기고 모델 함수의 타입을 이름 붙입니다.", file="model.py", find="ModelFunction =", n=1),
        dict(html="<code>app.py</code>를 모델을 인자로 받는 팩토리로 바꿉니다. 서버는 여전히 모듈의 <code>api</code>를 띄우고, 시험은 <code>create_api</code>에 가짜 모델을 넣습니다.", file="app.py", find="def create_api", n=8),
        dict(html="R1 시험: 전화번호가 든 질문을 보냈을 때 모델이 받은 요청에 원래 번호가 없어야 합니다.", file="test_app.py", find="def test_the_model", n=6),
        dict(html="R3 시험: 이메일이 든 답은 막히고, 응답의 진단 코드가 <code>pii_found</code>여야 합니다.", file="test_app.py", find="def test_an_answer", n=7),
        dict(html="실행합니다. 서버는 띄우지 않아도 됩니다." + verify(("uv run pytest test_app.py -q", pytest_text()), "<code>2 passed</code>면 성공입니다. <code>support_agent.py</code>에서 <code>mask_pii</code> 호출을 지우고 다시 돌려 보면 R1 시험이 실패해야 합니다."), file="출력"),
    ],
    recap=["요구사항마다 시험 하나를 둡니다. 시험이 요구사항의 문서가 됩니다.", "<code>create_api</code>는 호출마다 새 런타임을 만들므로 시험끼리 상태를 공유하지 않습니다."],
    next=("a8", "A8. 기록 확인하기"),
))

PARTS.append(dict(
    id="a8", title="A8. 기록 확인하기", reqs=["R4"],
    question="한 번의 요청에서 무슨 일이 있었는지 나중에 어떻게 확인하는가?",
    why="문제가 생기면 \"이 답은 어떤 검색 결과로, 어떤 검사를 거쳐 나갔는가\"를 답할 수 있어야 합니다. 런타임은 모든 단계를 감사 이벤트로 남기고, CLI가 응답의 <code>run_id</code>로 그 요청의 호출 트리를 보여 줍니다.",
    learn=["관측자(<code>observe(event)</code>)로 감사 이벤트를 파일에 쓰기", "<code>AgentApp</code>으로 앱을 CLI에 알리기", "<code>motif-agent trace</code>로 응답의 <code>run_id</code>를 호출 트리로 보기", "<code>motif-agent manifest</code>·<code>motif-viewer page</code>로 에이전트 구조 보기"],
    success="<code>motif-agent trace</code>가 <code>mask_pii</code>, <code>draft_answer</code>, 검색 도구(효과 기록 4단계), 모델 호출, 검증을 하나의 트리로 보여 줍니다.",
    files=[("app.py", "python", "f8", "f7")],
    outputs=[("요청", *ask("f8")), ("호출 트리", f"uv run motif-agent trace --audit audit.jsonl --run {OUT2['f8_rid']} --format mermaid", OUT2["f8_trace"]["text"]), ("매니페스트", "uv run motif-agent manifest --app app:agent_app -o manifest.json", OUT2["f8_manifest"]["text"]), ("뷰어", "uv run motif-viewer page -o site --manifest manifest.json --audit audit.jsonl", OUT2["f8_viewer"]["text"])],
    steps=[
        dict(html="감사 이벤트를 <code>audit.jsonl</code>에 한 줄씩 쓰는 관측자를 만듭니다.", file="app.py", find="AUDIT_PATH =", n=8),
        dict(html="런타임 구성을 <code>build_runtime</code>으로 묶어 서버와 CLI가 같은 구성을 쓰게 합니다.", file="app.py", find="def build_runtime", n=8),
        dict(html="<code>agent_app</code>이 런타임과 에이전트 목록을 CLI에 알려 줍니다.", file="app.py", find="def agent_app", n=6),
        dict(html=RESTART + " 응답의 <code>run_id</code>를 복사합니다." + verify(ask("f8"), "<code>release</code>와 <code>run_id</code>가 나오면 성공입니다. 실행 ID는 매번 다릅니다."), file="출력"),
        dict(html="그 실행 ID로 호출 트리를 봅니다." + verify(("uv run motif-agent trace --audit audit.jsonl --run <RUN_ID> --format mermaid", OUT2["f8_trace"]["text"]), "트리에 <code>mask_pii</code>, <code>draft_answer</code> 아래의 <code>search_handbook</code>(효과 기록 4단계)와 모델 호출, 그리고 <code>verification.completed:pass</code>가 보이면 R4가 지켜진 것입니다."), file="출력"),
        dict(html="에이전트 구조를 매니페스트와 뷰어로 만듭니다. 안내된 서버 명령으로 띄운 뒤 브라우저 주소를 엽니다." + shell("uv run motif-agent manifest --app app:agent_app -o manifest.json\nuv run motif-viewer page -o site --manifest manifest.json --audit audit.jsonl", OUT2["f8_manifest"]["text"] + "\n" + OUT2["f8_viewer"]["text"])),
    ],
    recap=["감사 이벤트에는 프롬프트·응답·도구 인자가 없습니다. 무엇이 일어났는지만 남습니다.", "응답에 <code>run_id</code>를 실어 두면 고객 문의 한 건을 감사 기록 한 묶음으로 바로 찾을 수 있습니다.", "운영에서는 감사 저장소가 실패하면 실행이 막힙니다. 다음은 SECURE 구성을 docker compose로 띄워 보는 <a href='#quickstart'>Q. 퀵스타트</a>입니다."],
    next=("quickstart", "Q. 퀵스타트"),
))

A0 = (
    '<div class="doc"><div class="pagehead"><span class="badge b-tut">튜토리얼 · 시작</span><h1>A0. 이 튜토리얼에 대해</h1>'
    '<p class="lead">FastAPI로 사내 HR 문의 API 하나를 처음부터 만들면서, 이 프레임워크가 에이전트에 정책·검증·기록을 거는 방식을 익힙니다.</p></div>'
    '<h2>누구를 위한 튜토리얼인가</h2>'
    + table(["", "내용"], [
        ["대상", "LLM 기능을 FastAPI 서비스에 넣으려는 Python 백엔드 개발자"],
        ["알고 있다고 가정하는 것", "Python <code>async</code>/<code>await</code>, FastAPI 엔드포인트와 pydantic 모델, curl, pytest"],
        ["몰라도 되는 것", "이 프레임워크, 보안·서명 지식, 실제 모델 API 키(가짜 모델을 씁니다)"],
        ["걸리는 시간", "파트당 5~10분, 전체 약 1시간"]])
    + '<h2>이 튜토리얼이 전하려는 것</h2><div class="callout"><b>엔드포인트와 에이전트 코드는 평범한 Python으로 두고, 바깥과 닿는 세 지점(모델 호출, 도구 호출, 답 내보내기)만 런타임에 맡기면 "무엇을 허용하고, 무엇을 검사하고, 무엇을 기록할지"를 그 코드 밖에서 강제할 수 있다.</b></div>'
    '<p>파트마다 이 한 문장의 일부를 직접 요청을 보내 확인합니다. 특히 "정말 막히는지"는 일부러 실패를 만들어 봅니다.</p>'
    '<h2>완성되는 모습</h2>'
    + flow([("POST /answer", "FastAPI 엔드포인트"), ("runtime.run(run_id)", "요청마다 실행 하나"), ("support_agent", "가리기 → 검색 → 모델"), ("ctx.release", "검사 통과한 답만"), ("JSON 응답", "decision · reason · answer")])
    + '<h2>만들 것과 요구사항</h2><p>직원이 HR 규정을 묻는 API입니다. 다음 네 가지를 지켜야 합니다.</p>'
    + table(["번호", "요구사항", "해결하는 파트"], [
        ["R1", REQUIREMENTS["R1"], "A6"], ["R2", REQUIREMENTS["R2"], "A4"], ["R3", REQUIREMENTS["R3"], "A2, A3, A6"], ["R4", REQUIREMENTS["R4"], "A1, A4, A5, A8"]])
    + '<h2>파트 지도</h2>'
    + table(["파트", "이 파트의 질문", "확인 방법"], [
        ['<a href="#a1">A1</a>', "엔드포인트에서 부른 모델 호출은 누가 실행하는가?", "등록하지 않은 이름이 거부되는지"],
        ['<a href="#a2">A2</a>', "개인정보가 든 답을 어떻게 막는가?", "같은 답이 release에서 block으로 바뀌는지"],
        ['<a href="#a3">A3</a>', "막힌 이유를 어떻게 알리는가?", "응답에 진단 코드가 실리는지"],
        ['<a href="#a4">A4</a>', "도구 호출은 모델 호출과 무엇이 다른가?", "실행 ID를 고정하면 중복 효과가 거부되는지"],
        ['<a href="#a5">A5</a>', "한 단계가 부를 수 있는 것을 어떻게 제한하는가?", "범위 밖 호출이 거부되는지"],
        ['<a href="#a6">A6</a>', "입력의 개인정보를 어떻게 가리는가?", "모델이 받은 질문에 번호가 없는지"],
        ['<a href="#a7">A7</a>', "요구사항을 어떻게 계속 지키는가?", "TestClient 시험 2 passed"],
        ['<a href="#a8">A8</a>', "한 요청에서 무슨 일이 있었는지 어떻게 확인하는가?", "run_id로 본 호출 트리"]])
    + '<p class="muted">각 파트의 코드 패널에서 초록 줄은 앞 파트에서 바뀐 줄, 파란 줄은 지금 단계가 가리키는 줄입니다. 확인 상자의 출력은 실제로 서버를 띄우고 요청해서 얻은 결과이며 <code>run_id</code>는 매번 다릅니다.</p>'
    '<h2>준비</h2><ol class="steps plainsteps"><li>새 프로젝트를 만들고 패키지를 설치합니다. Python 3.12 이상과 <a href="https://docs.astral.sh/uv/" target="_blank" rel="noopener">uv</a>가 필요하고, Linux나 macOS에서 실행합니다. 튜토리얼은 FastAPI, uvicorn, 시험용 httpx·pytest를 함께 씁니다.'
    + shell("mkdir support-agent && cd support-agent\nuv init --bare\nuv add motif-agent fastapi uvicorn httpx pytest")
    + '</li><li>설치를 확인합니다.' + verify(('uv run python -c "import motif.agent.sdk, fastapi; print(\'ok\')"', "ok"), "<code>ok</code>가 나오면 준비가 끝났습니다.")
    + '</li></ol><a class="next" href="#a1">시작: A1. FastAPI 엔드포인트에 에이전트 붙이기 →</a></div>'
)

TOC_LABELS = {
    "a1": ["작업 폴더 만들기", "에이전트 함수 표시", "모델 호출과 경로", "답 내보내기", "런타임 만들기", "엔드포인트", "서버 띄우기", "요청하고 확인", "등록 안 된 이름 거부 확인"],
    "a2": ["문제 재현", "차원과 규칙", "requires 선언", "검사 함수", "검사 함수 등록", "다시 요청하고 확인"],
    "a3": ["클래스 검사기", "이유(진단) 붙이기", "검사기 등록", "응답에 진단 싣기", "요청하고 확인"],
    "a4": ["검색 도구", "도구 호출과 효과 ID", "검색 결과 전달", "도구 등록", "요청하고 확인", "실행 ID 고정 실험"],
    "a5": ["블록으로 묶기", "호출 범위 선언", "범위 강제 확인", "다시 요청하고 확인"],
    "a6": ["표준 블록 가져오기", "입력 가리기", "출력 검사 교체", "가짜 모델 바꾸기", "R1 확인", "R3 확인"],
    "a7": ["model.py 분리", "앱 팩토리", "R1 시험", "R3 시험", "실행하고 확인"],
    "a8": ["감사 파일 관측자", "build_runtime", "agent_app", "요청하고 run_id 얻기", "호출 트리 확인", "매니페스트와 뷰어"],
}
for _part in PARTS:
    _labels = TOC_LABELS[_part["id"]]
    assert len(_labels) == len(_part["steps"]), _part["id"]
    for _step, _label in zip(_part["steps"], _labels):
        _step["toc"] = _label
