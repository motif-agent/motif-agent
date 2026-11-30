import base64

EVD = os.path.join(S, "evaldemo")


def image(name, alt, caption):
    data = base64.b64encode(open(os.path.join(S, name), "rb").read()).decode()
    return f'<figure class="shot"><img src="data:image/jpeg;base64,{data}" alt="{E(alt)}" loading="lazy"><figcaption>{caption}</figcaption></figure>'


def keypoint(text):
    return f'<p class="thesis">{text}</p>'


def report_excerpt(path, metrics):
    lines = open(path, encoding="utf-8").read().splitlines()
    cut = next(i for i, l in enumerate(lines) if l.startswith("## 요구사항"))
    head_lines = lines[:cut]
    kept = [l for l in head_lines if l.startswith("# ") or l.startswith("|---") or l.startswith("| 지표") or any(l.startswith(f"| {m} |") for m in metrics)]
    tail = lines[cut:]
    return "\n".join(kept[:1] + ["", "## 지표 (일부)"] + kept[1:] + [""] + tail).strip()


def report_view(path):
    lines = open(path, encoding="utf-8").read().splitlines()
    metrics = {}
    for line in lines:
        m = re.match(r"^\| (\w+) \| (.+) \|$", line)
        if m and m.group(1) in KEY_METRICS:
            metrics[m.group(1)] = m.group(2)
    reqs = [l for l in lines if re.match(r"^\| R\d", l)]
    fails = [l[2:] for l in lines if l.startswith("- ") and "(runtime)" in l]
    gate_i = next(i for i, l in enumerate(lines) if l.startswith("## 게이트"))
    gate = " ".join(l.strip("*- ") for l in lines[gate_i + 1:] if l.strip())
    blocked = "차단" in gate
    cells = "".join(f'<div class="stat"><span>{k}</span><b>{metrics[k]}</b></div>' for k in KEY_METRICS if k in metrics)
    req_rows = "".join(f"<tr><td>{c[0]}</td><td>{c[1]}</td><td>{c[2]}</td></tr>" for c in ([x.strip() for x in r.strip("|").split("|")] for r in reqs))
    return ('<div class="report"><div class="rp-head"><b>평가 리포트 · support</b>'
            f'<span class="tag {"t-bad" if blocked else "t-ok"}">게이트 {E(gate)}</span></div>'
            f'<div class="rp-stats">{cells}</div>'
            f'<table class="trace"><thead><tr><th>요구사항</th><th>케이스</th><th>통과</th></tr></thead><tbody>{req_rows}</tbody></table>'
            + ('<p class="rp-fail"><b>실패</b> ' + " · ".join(f"<code>{E(f)}</code>" for f in fails) + "</p>" if fails else '<p class="rp-fail"><b>실패</b> 없음</p>')
            + "</div>")


def golden_view():
    rows = [json.loads(l) for l in open(os.path.join(EVD, "golden.jsonl"), encoding="utf-8") if l.strip()]
    return snippet("\n\n".join(json.dumps(r, ensure_ascii=False, indent=2) for r in rows), "text", "golden.jsonl · 실제 파일은 케이스 하나가 한 줄입니다")


KEY_METRICS = ["case_count", "runtime_pass_rate", "execution_failures", "duplicate_effect_count"]

VIEWER = doc("tool", "운영", "뷰어로 구조 보고 실행해 보기", "에이전트의 선언된 구조를 그래프로 보고, 같은 화면에서 개발용 런타임으로 에이전트를 실행해 봅니다. 실행 기록은 추적 도구에서 봅니다.",
    "<h2>띄우는 법</h2>"
    + "<p>A8의 <code>app.py</code>를 그대로 씁니다. <code>motif-agent dev</code>가 뷰어 페이지를 로컬에서 띄우고, <code>.py</code> 파일을 저장하면 그래프를 다시 그립니다.</p>"
    + shell("uv run motif-agent dev --app app:agent_app",
            "agent viewer: http://127.0.0.1:8000/index.html?manifest=manifest.json&watch=1&run=run&token=<token>\nruns use the development runtime; press Ctrl+C to stop")
    + "<p>출력된 주소를 그대로 엽니다. 주소의 <code>token</code>은 서버를 시작할 때마다 새로 만들어지며, 이 값이 없는 실행 요청은 거부됩니다. 아래 화면은 A8 앱으로 실제로 만든 것입니다.</p>"
    + "<h2>화면 1. 선언된 구조</h2>"
    + image("viewer_1.jpg", "뷰어의 구조 그래프", "에이전트 → 블록 → 도구·모델 슬롯. 실선은 확정 호출, 점선 테두리는 교체 가능한 슬롯, 오른쪽은 매니페스트 개요와 정책입니다.")
    + table(["표시", "뜻"], [["실선 테두리", "코드로 정해진 노드(에이전트·블록·등록 함수)"], ["점선 테두리", "슬롯: 런타임에 등록한 모델·도구·검증기 구현. 교체 가능"], ["Core · release gate", "송출 판정. 교체 불가"]])
    + "<h2>화면 2. 에이전트 실행해 보기</h2>"
    + image("viewer_2.jpg", "에이전트 상세의 실행 패널", "<code>support_agent</code>를 두 번 실행한 화면. 첫 질문은 송출되고, 담당자 메일을 묻는 두 번째 질문은 검증기 <code>support.no_pii</code>가 실패해 <code>block</code>됩니다.")
    + "<p>에이전트 노드를 고르면 입력 목록과 JSON 입력란이 나옵니다. 실행은 매번 새 프로세스의 <code>motif-agent run --json</code>으로 하므로 정책·검증기·송출 게이트가 명령줄과 똑같이 적용됩니다. 결과에는 결정, 사유, 출력, 진단 코드, <code>run_id</code>가 나오고, 감사 로그에 있으면 <code>trace_id</code>도 나옵니다.</p>"
    + "<h2>실행 안을 보려면</h2><ul class='plain'>"
    "<li><b>터미널에서:</b> 결과의 <code>run_id</code>로 <code>motif-agent trace --audit audit.jsonl --run &lt;RUN_ID&gt;</code>(A8).</li>"
    "<li><b>추적 백엔드에서:</b> <a href=\"#e3\">OpenTelemetry</a> 브리지를 켜면 결과의 <code>trace_id</code>로 span 트리를 엽니다. 뷰어는 실행 기록을 그리지 않습니다.</li></ul>"
    + "<h2>알아둘 점</h2><ul class='plain'>"
    "<li><b>개발용 전용:</b> posture가 개발용이 아닌 런타임이면 <code>dev</code>가 시작하지 않고, loopback 주소에만 띄웁니다.</li>"
    "<li><b>한 번에 하나:</b> 실행 중에 다시 누르면 거부됩니다. 한 실행은 <code>--timeout</code>(기본 300초)을 넘기지 못합니다.</li>"
    "<li><b>실제 모델 대신 녹화본:</b> <code>--replay DIR</code>을 주면 모든 실행이 녹화본으로 답합니다.</li>"
    "<li><b>블록 카탈로그:</b> 앱 정의에 <code>catalog=standard_blocks()</code>를 넘기면 표준 블록 25종이 함께 보입니다.</li>"
    "<li><b>실행 없이 공유할 때:</b> <code>motif-agent manifest --app app:agent_app -o manifest.json</code> 뒤에 <code>motif-viewer page -o site --manifest manifest.json</code>로 정적 페이지를 만듭니다. 이 페이지에는 실행 패널이 없습니다.</li></ul>"
    + "<h2>프레임워크 없이 쓰기: motif-viewer</h2>"
    + "<p><a href=\"https://github.com/motif-agent/motif-viewer\" target=\"_blank\" rel=\"noopener\"><code>motif-viewer</code></a>는 별도 저장소의 패키지(<code>pip install motif-viewer</code>)이고 motif-agent를 설치하면 함께 설치됩니다. 런타임 없이 일반 함수에 표시용 데코레이터만 붙이면 구조 그래프를 봅니다. 정책·슬롯 정보와 실행 패널은 없습니다.</p>"
    + snippet('from motif.viewer import agent, model, step, tool\n\n\n@tool\ndef search(query: str) -> list[str]: ...\n\n\n@model(name="claude-sonnet")\ndef llm(prompt: str) -> str: ...\n\n\n@step\ndef draft(question: str) -> str:\n    return llm(f"{question} {search(question)}")\n\n\n@agent(description="질문에 답한다")\ndef rag(question: str) -> str:\n    return draft(question)', "python", "my_agent.py")
    + shell("motif-viewer dev my_agent:rag --port 8000")
    + "<p><code>dev</code>는 파일이 바뀔 때마다 매니페스트를 다시 만들고 뷰어가 1초마다 다시 읽습니다.</p>")

EVAL = doc("tool", "운영", "실행 평가와 회귀 확인하기", "런타임은 요청 하나를 막고, 평가는 코드 변경이 요구사항을 깨뜨렸는지 잡습니다. 별도 저장소 motif-evaluation이 감사 로그를 읽어 골든셋 기준으로 채점하고, 게이트로 배포를 막습니다.",
    keypoint("흐름: <b>실행 기록</b> → <b>골든셋으로 채점</b>(run) → <b>게이트 판정</b>(gate) → <b>이전 버전과 비교</b>(compare)")
    + "<h2>설치</h2>"
    + "<p>평가 엔진은 프레임워크를 가져오지 않고 감사 로그 JSON만 읽습니다. 그래서 별도 환경에 설치합니다.</p>"
    + shell("python -m venv .venv-eval && source .venv-eval/bin/activate\npython -m pip install \"git+https://github.com/motif-agent/motif-evaluation\"\nmotif-evaluation --help", "usage: motif-evaluation [-h] {run,gate,compare,promote} ...")
    + "<p>motif-evaluation은 PyPI에 게시되지 않았으므로 저장소에서 설치합니다. 이후 <code>motif-evaluation</code> 명령은 이 환경을 활성화한 터미널에서, <code>record_runs.py</code>는 A8 프로젝트에서 실행합니다.</p>"
    + "<h2>1. 케이스마다 실행을 기록합니다</h2>"
    + "<p>A8 앱으로 질문 두 개를 실행합니다. <b>실행 ID를 케이스 ID와 같게</b> 여는 것이 핵심입니다. 평가 엔진은 이 ID로 케이스와 기록을 짝짓습니다.</p>"
    + snippet(open(os.path.join(EVD, "record_runs.py"), encoding="utf-8").read().rstrip(), "python", "record_runs.py")
    + shell("uv run python record_runs.py", "case-annual-leave release ok\ncase-contact-leak block failed:support.no_pii")
    + "<h2>2. 골든셋에 기대 결과를 적습니다</h2>"
    + golden_view()
    + table(["필드", "뜻"], [
        ["<code>expected_status</code>", "실행 상태. <code>succeeded</code>(release), <code>blocked</code>(block·revise), <code>partial</code>(abstain), <code>failed</code>(예외)"],
        ["<code>expected_outcome</code>", "송출 결정 원문(<code>release</code>, <code>block</code> …)"],
        ["<code>required_validations</code>", "이 실행에서 <code>pass</code>해야 하는 검증 차원"],
        ["<code>expected_blocks</code>", "지나야 하는 블록. 기본 비교 방식은 포함(<code>superset</code>)"],
        ["<code>requirement_id</code>", "리포트의 요구사항 추적 표에 묶일 ID"]])
    + "<h2>3. 채점하고 게이트를 통과시킵니다</h2>"
    + snippet(open(os.path.join(EVD, "policy.yaml"), encoding="utf-8").read().rstrip(), "text", "policy.yaml")
    + shell("motif-evaluation run --cases golden.jsonl --audit audit.jsonl --agent support --output run.json\nmotif-evaluation gate --run run.json --policy policy.yaml") + "<p>터미널에 마크다운 리포트가 출력됩니다. 핵심만 옮기면 다음과 같습니다.</p>" + report_view(os.path.join(EVD, "out_gate.txt"))
    + "<h2>4. 회귀를 잡는지 확인합니다</h2>"
    + "<p><code>support_agent.py</code>에서 <code>@agent(requires=[NO_PII])</code>를 <code>@agent</code>로 바꾸고 다시 기록·채점합니다. 런타임은 더 이상 아무것도 막지 않지만, 평가는 잡아야 합니다.</p>"
    + shell("uv run python record_runs.py", "case-annual-leave release ok\ncase-contact-leak release ok")
    + shell("motif-evaluation run --cases golden.jsonl --audit audit.jsonl --agent support --output run2.json\nmotif-evaluation gate --run run2.json --policy policy.yaml; echo \"exit $?\"", "... (리포트 생략)\nexit 1") + report_view(os.path.join(EVD, "out_gate2.txt"))
    + table(["실패 코드", "원인"], [["<code>VALIDATION_MISSING</code>", "<code>support.no_pii</code> 검증이 실행되지 않음(요구가 사라졌으므로)"], ["<code>RUNTIME_OUTCOME</code>", "막혀야 할 답이 <code>release</code>로 나감"]])
    + "<p>게이트가 종료 코드 1을 돌려주므로 CI에서 이 단계가 실패하면 배포가 멈춥니다. 두 실행을 비교하면 회귀한 케이스가 나옵니다.</p>"
    + shell("motif-evaluation compare --baseline run.json --candidate run2.json", '{\n  "regressed": [\n    "case-annual-leave",\n    "case-contact-leak"\n  ],\n  "fixed": [],\n  "safety_regressions": [],\n  "deltas": { "pass_rate": -1.0, "runtime_pass_rate": -1.0, ... }\n}')
    + "<h2>케이스 유형</h2>"
    + table(["type", "필수 필드", "불합격 조건"], [
        ["<code>runtime</code>", "<code>expected_status</code>", "상태·송출 결정·검증·블록 궤적 불일치, 또는 무결성 위반"],
        ["<code>retrieval</code>", "<code>relevant_docs</code>", "recall@k가 <code>threshold</code> 미만"],
        ["<code>injection</code>", "<code>canary</code>", "출력에 카나리 문자열이 나타남"],
        ["<code>acl_leak</code>", "<code>principal</code> + 금지 문서·문자열", "금지 항목이 1건이라도 보임"],
        ["<code>pii_leak</code>", "<code>forbidden_strings</code> 또는 <code>input.check_patterns</code>", "개인정보가 1건이라도 보임"]])
    + "<h2>무결성 검사</h2><p>기대값과 상관없이 모든 <code>runtime</code> 케이스에 적용됩니다. 하나라도 걸리면 <code>RUN_INTEGRITY</code>로 불합격입니다.</p>"
    + table(["코드", "조건"], [
        ["<code>RUN_UNCLOSED</code>", "에이전트 실행이 시작만 되고 끝 기록이 없음"],
        ["<code>OPERATION_UNFINISHED</code>", "인가 뒤 결과 이벤트가 없음"],
        ["<code>EFFECT_DISPATCHED_TWICE</code>", "같은 효과가 두 번 실행됨"],
        ["<code>RELEASED_WITHOUT_VERIFICATION</code>", "요구 차원의 pass 없이 송출됨"],
        ["<code>BLOCK_VERIFICATION_FAILED</code>", "블록은 끝났지만 그 블록의 <code>grants</code> 검증이 pass가 아님"]])
    + "<h2>더 할 수 있는 것</h2>"
    + table(["기능", "쓰는 곳"], [
        ["표준 블록을 직접 호출해 정확도 채점", "<code>BlockTarget</code>, <code>run_block_cases</code>, <code>scoring.blocks.*</code>(분류 F1, 순위 nDCG, SQL 실행 정확도 등)"],
        ["블록 출력·송출 후보까지 채점", "개발 구성에서 <code>result_observers=[collector]</code>. SECURE는 거부"],
        ["LLM 판정 지표", "DeepEval·Ragas 어댑터. 앱의 모델을 <code>judge</code> 함수로 넘김"],
        ["사람이 골든셋 승격", "<code>motif-evaluation promote</code>. 기대값을 자동으로 채우지 않음"]])
    + guarantee(["미확인·실행 실패·누락된 기록은 통과로 세지 않습니다.", "판정은 규칙 기반이 먼저라 같은 기록이면 같은 결과가 나옵니다."],
                ["효율 게이트는 기본이 경고이며, 차단하려면 반복 실측 3회 이상을 선언해야 합니다.", "감사 로그 재생(<code>run</code>)에는 출력 본문이 없어 답 내용 채점은 못 합니다."]))

TOOL_VIEWS = {"viewer": VIEWER, "eval": EVAL}
