# motif-agent

[English](https://github.com/motif-agent/motif-agent/blob/main/README.md) | **한국어**

일반 Python으로 작성한 에이전트의 모델·도구 호출을 중재하고, 정책이 요구하는 검증을 통과한 결과만 내보내는 계약 기반 실행 런타임이다.

- import 이름: `motif.agent`
- 명령: `motif-agent`
- 요구 사항: Python 3.12 이상, Linux·macOS
- 필수 의존성: [motif-viewer](https://pypi.org/project/motif-viewer/)

## 설치

```bash
pip install motif-agent
```

선택 기능은 extra로 함께 설치한다. 예를 들어 `pip install 'motif-agent[sql,otel]'`처럼 쓴다. extra별로 설치되는 패키지와 쓰는 곳은 [개발자 문서의 설치 절](https://github.com/motif-agent/motif-doc#3-설치와-quick-start)에 정리되어 있다.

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

- [개발자 문서(motif-doc)](https://github.com/motif-agent/motif-doc): 사용법, 보안 구성, 표준 블록, SDK 연결, 빌드·배포
- [예제(examples)](https://github.com/motif-agent/examples): 예제 에이전트, 배포·퀵스타트 구성
- [구조 뷰어(motif-viewer)](https://github.com/motif-agent/motif-viewer)

## 라이선스

Apache-2.0
