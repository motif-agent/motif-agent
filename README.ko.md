<div align="center">

<img src="https://motif-agent.github.io/motif-doc/assets/agent-banner.svg" alt="motif-agent: 신뢰는 프롬프트가 아니라 런타임의 성질이다. 일반 Python 에이전트를 위한 계약 기반 런타임" width="100%">

<br>
<br>

<p>
일반 Python으로 작성한 에이전트의 모델·도구 호출을 중재하고,<br>
정책이 요구하는 검증을 통과한 결과만 내보내는 계약 기반 실행 런타임입니다.<br>
<sub><a href="https://github.com/motif-agent/motif-agent/blob/main/README.md">English</a> · <b>한국어</b></sub>
</p>

<p>
<a href="https://motif-agent.github.io/motif-doc"><img src="https://img.shields.io/badge/version-0.1.0-292929?style=flat-square&labelColor=0B0B0B&color=292929" alt="버전 0.1.0"></a>
<a href="https://www.python.org/"><img src="https://img.shields.io/badge/python-3.12%2B-292929?style=flat-square&labelColor=0B0B0B&color=292929" alt="Python 3.12 이상"></a>
<a href="https://github.com/motif-agent/motif-agent/blob/main/LICENSE"><img src="https://img.shields.io/badge/license-Apache--2.0-292929?style=flat-square&labelColor=0B0B0B&color=292929" alt="라이선스 Apache-2.0"></a>
<a href="https://motif-agent.github.io/motif-doc"><img src="https://img.shields.io/badge/docs-ko%20%7C%20en-292929?style=flat-square&labelColor=0B0B0B&color=292929" alt="문서 언어: 한국어, 영어"></a>
</p>

<p>
<a href="https://motif-agent.github.io/motif-doc"><b>개발자 문서</b></a>
&nbsp;&nbsp;·&nbsp;&nbsp;
<a href="#퀵스타트"><b>퀵스타트</b></a>
&nbsp;&nbsp;·&nbsp;&nbsp;
<a href="https://github.com/motif-agent/examples"><b>examples</b></a>
&nbsp;&nbsp;·&nbsp;&nbsp;
<a href="https://github.com/motif-agent/motif-viewer"><b>motif-viewer</b></a>
</p>

<br>

<img src="https://motif-agent.github.io/motif-doc/assets/demo.gif" alt="motif-agent 가이드 사이트 화면: 홈페이지의 런타임 실행 모델에서 정상·호출 거부·송출 차단 시나리오를 전환하고, 시작하기와 런타임 작동 원리, 보장 범위와 경계, 문서 검색, 영어로 전환한 감사 이벤트 페이지를 차례로 여는 모습" width="100%">
<br>
<sub>브라우저에서 실제로 조작한 <a href="https://motif-agent.github.io/motif-doc">가이드 사이트</a> 화면입니다. 홈페이지의 런타임 시나리오를 바꾸고, 런타임 문서와 검색, 영어 화면을 차례로 엽니다.</sub>

</div>

<br>

- import 이름: `motif.agent`
- 명령: `motif-agent`
- 요구 사항: Python 3.12 이상, Linux·macOS
- 필수 의존성: [motif-viewer](https://pypi.org/project/motif-viewer/)

## 설치

```bash
pip install motif-agent
```

선택 기능은 extra로 함께 설치한다. 예를 들어 `pip install 'motif-agent[sql,otel]'`처럼 쓴다. extra별로 설치되는 패키지와 쓰는 곳은 [개발자 문서의 설치 절](https://motif-agent.github.io/motif-doc)에 정리되어 있다.

## 퀵스타트

아래 코드는 패키지만 설치된 환경에서 그대로 실행되며 `release`를 출력한다.

```python
import asyncio

from motif.agent.sdk import MODEL_ACTION, Context, OperationKind, ReleaseResult, Runtime


async def echo_model(request: dict) -> dict:
    return {"text": f"hello, {request['message']}"}


async def chat_agent(ctx: Context, message: str) -> ReleaseResult:
    reply = await ctx.invoke(
        OperationKind.MODEL_CALL, "chat-model", MODEL_ACTION, {"message": message}
    )
    return await ctx.release({"answer": reply["text"]})


runtime = Runtime.development(models={"chat-model": echo_model})


async def main() -> None:
    async with runtime.run("run-1") as ctx:
        print((await chat_agent(ctx, "hi")).decision)


asyncio.run(main())
```

`Runtime.development(...)`은 개발용 구성이며 운영 보호 수준이 아니다. 운영 구성(SECURE)은 개발자 문서를 본다.

## 문서

- [개발자 문서(motif-doc)](https://motif-agent.github.io/motif-doc): 사용법, 보안 구성, 표준 블록, SDK 연결, 빌드·배포
- [예제(examples)](https://github.com/motif-agent/examples): 예제 에이전트, 배포·퀵스타트 구성
- [구조 뷰어(motif-viewer)](https://github.com/motif-agent/motif-viewer)

## 라이선스

Apache-2.0
