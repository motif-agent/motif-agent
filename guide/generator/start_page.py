START = os.path.join(S, "start")
DEMO = open(os.path.join(START, "demo.py"), encoding="utf-8").read().rstrip("\n")

GETTING_STARTED = doc("tut", "시작하기", "설치하고 첫 에이전트 실행하기",
    "에이전트를 로컬에서 실행하고, 필수 검증기가 송출 판정을 어떻게 바꾸는지 확인합니다. 모델 API 키는 필요 없습니다.",
    "<h2>준비</h2><p>Linux 또는 macOS에서 Python 3.12 이상을 씁니다. 예제는 로컬 에코 모델을 쓰므로 외부 서비스에 연결하지 않습니다.</p>"
    + "<h2>설치</h2><p>motif-agent가 PyPI에 게시되기 전에는 저장소에서 설치합니다.</p>"
    + shell("git clone https://github.com/motif-agent/motif-agent\npython -m venv .venv\nsource .venv/bin/activate\npython -m pip install ./motif-agent\npython -c \"import motif.agent.sdk; print('ok')\"", "ok")
    + "<p>PyPI에 게시된 뒤에는 <code>pip install motif-agent</code>로 설치합니다. 선택 기능은 <code>pip install './motif-agent[sql,otel]'</code>처럼 extras로 붙입니다.</p>"
    + "<h2>예제 실행</h2><p>개발용 런타임과 전화번호 패턴 하나를 검사하는 검증기를 씁니다. 아래 파일을 <code>demo.py</code>로 저장하고 실행합니다.</p>"
    + snippet(DEMO, "python", "demo.py")
    + shell("python demo.py", "release ok\nblock failed:support.no_phone_number")
    + "<h2>결과 읽기</h2><p>첫 답은 검증을 통과해 <code>release</code>입니다. 둘째 답은 <code>support.no_phone_number</code> 검증기가 전화번호를 찾아 <code>block</code>이 되고, 내용은 나가지 않습니다. 에이전트가 <code>requires=[NO_PHONE]</code>로 검증을 요구했기 때문에 송출 게이트가 그 검증기의 Receipt를 확인합니다. 판정 규칙은 <a href=\"#c5\">Release Gate</a>에 있습니다.</p>"
    + "<h2>다음 단계</h2><ul class='plain'><li>FastAPI 서비스에 붙여 보려면 <a href=\"#a0\">튜토리얼</a>을 시작합니다.</li><li>호출과 송출이 어떻게 중재되는지 알려면 <a href=\"#c1\">런타임 작동 원리</a>를 읽습니다.</li><li>시그니처가 필요하면 <a href=\"#d1\">핵심 API</a>를 봅니다.</li></ul>")
