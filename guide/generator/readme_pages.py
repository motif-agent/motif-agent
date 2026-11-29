README_PATH = os.path.join(REPO, "README.md")


def md_inline(text):
    codes = []

    def stash(match):
        codes.append(f"<code>{E(match.group(1))}</code>")
        return f"\x00{len(codes) - 1}\x00"

    chunk = E(re.sub(r"`([^`]+)`", stash, text), quote=False)
    chunk = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", chunk)
    chunk = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", lambda m: f'<a href="{m.group(2)}" target="_blank" rel="noopener">{m.group(1)}</a>' if m.group(2).startswith("http") else m.group(1), chunk)
    return re.sub("\x00(\\d+)\x00", lambda m: codes[int(m.group(1))], chunk)


def md_code_lang(tag, code):
    if tag in ("python", "toml", "bash"):
        return tag
    if code.lstrip().startswith(("uv ", "make ", "pip ", "git ", "docker ", "python ", "agent ", "uv\t")) or re.match(r"^(uv|make|pip|git|python|agent|curl|cd|export)\b", code.lstrip()):
        return "bash"
    return "text"


def split_sentences(raw):
    parts, start, in_code, i = [], 0, False, 0
    while i < len(raw):
        c = raw[i]
        if c == "`":
            in_code = not in_code
        elif not in_code and raw.startswith(("다. ", "요. ", "다). "), i):
            end = i + (3 if raw[i + 1] == ")" else 2)
            parts.append(raw[start:end].strip())
            start = end
        i += 1
    tail = raw[start:].strip()
    if tail:
        parts.append(tail)
    return parts


CODE_RUN = re.compile(r"(?:<code>[^<]*</code>\s*(?:·|,|/)\s*){2,}<code>[^<]*</code>")


def tidy(html_text):
    return CODE_RUN.sub(lambda m: '<span class="codelist">' + " ".join(re.findall(r"<code>[^<]*</code>", m.group(0))) + "</span>", html_text)


def lines_of(raw):
    sentences = split_sentences(raw)
    if len(sentences) < 2:
        return tidy(md_inline(raw))
    return "".join(f'<span class="sent">{tidy(md_inline(x))}</span>' for x in sentences)


def prose(raw):
    label = None
    m = re.match(r"^\*\*(.+?):\*\*\s*(.*)$", raw) or re.match(r"^\*\*(.+?)\*\*:\s*(.*)$", raw)
    if m:
        label, raw = m.group(1), m.group(2)
    sentences = split_sentences(raw)
    if len(sentences) >= 3:
        body = '<ul class="sents">' + "".join(f"<li>{tidy(md_inline(x))}</li>" for x in sentences) + "</ul>"
    else:
        body = "".join(f"<p>{tidy(md_inline(x))}</p>" for x in sentences)
    if label:
        return f'<section class="lab"><h4>{tidy(md_inline(label))}</h4>{body}</section>'
    return body


def plain_len(raw):
    return len(re.sub(r"[`*]", "", raw))


def md_table(lines):
    rows = [[cell.strip() for cell in line.strip().strip("|").split("|")] for line in lines]
    head, body = rows[0], rows[2:]
    if len(head) == 2 and body and sum(plain_len(r[1]) for r in body) / len(body) > 60:
        return ('<dl class="deflist">' + "".join(f"<div><dt>{tidy(md_inline(r[0]))}</dt><dd>{lines_of(r[1])}</dd></div>" for r in body) + "</dl>")
    return table([md_inline(h) for h in head], [[lines_of(c) for c in row] for row in body]).replace('<div class="tablewrap">', '<div class="tablewrap md">', 1)


def md_list(lines):
    html_parts = []
    stack = []
    for line in lines:
        indent = len(line) - len(line.lstrip(" "))
        stripped = line.strip()
        ordered = re.match(r"^\d+\. ", stripped)
        bullet = stripped.startswith("- ")
        if not (ordered or bullet):
            html_parts.append(" " + lines_of(stripped))
            continue
        tag = "ol" if ordered else "ul"
        text = stripped[ordered.end():] if ordered else stripped[2:]
        level = indent // 2
        while len(stack) > level + 1:
            html_parts.append(f"</li></{stack.pop()}>")
        if len(stack) == level + 1:
            html_parts.append("</li>")
        while len(stack) < level + 1:
            stack.append(tag)
            html_parts.append(f'<{tag} class="plain">')
        html_parts.append("<li>" + lines_of(text))
    while stack:
        html_parts.append(f"</li></{stack.pop()}>")
    return "".join(html_parts)


def md_body(lines):
    out = []
    i = 0
    while i < len(lines):
        line = lines[i]
        if line.startswith("```"):
            tag = line[3:].strip()
            j = i + 1
            while not lines[j].startswith("```"):
                j += 1
            code = "\n".join(lines[i + 1:j])
            lang = md_code_lang(tag, code)
            out.append(snippet(code, lang, tag or ("터미널" if lang == "bash" else "text")))
            i = j + 1
            continue
        if line.startswith("#### "):
            out.append(f"<h3>{md_inline(line[5:])}</h3>")
        elif line.startswith("### "):
            out.append(f"<h2>{md_inline(line[4:])}</h2>")
        elif line.startswith("|"):
            j = i
            while j < len(lines) and lines[j].startswith("|"):
                j += 1
            out.append(md_table(lines[i:j]))
            i = j
            continue
        elif re.match(r"^\s*(- |\d+\. )", line):
            j = i
            while j < len(lines) and lines[j].strip() and (re.match(r"^\s*(- |\d+\. )", lines[j]) or lines[j].startswith("  ")):
                j += 1
            out.append(md_list(lines[i:j]))
            i = j
            continue
        elif line.strip():
            j = i
            while j < len(lines) and lines[j].strip() and not re.match(r"^(#|```|\||\s*- |\d+\. )", lines[j]):
                j += 1
            out.append(prose(" ".join(l.strip() for l in lines[i:j])))
            i = j
            continue
        i += 1
    return "".join(out)


def readme_sections():
    lines = open(README_PATH, encoding="utf-8").read().split("\n")
    sections = []
    current = ["개요", []]
    for line in lines[1:]:
        if line.startswith("## "):
            sections.append(current)
            current = [line[3:].strip(), []]
        else:
            current[1].append(line)
    sections.append(current)
    return sections


README_VIEWS = {}
README_NAV = []
README_SUMMARY = []
for _index, (_title, _lines) in enumerate(readme_sections()):
    _key = f"r{_index}"
    _plain = re.sub(r"`", "", _title)
    _first = next((l for l in _lines if l.strip() and not l.startswith(("#", "|", "```", "-"))), "")
    _lead = re.sub(r"<[^>]+>", "", md_inline(_first))[:150]
    README_VIEWS[_key] = (
        f'<div class="doc"><div class="pagehead"><span class="badge b-readme">README · {_index}/{len(readme_sections()) - 1}</span>'
        f"<h1>{md_inline(_title)}</h1></div>"
        '<div class="note-src">저장소 <code>README.md</code>의 이 절을 그대로 옮겼습니다. 내용이 다르면 README가 기준입니다.</div>'
        + md_body(_lines) + "</div>"
    )
    README_NAV.append((_key, _plain, "doc"))
    README_SUMMARY.append((_key, _plain, _lead))


SUMMARIES = [
    ("일반 Python 에이전트의 모델·도구 호출을 중재하고, 정책이 요구한 검증을 통과한 결과만 내보내는 런타임입니다.",
     ["코어(<code>motif.agent.core</code>)는 표준 라이브러리만 씁니다.", "기능별 선택 의존성: 서명 <code>[asymmetric]</code>, LangChain <code>[langchain]</code>, OpenAI 호환 <code>[openai]</code>, SQL 블록 <code>[sql]</code>, 공급자 참고 코드 <code>[anthropic]</code> 등."], None),
    ("이 문서와 관련 저장소의 경로를 읽는 기준입니다.",
     ["설치·퀵스타트·빌드는 motif-agent README에 있습니다.", "<code>examples/...</code>는 motif-agent/examples 저장소, <code>src/motif/agent/...</code>는 motif-agent 저장소의 경로입니다.", "<code>tests/...</code>는 원본 agent-base-code 저장소에 남아 있는 시험입니다."], None),
    ("어떤 방식으로 만든 에이전트든 모든 외부 호출과 송출에 같은 정책·검증을 꽂는 것이 목적입니다.",
     ["연결 방식은 목적마다 하나: 모델 함수, 블록 프로바이더, 공급자 SDK 이음새, LangChain, <code>@register</code> 도구.", "프레임워크가 맡는 일은 세 가지: 계약 선언, 정적 분석(선택), 런타임 강제.", "데코레이터는 선택입니다. <code>Context</code>만 써도 같은 통제를 받습니다."], "c1"),
    ("되는 것과 안 되는 것의 경계입니다.",
     ["지원: 챗, 검증형 RAG, 승인 기반 업무 실행, 효과 저널, 서명된 정책 번들, 감사, 표준 블록 22종.", "미지원: 분산 실행·다중 호스트, API 서버·세션, 감사 로그 위변조 방지, 공급자별 구현의 유지보수."], None),
    ("설치와 퀵스타트는 motif-agent README에 있습니다.",
     ["<code>pip install motif-agent</code>로 설치하고 필요한 extra를 더합니다.", "Python 3.12 이상이 필요합니다."], "a0"),
    ("저장소의 예제 목록과 각 예제를 고정하는 시험입니다.",
     ["에이전트 예제 5개: chat, verified_rag, partial_rag, support_router, rate_agent.", "<code>examples/providers</code>·<code>examples/seams</code>는 유지보수를 약속하지 않는 참고 코드입니다.", "<code>examples/deploy</code>는 SECURE 구성·FastAPI·컨테이너 배포 참고 구현입니다."], "quickstart"),
    ("기본 구성은 SECURE이며, 필요한 키·저장소가 빠지면 구성 단계에서 거부합니다.",
     ["<code>SecurityConfig.development()</code>는 정적 정책, 메모리 저널, 공개 개발 키를 허용합니다.", "<code>security_report()</code>의 상태: ACTIVE(켜짐), NOT_DECLARED(안 써서 경로가 닫힘), DISABLED(명시적으로 완화됨).", "정책 번들이 바뀌어도 보호가 약한 쪽으로 자동 전환되지 않습니다."], "quickstart"),
    ("패키지마다 무엇을 맡는지와 의존 방향입니다.",
     ["core: 커널·정책·Receipt·송출 게이트·효과 저널 계약. sdk: 공개 API와 SECURE 조립. ext: 영속·서명·감사·OTel·분석기.", "bridge: 외부 SDK·프로세스 경계를 커널 경로로 바꿈. blocks: 표준 블록. motif.viewer: 독립 패키지.", "의존 방향은 motif.agent → motif.viewer 한쪽뿐입니다."], "c0"),
    ("어느 구성요소가 잘못되면 어떤 보장이 깨지는지, 그리고 그 전제입니다.",
     ["커널: 기본 거부와 Permit 1회 사용. 송출 게이트: 위조·만료 Receipt 거부. 영속화: 재시작 후 롤백 방지.", "보장은 <code>tests/invariants</code>, <code>tests/adversarial</code> 등 시험으로 고정합니다.", "전제: 단일 호스트, 로컬 POSIX 파일시스템, 서명 키 관리는 호출자 책임."], "c2"),
    ("실행 전에 검증·송출 누락을 찾는 분석기의 범위입니다.",
     ["<code>facts_of(agent)</code>로 사실을 모으고 <code>check(...)</code>로 판정합니다.", "<code>await</code>로 실행된 호출만 인정하고, 분기·반복은 모델링하지 않습니다.", "정적 결과는 런타임 강제를 대체하지 않습니다."], None),
    ("품질 검사와 시험 구성, 성능 측정 방법입니다.",
     ["원본 저장소 기준: <code>make quality</code>는 ruff, <code>mypy --strict</code>, pytest(커버리지 90% 이상).", "메모리 상한 계약은 <code>test_bounded_state.py</code>와 <code>tests/memory/</code>가 확인합니다.", "측정: <code>make bench</code>(지연), <code>bench-load</code>(부하·RSS), <code>bench-restart</code>(재시작)."], None),
    ("이 저장소 자체를 고치는 개발자를 위한 안내입니다.",
     ["변경 종류별 시작 위치, 표준 블록 추가 절차, 자주 만나는 실패.", "코드 규칙: 주석 금지, 오류 메시지 형식 <code>모듈: 대상: 사유</code>.", "브랜치: 세션 브랜치에서 feat/* 분기 후 squash 병합."], None),
    ("현재 구현이 막지 못하는 것들입니다. 운영 전에 반드시 읽으세요.",
     ["같은 프로세스 안 격리가 없습니다. 런타임 객체에 접근하는 코드는 서명자를 꺼낼 수 있습니다.", "효과 저널은 <code>TOOL_CALL</code>만 다룹니다. 외부를 바꾸는 동작은 도구로 등록해야 합니다.", "효과 저널 메모리 색인에 상한이 없고, 재시작 시간은 기록 수에 비례합니다.", "감사 저장소는 위변조 방지 로그가 아닙니다."], None),
    ("표준 블록 22종의 공통 규약과 블록별 설명입니다.",
     ["블록마다 <code>block.py</code>(진입점), <code>service.py</code>(처리), <code>verifiers.py</code>(짝 검증기).", "외부 접근은 프로바이더(<code>motif.agent.blocks.repository</code>)로 주입합니다.", "블록별 시그니처와 실행 예제는 D6에 정리돼 있습니다."], "blocks"),
    ("개발 중 에이전트 구조를 보여 주는 도구입니다. 실행 통제에는 관여하지 않습니다.",
     ["<code>AgentApp</code>으로 앱을 정의하고 <code>build_manifest</code>로 구조 JSON을 만듭니다.", "CLI: <code>motif-agent manifest</code>, <code>motif-agent trace</code>, <code>motif-agent run</code>.", "<code>motif-agent run</code>은 개발 구성에서만 동작합니다."], "viewer"),
    ("검색 결과 재정렬과 문서 파싱 블록입니다.",
     ["<code>rerank</code>: 문서의 ID·본문·메타데이터를 유지한 채 관련도로 다시 정렬합니다(CrossEncoder 또는 모델).", "<code>parse_document</code>: 최대 4MiB PDF·PNG·JPEG를 페이지 단위로 파싱합니다(PyMuPDF, Docling, 비전 모델)."], "blocks"),
    ("구조 뷰어는 별도 배포본 motif-viewer입니다.",
     ["데코레이터 <code>agent</code>·<code>step</code>·<code>tool</code>·<code>model</code>은 표시만 하고 함수를 바꾸지 않습니다.", "<code>motif-viewer dev</code>는 파일 변경을 감지해 그래프를 다시 그립니다."], "viewer"),
    ("이 가이드 사이트를 만드는 방법입니다.",
     ["<code>guide/index.html</code> 한 파일에 모든 페이지가 들어 있습니다.", "다시 만드는 법은 <code>guide/README.md</code>에 있습니다."], None),
]
LINK_TITLES = {"c1": "C1. 전체 그림", "a0": "튜토리얼", "quickstart": "Q. 퀵스타트", "c0": "C0. 아키텍처", "c2": "C2. 커널과 Permit", "blocks": "D6. 표준 블록", "viewer": "V1. 뷰어"}
for _index, (_title, _lines) in enumerate(readme_sections()):
    _key = f"r{_index}"
    _thesis, _points, _link = SUMMARIES[_index]
    _summary = (f'<p class="thesis">{_thesis}</p><ul class="plain keypoints">' + "".join(f"<li>{p}</li>" for p in _points) + "</ul>"
                + (f'<p class="seealso">자세한 설명과 실행 예제: <a href="#{_link}">{LINK_TITLES[_link]}</a></p>' if _link else ""))
    README_VIEWS[_key] = (
        f'<div class="doc"><div class="pagehead"><span class="badge b-readme">README · {_index}/{len(SUMMARIES) - 1}</span><h1>{md_inline(_title)}</h1></div>'
        + _summary + '<details class="more original"><summary>README 원문 보기</summary><div class="orig">' + md_body(_lines) + "</div></details></div>"
    )
