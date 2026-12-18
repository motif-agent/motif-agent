# 0008. 자원 소유권과 동기 API

- 상태: 채택
- 날짜: 2026-12-18

## Problem

`testing.running()`과 `OutputGate`가 만든 런타임을 닫지 않았고, 닫힌 `App`이 등록과 실행을 받았습니다. 동기 API(`App.run`, `OutputGate.check`)는 호출마다 `asyncio.run`으로 새 이벤트 루프를 만들어 같은 런타임을 썼으므로, 루프에 묶인 자원(잠금, 큐, HTTP 클라이언트)이 호출 사이에 다른 루프로 넘어갔습니다.

## Existing Solutions

- 호출마다 새 루프(`asyncio.run`): 지금 방식.
- 동기 API를 없앱니다.
- 호출마다 런타임을 만들고 닫습니다.
- 객체가 이벤트 루프 하나를 소유하고 모든 동기 호출을 그 루프에서 돌립니다.

## Why Insufficient

- 호출마다 새 루프면 루프에 묶인 자원이 이전 루프를 가리킵니다.
- 동기 API를 없애면 스크립트와 노트북 사용자가 모두 바꿔야 합니다.
- 호출마다 런타임을 만들면 실행 사이의 상태(효과 저널, 정책 변경, 열린 Provider)가 사라집니다.

## Decision

자원을 만든 객체가 닫습니다.

| 생성 | 닫는 쪽 |
|---|---|
| 인자로 받은 런타임·Transport·Provider | 호출자 |
| 객체가 스스로 만든 런타임·Transport·Provider·동기 호출용 이벤트 루프 | 만든 객체 |

`App`과 `OutputGate`는 첫 동기 호출에서 전용 스레드에서 도는 이벤트 루프 하나(`SyncLoop`, `sdk/execution/sync_loop.py`)를 만들고, 이후 동기 호출을 모두 그 루프에서 돌립니다. 호출한 스레드는 결과를 기다리기만 하므로 동기 API를 어느 스레드에서 불러도 루프는 하나입니다. `close()`가 그 루프에서 `aclose()`를 돌린 뒤, `aclose()`가 실패해도 남은 호출을 취소하고 루프를 멈추고 닫습니다. 실패한 `close()`는 다시 부를 수 있고, 그때 새 루프에서 `aclose()`를 다시 돌립니다. 동기 호출을 한 뒤에는 `aclose()`를 쓸 수 없고 `close()`로 닫습니다. 실행 중인 이벤트 루프 안에서 동기 API를 부르면 지금처럼 거부합니다. `App`의 상태는 `CONFIGURING → ACTIVE → CLOSED`(또는 `CONFIGURING → CLOSED`)이며, 닫힌 뒤 등록과 실행은 `RuntimeClosed`입니다.

## Complexity Cost

- `App`·`OutputGate`에 `SyncLoop` 필드와 `close()`가 하나씩 늘어나고, 첫 동기 호출 때 객체마다 루프 스레드가 하나 생깁니다.
- 동기와 비동기 사용을 섞을 수 없다는 규칙이 문서에 하나 늘어납니다.

## Verification

- 동기 호출을 반복해도 같은 이벤트 루프에서 돈다는 시험.
- 정상·예외·취소 종료 모두에서 만든 자원이 닫힌다는 시험.

## Removal Criteria

동기 API를 없애기로 하면 `SyncLoop`과 `close()`도 함께 없앱니다.
