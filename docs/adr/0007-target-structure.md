# 0007. 0.4.0 목표 구조: kernel, ports, adapters, 단일 조립

- 상태: 채택
- 날짜: 2026-12-18

## Problem

같은 규칙(영수증 대체, 효과 확실성, 출처 검사)을 sdk와 core가 따로 판정했고, 실행 엔진의 상태는 `Runtime`·`RuntimeParts`·`RuntimeServices`·`Frame`·`Context`에 나뉘어 `frame_of`·`services_of` 우회 접근이 32곳 있었습니다. 확장 계약은 Protocol 밖의 멤버를 `getattr`로 17곳에서 읽었고, 패키지 사이에 실행 시 import 순환이 네 쌍 있었습니다. 고칠 때마다 패키지를 다시 나누거나 허용 목록을 늘려 왔습니다.

## Existing Solutions

- 지금 층(`core < contracts, sdk < blocks, bridge, ext < devtools, recipes < app < cli`)과 `scripts/check_boundary.py`·`check_structure.py`의 허용 목록을 유지합니다.
- 포트와 어댑터(hexagonal) 구조: 판정은 순수 코어에, 입출력은 포트 뒤의 어댑터에 두고 조립 지점 하나가 연결합니다.
- import-linter(BSD-2, 개발 의존성만)로 층 계약을 선언합니다.

## Why Insufficient

지금 층은 "누가 판정하는가"를 정하지 않아서, 같은 판정이 sdk와 core에 따로 생겨도 층 검사를 통과합니다. 허용 목록은 예외가 생길 때마다 늘어나 규칙을 대신하지 못합니다.

## Decision

패키지 역할을 다음으로 고정합니다.

| 패키지 | 들어가는 것 | 들어가지 않는 것 |
|---|---|---|
| `kernel` | 같은 입력에 같은 결과를 내는 판정: 권한, 레이블 결합, 영수증 대체, 송출, 효과 상태 전이, 정책 합성, 감사 이벤트 값 | 현재 시각 조회, 원장 갱신, 감사 저장, 잠금, 외부 호출, asyncio |
| `ports` | 저장소·감사·검증 호출·도구 실행의 Protocol. 기본 계약과 선택 기능 Protocol을 나눔 | 구현 |
| `platform` | 실행 엔진과 포트 구현이 함께 쓰는 프로세스 도구: `wall_clock`, `new_id`, fork 대비, 루프별 값, 직렬 스레드, 영속 상태 로그, 승인 원장 | 실행 엔진, 판정 |
| `adapters` | 다른 코어 부분에 기대지 않는 포트 구현(지금은 메모리 저널) | 판정 |
| `ext`, `bridge` | `sdk` 오류 계층·감사 발행이나 `platform` 도구에 기대는 포트 구현: 파일·SQLite·Postgres 저장소, 감사 싱크, OTel, MCP, 모델 SDK 브리지. 0.4.0에서는 경로를 유지하고, 같은 포트의 구현은 공용 계약 시험(`tests/journal_contract.py`, `tests/audit_contract.py`)을 모두 통과해야 함 | 판정 |
| `_internal/runtime` | sdk에 기대지 않는 실행 엔진: 중재 `Kernel`, 영수증 권한, `ReleaseGate`, 정책 홀더, 실행 식별·수명주기, 효과 디스패치 | 판정, 구체 어댑터 |
| `sdk/execution` | 감사 발행·보안 조립·검증과 엮이는 실행: `Runtime`, 실행 하나의 합성 `RunScope`(식별, 수명, 송출 원장 `ReleaseLedger`, 효과 ID, 감사 세션 `RunAudit`), 바뀌지 않는 범위 `Frame`(호출 사이 공유 상태는 `InvocationScope`에 둠), 공개 파사드 `Context` | `frame_of`·`derived`·`services_of`를 실행 엔진(`sdk/execution`, `sdk/agents`, `sdk/release`) 밖에 내주기(`STR108`) |
| `sdk/execution/assembly.py` | frozen `RuntimeConfig`(`sdk/execution/config.py`)를 받아 실행 엔진을 만들고 연결하는 유일한 지점. 엔진 사이의 연결(`bind`)과 사용자가 가진 `PolicyHolder`에 대한 구독(`attach`)도 여기서만 함 | 조립 밖에서의 엔진 생성(`STR107`) |
| `blocks`, `recipes`, `app`, `cli`, `sdk/testing.py` | 공개 API만 쓰는 사용자 쪽 코드 | `_internal` import |

의존 규칙은 네 가지이며 표준 라이브러리만 쓰는 `scripts/check_boundary.py`와 `scripts/check_structure.py`가 검사합니다.

1. kernel은 다른 tystio 패키지를 import하지 않습니다.
2. runtime은 구체 adapter를 import하지 않습니다.
3. adapter는 runtime 내부를 import하지 않습니다.
4. assembly만 구체 구현과 실행 엔진을 함께 import하고 엔진을 만듭니다(`STR107`).

조립은 감사 발행기, 보안 조립, 영수증 발급기 같은 `sdk` 서비스를 함께 엮으므로 `_internal`이 아니라 `sdk/execution/assembly.py`에 둡니다. 층은 `kernel < ports < platform < adapters < _internal < contracts·sdk`이고, 1은 층 검사와 `BND118`(kernel·ports의 순수성), 2는 `BND119`, 3은 층 검사와 `BND120`(`adapters`·`bridge`·`ext`가 `_internal`을 import하지 않음)이 지킵니다.

설계 규칙은 다음과 같습니다.

- 규칙 하나는 kernel 함수 하나가 판정합니다. 상태를 바꾸는 쪽은 그 판정을 받아 잠금 안에서 원자적으로 적용합니다.
- 계약은 Protocol 멤버로만 읽습니다. 선택 기능은 별도 Protocol이고, 조립할 때 무엇이 있는지 확인해 정책에 필요한 기능이 없으면 그때 거부합니다.
- 입력 상한은 두 층입니다. 공통 상한(크기, 깊이, 항목 수)은 `@block`·`@tool` 진입에서 한 번, 변환에서 새로 생기는 비용(SQL 자릿수, 압축 해제 크기, 응답 누적량, 실행 예산)은 그 단계에서 검사합니다.
- `_internal`과 `__all__`은 공개 여부를 정할 뿐 접근 통제가 아닙니다. 권한 판정은 runtime의 실행 경계가 강제하고, 믿을 수 없는 코드의 격리는 Tystio가 보장하지 않습니다.

## Complexity Cost

- 0.4.0에서 내부 모듈 경로가 대부분 바뀝니다. 공개 표면 스냅샷과 CHANGELOG의 이동 표를 함께 고칩니다.
- 경계 검사 규칙(`BND103`, `BND118`, `BND119`, `STR107`)과 포트 계약 시험 묶음을 유지합니다.

## Verification

- 경계 검사 규칙 네 개가 통과하고, 실행 시 import 순환이 0입니다.
- 포트 계약 시험을 모든 구현에 돌립니다.
- kernel mutation 점수는 처음 90%, 이후 95%이고, 허용·거부 판정에서 검토하지 않은 생존 변이는 0입니다.

## Removal Criteria

kernel 판정이 입출력 없이 표현되지 않는 규칙이 생기면 그 규칙만 runtime에 두고 이 기록을 고칩니다.
