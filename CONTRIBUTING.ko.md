# 기여 규칙

이 문서는 코어(`tystio.agent`)와 Pack(`tystio.packs.*`) 전체의 규칙입니다. 규칙은 지금 코드가 따르는 방식을 적은 것이고, 어긋난 곳은 마지막 절 "알려진 예외"에 모았습니다.

- **[CI]** 표시가 있는 규칙은 `make quality`(lint, mypy, 테스트), `make dist-check`, 또는 CI의 다른 작업(팩 격리, Postgres, 의존성 감사, 벤치마크)이 검사합니다. 어기면 CI가 실패합니다. 검사의 정확한 조건, 범위, 예외 목록은 14절 "자동 검사 전체 목록"에 있습니다.
- 표시가 없는 규칙은 리뷰에서 확인합니다.
- 리뷰는 아래 다섯 가지를 먼저 봅니다.
  1. 모호한 입력은 추측하지 않고 `None`을 돌려주거나 거부하는가
  2. 부수 효과(외부 호출, 시각, 난수)는 `ctx`나 clock을 통하는가
  3. 금액과 비율은 `Decimal`이고 반올림이 명시되어 있는가
  4. 외부 입력에 크기·개수·깊이 상한이 있고 정규식이 선형 시간인가
  5. 비밀값이 로그, 감사 기록, 에러, `repr`에 남지 않는가

PR을 열기 전에 `make quality`를 실행합니다. 팩을 바꿨다면 `uv run python scripts/test_pack.py <팩>`도, 배포 설정을 바꿨다면 `make dist-check`도 실행합니다.

처음 기여한다면 [CONTRIBUTING.md](CONTRIBUTING.md)(영어)의 짧은 안내부터 읽으세요. 개발 환경 구성, 특정 테스트만 돌리는 법, 영역별로 돌릴 검사, 검사 실패를 고치는 법, 먼저 논의가 필요한 변경을 적었습니다. 이 문서는 그 뒤에 따르는 전체 규칙입니다. 참여하면 [행동 강령](CODE_OF_CONDUCT.md)을 따르는 것으로 보고, 보안 문제는 [SECURITY.md](SECURITY.md)에 따라 비공개로 알립니다.

## 0. 상위 원칙과 규칙의 기준

아래 16개 원칙이 이 문서 전체의 기준입니다. 1절부터의 세부 규칙은 이 원칙을 지키는 수단이고, 세부 규칙이 원칙과 부딪히면 원칙을 따르고 세부 규칙을 고칩니다.

### 0.1 원칙

| ID | 원칙 | 주된 강제 수단 | 자세한 규칙 |
|---|---|---|---|
| A1 | 구성요소의 의존은 정해진 방향으로만 흐릅니다. | `check_boundary` [CI] | 1.1, 1.2, 1.3 |
| A2 | 순환 의존과 층이 정해지지 않은 내부 의존을 두지 않습니다. | `check_boundary`의 `CORE_LAYERS`·`ALLOWED_UPWARD` [CI] | 1.1, 13 |
| A3 | 같은 뜻의 도메인 규칙은 공식 구현 하나만 가집니다. | 구조와 리뷰 | 2(한 곳에만 두는 도구), 7(JSON) |
| A4 | 기존 확장 계약으로 표현되는 새 기능은 핵심 구현을 고치지 않고 더합니다. | 확장 지점의 계약 테스트 | 3 |
| B1 | 변경 가능한 상태마다 소유자와 변경 권한이 분명합니다. | 캡슐화, 읽기 전용 상수 [CI] | 4, 6 |
| B2 | 함께 판단하는 상태는 같은 시점에 읽습니다. | 스냅샷 조회와 경합 테스트 | 6 |
| B3 | 상태와 자원은 만들기·공유·끝내기 조건이 분명합니다. | context manager와 종료 경로 테스트 | 6 |
| B4 | 캐시와 저장 방식이 도메인 판정의 뜻을 바꾸지 않습니다. | 캐시 비우기·퇴출·경계값 테스트 | 6 |
| C1 | 구성요소는 명시적인 인터페이스에 의존합니다. | `Protocol`·`Callable` 별칭, mypy strict [CI] | 3, 4 |
| C2 | 잘못된 상태는 만들 때나 바뀔 때 거부합니다. | `__post_init__`, Enum, 상태 기계 | 4 |
| C3 | 공개 API와 영속 데이터의 호환성을 지킵니다. | 공개 API 스냅샷 [CI], 이전 버전 데이터 fixture [CI] | 3, 4 |
| C4 | 실패·취소·시간 초과·상한 도달은 정해진 뜻을 가집니다. | 오류 계약과 상태 테스트 | 5, 6, 7 |
| D1 | 핵심 불변조건은 실행되는 테스트로 지킵니다. | pytest, 속성 기반·상태 모델 테스트 | 11 |
| D2 | 새 변경은 기존 예외에 기대어 위반을 늘리지 못합니다. | 줄 단위 `noqa`와 사유 [CI], 쓰이지 않는 예외 보고 [CI] | 10, 14.2 |
| D3 | 새 의존성·추상화·설정은 실제 요구와 유지 비용에 근거합니다. | 의존성 기준 [CI], ADR, 리뷰 | 4, 8 |
| D4 | 변경으로 쓰이지 않게 된 코드·설정·검사·문서는 같은 변경에서 지웁니다. | vulture·`RUF100` [CI], 쓰이지 않는 예외 보고 [CI] | 10 |

### 0.2 규칙을 더하거나 바꾸는 기준

규칙도 유지보수 대상입니다. 새 규칙이나 검사는 아래 질문에 답할 수 있을 때만 더하고, 답할 수 없게 된 규칙은 지웁니다.

| 기준 | 질문 |
|---|---|
| 정확성 | 시스템의 잘못된 동작을 실제로 막는가 |
| 변경 용이성 | 앞으로의 기능 변경에 드는 일을 줄이는가 |
| 국소성 | 변경의 영향이 불필요하게 번지는 것을 막는가 |
| 결정성 | 같은 입력에 같은 판정이 나오는가 |
| 완전성 | 막으려는 문제가 다른 표현으로 우회되지 않는가 |
| 최소성 | 불필요한 코드와 추상화를 요구하지 않는가 |
| 확장성 | 모듈과 기여자가 늘어도 유효한가 |
| 검증 가능성 | 지켰는지를 객관적으로 확인할 수 있는가 |
| 호환성 | 기존 사용자에게 불필요한 변경을 요구하지 않는가 |
| 관리 비용 | 규칙을 유지하는 비용보다 편익이 큰가 |

- 자동으로 판정할 수 있다는 것만으로 좋은 규칙이 되지 않습니다. 결정성과 설계 타당성을 함께 만족해야 CI로 막습니다.
- 함수 길이, 인자 수, 튜플 길이, 숫자 리터럴 같은 **형태 규칙은 리뷰 신호**입니다. CI는 그중 뜻을 정확히 판정할 수 있는 좁은 경우만 막습니다(14.7절). 형태 수치를 맞추려고 의미 없는 함수 분할, 값 전달용 객체, 인자 수를 줄이려는 설정 객체, `THREE = 3` 같은 상수를 만들지 않습니다.
- 원칙 하나에는 가장 싸고 믿을 만한 강제 수단 하나를 둡니다. 테스트나 타입으로 지킬 수 있는 것을 AST 검사기로 다시 만들지 않습니다.

## 1. 구조와 경계

### 1.1 `tystio.agent` 안의 층 [CI]

각 부분은 아래층만 import합니다. 같은 층끼리도 import하지 않습니다.

| 층 | 부분 | 담는 것 |
|---|---|---|
| 0 | `kernel` | 시각·IO·잠금·asyncio 없이 값과 판단만 담는 순수 핵심: 공통 검사(`kernel/checks.py`), 정규 JSON과 digest, 연산·principal·권한·정책 묶음·영수증·공개 정책의 값, 효과 상태와 합법 전이 |
| 1 | `ports` | 바깥 구현이 맞추는 Protocol: 효과 저널(기본 계약과 선택 능력), 감사 sink, 검증기, 정책 버전 sink, 상태 로그 |
| 2 | `platform` | 실행 엔진과 포트 구현이 함께 쓰는 프로세스 도구: 시각을 읽는 `wall_clock`(`platform/clock.py`), 식별자 `new_id`, fork 대비(`forking`), 이벤트 루프별 값(`loops`), 직렬 스레드(`offload`), 영속 상태 로그(`state_log`), 승인 원장(`authorization`) |
| 3 | `adapters` | `ports`의 기본 구현(`adapters/journal/memory.py`의 `InMemoryJournal`) |
| 4 | `_internal` | 상태를 가진 실행 엔진(`_internal/runtime/`): 중재 `Kernel`, 영수증 권한, 공개 게이트, 정책 holder, 실행 식별과 생명주기, 효과 디스패치 |
| 5 | `contracts`, `sdk` | 팩이 함께 쓰는 결과 계약 / `Runtime`, `Context`, `@agent`·`@block`, Profile, 감사 발행 |
| 6 | `blocks`, `bridge`, `ext` | 표준 블록, 외부 Agent SDK 연결, 저장소·통합·재생 |
| 7 | `devtools`, `recipes` | CLI·manifest·추적, 블록을 엮은 레시피 |
| 8 | `app` | `App`, `Module`, `Pack` |
| 9 | `cli` | `tystio-agent` 명령(`python -m tystio.agent.cli`) |

- 위층을 꼭 써야 하면 `scripts/check_boundary.py`의 `ALLOWED_UPWARD`에 사유와 함께 적습니다. 쓰이지 않게 된 예외는 검사가 실패로 보고합니다.
- `kernel`·`ports`·`platform`·`adapters`·`_internal`은 `sdk`를 import할 수 없으므로 자기 영역의 예외 기반 클래스를 둡니다. `ext`는 6층이라 `sdk`를 import할 수 있지만(`ext/storage/anchor.py`, `ext/integrations/*`), 저장소·통합의 오류는 실행 오류가 아니므로 역시 영역별 기반 클래스를 둡니다(5절).

### 1.1.1 간단한 에이전트 하나가 실행되는 길

README의 빠른 시작(`Runtime.development` → `runtime.run` → `ctx.model` → `ctx.release` → `aclose`)이 거치는 객체와 상태입니다. 경로는 `src/tystio/agent/` 기준이고, 이름으로 찾습니다(줄 번호는 적지 않습니다).

1. **조립** `sdk/execution/runtime.py`의 `Runtime.development`가 `SecurityConfig.development()`, `quote.in_source`를 요구하는 정책 층, 개발용 모델 어댑터를 만들고 `Runtime.local`을 부릅니다. `local`은 인자를 고정된 `RuntimeConfig`(`sdk/execution/config.py`)로 묶어 `assemble_runtime`(`sdk/execution/assembly.py`)에 넘깁니다. 실행 엔진은 이 조립 모듈에서만 만듭니다(`STR107`). 조립은 먼저 `resolve_local_settings`(`sdk/execution/wiring.py`)로 기본값과 검사를 끝낸 뒤 이 순서로 만듭니다: `AuditEmitter` → `SecurityAssembly`(`sdk/security/assembly.py`, 설정 검사는 `sdk/security/validation.py`, `TYSTIO_ENV=production`이면 개발 자세를 거부) → 영수증 발급자 → `assemble_mediation`이 만드는 레이블 서비스, `LabelTracker`, `Kernel`(어댑터, `assembly.rules()`, 가드) → `assembly.bind(kernel)` → `RuntimeParts`로 `Runtime`. 런타임이 실행에 주는 부품과 기능(`ReleaseGate`, `ManagedEffect`, `RunAdmission`, 영수증·레이블 발급, 실행 열기·닫기)은 `RuntimeServices`(`sdk/execution/services.py`)가 가지며, 다른 모듈은 `services_of(runtime)`이나 컨텍스트의 프레임으로 받습니다. 한 컨텍스트의 상태와 내부 동작은 `Frame`(`sdk/execution/frame.py`)에 있고 `frame_of(ctx)`로 받습니다. 실행이 소유하는 상태(신원, 수명, 공개 판단 이력, 위임)는 `RunScope`(`sdk/execution/scopes.py`) 하나에 있고 파생 컨텍스트가 모두 공유합니다. 도구 경로가 없으면 효과 저널은 `ClosedEffectJournal`입니다.
2. **실행 시작** `runtime.run`이 `RuntimeServices.claim_run`으로 principal과 저널을 확인하고, `RunAdmission.admit`과 `OpenRuns.admit`(`_internal/runtime/runs/run_identity.py`)이 `RunIdentity`를 냅니다. `Context`가 만들어지고 `RunLifecycle`(`sdk/execution/lifecycle.py`)의 단계 `RunPhase`(`_internal/runtime/runs/run_lifecycle.py`)는 `ACTIVE`입니다. `Frame.open_run`이 감사 이벤트 `RUN_STARTED`를 쓴 뒤에야 컨텍스트 변수가 설정됩니다.
3. **연산** `ctx.model`은 `invoke`로 갑니다. `@leased`가 실행의 임대를 하나 잡고, `Operation`을 만든 뒤 `kernel.authorize`(`_internal/runtime/mediation.py`)가 경로, 규칙, 실행이 열려 있는지를 보고 `Permit`을 냅니다. `kernel.execute`가 실행 가드를 거쳐 어댑터를 부르고, 컨텍스트가 `OPERATION_COMPLETED`(또는 `OPERATION_DENIED`·`OPERATION_FAILED`)를 씁니다.
4. **공개 판단** `ctx.release`가 `judge_release`(`sdk/execution/receipts.py`)로 영수증이 없는 검증기를 돌려 `VERIFICATION_COMPLETED`를 쓰고, 영수증을 봉인해 `ReleaseGate.release_sealed`(`_internal/runtime/release.py`)에 넘깁니다. 결과는 `RELEASE_DECIDED`로 남고 `last_release`에 저장됩니다.
5. **종료** `async with`를 나가면 `RuntimeServices.claimed_run`이 `drain_run`과 `end_run`으로 `CLOSING`으로 바꾸고 남은 임대를 기다린 뒤 `RUN_COMPLETED`(마지막 공개 판단의 결정) 또는 `RUN_FAILED`를 씁니다. 그다음 `CLOSED`가 되고 `OpenRuns.retire`를 부릅니다. 감사 기록이 실패하면 `SUSPENDED`가 되고 `OpenRuns.suspend`를 부릅니다. 마지막으로 실행 자원을 닫고 `RunAdmission.release`를 부릅니다.
6. **정리** `runtime.aclose`가 감사 발행기와 저널을 닫습니다.

상태: `RunPhase`는 `ACTIVE → CLOSING → CLOSED`이고, 감사 실패 때 `SUSPENDED → RECOVERY → ACTIVE`로 돌아오거나 `SUSPENDED → CLOSED`로 버려집니다. `RunState`·`ExecutionStatus`(`sdk/execution/_records.py`)는 `NativeBackend`·`JournaledBackend`로 실행할 때만 쓰며(`RUNNING → COMPLETED / FAILED / REVIEW_REQUIRED / INTERRUPTED`), 위 경로에는 나오지 않습니다.

### 1.2 표준 블록과 Pack

표준 블록(`tystio.agent`)은 **처리 방식**을 담고, Pack(`tystio.packs.*`)은 **지식**을 담습니다.

| | 표준 블록 | Pack |
|---|---|---|
| 담는 것 | 처리 엔진, 공통 계약(`tystio.agent.contracts`), 확장 지점, 표준의 형식 | 한 언어·국가·도메인·포맷·프로토콜·서비스의 낱말, 코드 목록, 할당표, 법·규정 |
| 예 | `pii.mask`, `date.resolve`, `normalize`, `Money`, `ParsedNumber` | 한국어 수사, 주민등록번호 규칙, 중국어 단위, 공휴일, 세율, XBRL |
| 바뀌는 이유 | 엔진이 개선될 때 | 언어 사용, 법, 기관 자료가 바뀔 때 |

어디에 둘지는 위에서부터 처음 "예"가 나오는 곳으로 정합니다.

1. 한 언어·국가·도메인·포맷·서비스를 알아야만 동작하나요? → Pack
2. 법이나 기관이 정하고 바뀔 수 있는 자료(공휴일, 검증 숫자 규칙, 세율, 코드표)가 필요한가요? → Pack
3. 여러 Pack이 같은 모양의 결과를 내나요? → 그 모양(계약)만 `tystio.agent.contracts`에, 구현은 각 Pack에 둡니다.
4. 국제 표준인가요? → 표준 블록의 계약이 필요로 하는 **형식**만 표준 블록에 둡니다. 코드 목록, 할당표, 환산표, 도메인 규칙은 Pack에 둡니다.
   - ISO 4217: 세 글자 대문자 형식(`Money.currency`)은 표준 블록에, 통화 목록과 소수 자릿수는 Pack에 둡니다.
   - UCUM: 코드라는 형식(`ParsedQuantity.unit`)은 표준 블록에, 단위 표와 환산은 Pack에 둡니다.
   - E.164: `+`와 숫자라는 형식은 표준 블록에, 국가번호와 국가별 번호 체계는 Pack에 둡니다.
   - Unicode: 정규화와 문장 부호 같은 알고리즘은 표준 블록에, CLDR 로케일 자료는 Pack에 둡니다.
   - ISO 20022, XBRL, IBAN, ISIN, LEI: 전부 Pack에 둡니다.
5. 모델 프롬프트는 지시문이지 언어 규칙이 아닙니다. 표준 블록에 영어 기본값 하나를 두고, 다른 언어 프롬프트는 `prompt=` 인자로 넘깁니다.

Pack이 표준 블록과 이어지는 방법:

- 블록에 인자로 넘깁니다: `pii.mask(ctx, text, patterns=kr.patterns.PATTERNS)`, `date.resolve(ctx, text, today=today, rules=ko.date.resolve)`, `normalize(ctx, text, steps=ko.text.STEPS)`, `provider=`, `prompt=`. 표준 블록의 기본값은 어느 언어·국가에서나 맞는 것만 씁니다.
- 같은 설정을 앱 전체에 쓸 때는 Pack이 `Profile`을 제공하고 앱이 한 번 고릅니다: `App.development(profile=Profile.merge(ko.profile, kr.profile))`. 우선순위는 호출 인자, Profile, 블록 기본값 순입니다(3절).
- 자기 도구와 블록을 `<pack>.<주제>.<동사>` 이름으로 등록합니다. 앱은 `app.include(pack)`로 명시한 Pack만 씁니다.
- 의존은 한 방향입니다. Pack은 표준 블록을 쓰고, 표준 블록은 Pack을 import하지 않습니다 [CI]. 코어 테스트(`tests/`)도 Pack을 import하지 않습니다 [CI]. 예외는 없습니다. 그래서 `packs/`를 떼어 내도 코어 테스트는 그대로 돕니다.
- 하지 않는 것:
  - 표준 블록의 상태를 바꾸거나 몽키패치하기
  - `tystio.agent`의 `_`로 시작하는 내부 경로나 `__all__`에 없는 이름을 import하기 [CI]
  - 코어를 `contracts`, `sdk`, `blocks`, `bridge` 밖에서 import하기 [CI]. 예외는 `tystio.agent.app.pack`의 `Pack` 하나입니다. `kernel`·`ports`·`platform`·`adapters`·`_internal`은 코어 내부라 팩이 직접 쓰지 않습니다. 팩에 필요한 그 기능은 `sdk`가 다시 내보내고(`json_value`, `json_object`, `strict_json`), 짧은 인자 검사는 공용 코드 `tystio.packs._shared.checks`에 둡니다. 팩 테스트는 여기에 더해 앱 API(`tystio.agent`, `tystio.agent.app.pack`)를 쓸 수 있습니다 [CI].
  - `ctx`의 비공개 속성(`ctx._frame` 등)에 접근하기
  - 코어(`tystio.agent` 전체)의 문자열에 한글·한자·가나나 국가 전화 코드(`+82` 등)를 두기 [CI]. 독스트링, 주석, 전각·CJK 문장 부호는 검사하지 않습니다. 예외 목록(`ALLOWED`)은 비어 있고, 언어 자료가 아닌데 검사에 걸릴 때만 사유를 적어 추가합니다.
- 승격과 강등:
  - 두 개 이상의 Pack이 같은 모양의 결과를 주고받아야 하면 그 계약을 표준 블록으로 올립니다. 구현이 비슷할 뿐인 중복은 그대로 둡니다.
  - 표준 블록에 있던 것을 Pack으로 옮기는 일은 메이저 릴리스에서만 합니다.

### 1.3 Pack의 층과 그룹

Pack은 아래층만 import합니다. 같은 층끼리, 위층은 import하지 않습니다. 아래층 Pack도 자기 `pyproject.toml`의 `[tool.tystio] packs`에 이름을 적었을 때만 import합니다 [CI]. 그러면 그 팩의 extra에 아래층 팩 extra의 서드파티 의존성도 모두 적습니다 [CI](9.4절). 같은 층의 여러 Pack이 함께 쓸 것은 계약으로 만들어 표준 블록으로 올립니다.

| 층 | 그룹 | 담는 것 |
|---|---|---|
| 1 | `language` | 한 언어의 표현: 수사, 날짜 표현, 문자 정규화 |
| 2 | `locale` | 한 나라에서 무언가를 식별하고 표기하는 형식: 식별번호, 전화, 주소, 공휴일. 금액(`Money`)은 다루지 않습니다. CI는 `Money`를 이름으로 import하는지만 검사하고 [CI], 나머지는 리뷰로 봅니다. |
| 3 | `format`, `protocol` | 파일과 메시지의 구조 |
| 4 | `integration` | 외부 서비스 연동. 네트워크 호출은 이 그룹에만 둡니다. |
| 5 | `domain` | 거래 당사자의 금액, 권리, 의무를 계산하거나 판정하는 업무 규칙 |
| 6 | `governance` | 조직이 규제기관과 내부 통제에 대해 지는 의무의 판정 |

어느 그룹에 둘지는 위에서부터 처음 "예"가 나오는 곳으로 정합니다.

1. 조직이 규제기관이나 내부 통제에 대해 지는 의무(신고 대상인지, 접근을 허용하는지, 얼마나 보존하는지)를 판정하나요? → `governance`
2. 거래 당사자 사이의 금액, 비율, 자격, 권리, 의무를 계산하거나 판정하나요? → `domain`
3. 특정 외부 서비스를 실제로 호출하나요? → `integration`. 그 서비스의 요청·응답 구조도 이 팩에 둡니다.
4. 한 나라에서 사람·물건·장소·날짜를 식별하거나 표기하는 형식인가요? → 두 도메인 이상에서 쓰거나 도메인 밖에서도 쓰이면 `locale`, 한 도메인 안에서만 의미가 있으면 그 `domain`
5. 구조를 읽고 쓰나요? → 저장되는 파일·문서(HWPX, XBRL)는 `format`, 시스템 사이에 주고받는 메시지(ISO 20022, EDI)는 `protocol`
6. 한 언어의 표현인가요? → `language`

예:

| 팩 | 판정 |
|---|---|
| 대출 이자, 상환표 계산 | 2번 → `domain` |
| 세액, 4대 보험료, 급여 계산(규정 기반) | 2번 → `domain`(당사자의 금액) |
| 의심 거래 신고 대상 판정, 개인정보 보존 기간 | 1번 → `governance`(조직의 규제 의무) |
| OpenDART 공시 조회 | 3번 → `integration` |
| 주민등록번호 검증, 전화번호 표기 | 4번 → `locale` |
| HWPX 문서 읽기 | 5번 → `format` |
| 한국어 수사, 날짜 표현 | 6번 → `language` |

팩 폴더의 그룹은 `Pack(group=...)`과 같아야 합니다 [CI].

### 1.4 모듈 배치

- 하나의 모듈과 함수는 한 가지 일을 합니다.
- **표준 블록**은 `blocks/<주제>/`에 둡니다.
  - `block.py`: `@block` 함수와 인자 검사
  - `service.py`: 로직, 결과 dataclass, `<명사>Invalid` 예외, Profile 설정(`Setting`)
  - `verifiers.py`: 검증기(선택)
  - `provider.py`: Provider(선택)
  - `__init__.py`: 정렬된 `__all__`로 공개 이름을 다시 내보냄
  - 블록 경로와 이름 규칙은 2절에 있습니다.
- **코어의 나머지 부분**(`kernel`, `ports`, `platform`, `adapters`, `_internal`, `sdk`, `ext`, `bridge`, `devtools`)은 `__init__.py`를 비워 두고, 각 모듈이 자기 `__all__`을 가집니다. 공개 진입점은 `tystio.agent`, `tystio.agent.sdk`, `tystio.agent.app`이 내보냅니다(그래서 `sdk/__init__.py`는 비어 있지 않습니다).
  - 예외: 한 모듈을 패키지로 나눴으면 그 패키지의 `__init__.py`가 사용자가 쓰는 공개 이름을 정렬된 `__all__`로 다시 내보내고, 문서는 패키지 경로로 import합니다(지금은 `ext.integrations.otel`). `src` 안의 코드는 순환 import를 피하려고 이름을 정의한 하위 모듈에서 가져옵니다.
- **팩**은 `packs/<그룹>/<팩>/`에 두고, 주제당 모듈 하나를 둡니다.
  - 모든 팩에 있는 것: `pyproject.toml`(저장소 도구가 읽는 pytest 설정과 `[tool.tystio]`. 배포본이 아닙니다, 9.4절), `README.md`, `src/tystio/packs/<팩>/__init__.py`(Pack 정의와 도구 등록), `py.typed`, `tests/`
  - 주제 모듈 외에 둘 수 있는 것:
    - `_tools.py`: 모델이 쓰는 도구 함수
    - `profile`: 앱 전체에 쓰는 설정
    - `glossary.py`: 원어 용어표. `locale`, `domain`, `governance` 팩에는 반드시 둡니다 [CI].
    - `_pack.py`: 주제 모듈이 `@pack.block`을 쓸 때 순환 import를 피하려고 Pack을 따로 정의하는 곳
  - 공개 모듈은 끝에 `__all__`을 두고, 비공개 모듈(`_walk.py`, `_archive.py`)은 `__all__`을 두지 않습니다.
  - 여러 팩이 쓰는 언어·나라와 무관한 코드(날짜 계산, 정규식 조각, 숫자 접기, 인자 검사)는 `packs/_shared/src/tystio/packs/_shared/`에 한 벌만 두고, wheel에도 `tystio.packs._shared` 하나로 들어갑니다 [CI]. 팩은 `pyproject.toml`에 `[tool.tystio] shared = true`를 적고 `from tystio.packs._shared import limits`처럼 가져옵니다. 선언하지 않은 팩은 import할 수 없습니다 [CI]. 공용 코드는 코어 API를 늘리지 않고, 어떤 팩도 import하지 않습니다 [CI]. 공용 코드의 테스트와 테스트 도우미는 `packs/_shared/tests/`에 두고, `uv run python scripts/check_shared.py --link`가 만드는 `tests/shared` 링크로 각 팩의 테스트와 함께 실행됩니다. `scripts/test_pack.py`는 공용 코드를 쓰는 팩의 커버리지 100%에 `tystio.packs._shared`도 넣습니다.
- 리뷰 신호(0.2절): 팩 모듈 300줄, 팩 `_tools.py` 150줄, 함수 50줄, 팩 안 한 폴더에 이름 앞부분이 다른 모듈·폴더 8종을 넘으면 나눌지 검토합니다. 순환 복잡도 10과 분기 12개는 CI가 막습니다(10절).
  - 나누는 근거는 줄 수가 아니라 변경 이유입니다. 하나의 응집된 처리이고 같은 이유로 바뀌면 길어도 그대로 둡니다.
  - 나누다가 한 동작을 이해하려고 여러 파일을 오가야 하거나, 값 전달용 객체나 쓰는 곳이 하나뿐인 내부 API가 생기면 나누지 않습니다.

### 1.5 모델과 외부 호출

밖으로 나가는 호출은 세 가지로 나눕니다. "tystio가 보낼 내용을 만드는가, 상대가 모델인가"로 정합니다.

| 분류 | 판정 | 자리 | 감사 기록 |
|---|---|---|---|
| A. 단순 모델 호출 | tystio(블록, 레시피)가 프롬프트와 형식을 정하고 모델을 `요청 → 응답` 함수로 씀 | 계약은 `blocks/repository/model.py`(`ModelProvider`), 벤더 어댑터는 `ext/integrations/providers/`, 가장 낮은 호출은 `ctx.model` | `model_call` |
| B. 모델 SDK 기능 활용 | 벤더 SDK가 요청과 루프(도구, 스트리밍 요청, 에이전트)를 만들고 tystio는 HTTP만 중재 | `bridge/`: `transport`, `transport_httpx`, `bedrock_boto`, `proxy`, `ruleset*`, `anthropic`, `gemini`, `mistral`, `cohere`, `ollama`, `claude_agent`, 공통 부분(본문 상한, 대기 요청)은 `mediation` | `model_call` |
| C. 외부 서비스 호출 | 모델이 아닌 HTTP 서비스(공시, 결제 등) | `bridge/http.py`의 `http.client(ctx, provider)` | `service_call` |

- provider는 등록할 때 종류를 밝힙니다 [CI]: `app.provider(name, origins=[...], kind="model")`, 서비스는 `kind="service"`. 모델 호출과 서비스 호출은 권한·정책·감사에서 따로 다룹니다. 둘 다 데이터를 밖으로 내보내므로 레이블 검사에서는 공개(disclosure)로 봅니다.
- B의 중재는 응답을 흘려 보내지 않고 버퍼링합니다. `transport`, `bedrock_boto`, `proxy`는 상류 응답을 끝까지(기본 32 MiB까지, `bridge/mediation.DEFAULT_MEDIATED_BYTES`) 받아 기록한 뒤 SDK에 한 번에 돌려주므로, SDK가 스트리밍으로 요청해도 이벤트는 응답이 다 도착한 다음 한꺼번에 전달됩니다.
- `Context`는 벤더를 모릅니다. 벤더 SDK 클라이언트는 `bridge`의 함수(`anthropic_client(ctx)`)로 만듭니다.
- 모델 응답에서 JSON 객체를 찾는 일은 `kernel/digest.json_object_in` 하나로 합니다.
- 도구 연동(MCP, LangChain 도구, Claude Agent 도구 이름)은 모델 호출이 아니라 `tool_call`입니다.

## 2. 이름

- 공개 이름 규칙은 `tystio.agent.sdk.naming`과 `scripts/check_naming.py`를 따릅니다 [CI].
  - 이름의 각 부분은 밑줄 없는 소문자와 숫자로 씁니다.
  - 동작은 `VERBS`에 있는 동사로 씁니다.
  - 공개 import 경로에는 밑줄, 약어, 예약어를 쓰지 않습니다.
  - `__all__`로 내보내는 함수 이름은 승인된 동사 하나입니다(`parse`, `extract`, `validate`, `calculate`, `fetch` 등).
- 표준 블록은 경로가 하나입니다.
  - `<주제>.<동사>` 블록은 `tystio.agent.blocks.<주제>` 패키지에 두고 함수 이름을 동사로 씁니다(`pii.mask`는 `blocks/pii/block.py`의 `mask`).
  - 한 단어 블록은 같은 이름의 패키지에 둡니다(`classify`).
  - 한 주제에 블록이 여럿이면 같은 패키지의 `block.py`에 나란히 둡니다(`sql.generate`, `sql.query`).
  - `@block(role=...)`은 이 공개 이름이고, 표준 블록 목록은 `tystio.agent.blocks.catalog`가 가집니다.
- 팩과 팩 식별자의 이름 [CI]:

| 대상 | 규칙 |
|---|---|
| `language` Pack | ISO 639-1 코드(`ko`, `en`)로 짓고 `languages`에 그 코드를 적습니다. |
| `locale` Pack | ISO 3166-1 코드의 소문자(`kr`)로 짓고 `locales`에 대문자 코드를 적습니다. 도구 동사는 `validate`, `detect`, `normalize`, `parse`, `format`, `mask`, `extract`, `match`, `resolve`만 씁니다. |
| 그 밖의 Pack | 포맷, 표준, 서비스, 도메인의 낱말로 짓습니다. 나라 이름을 붙이지 않습니다(리뷰). 표준 블록 이름(`pii`, `sql` 등)은 `Pack(...)`이 거부합니다. |
| 식별자 | ASCII 영어, 세 단어 이하, 약어 금지. 공개 이름(`<팩>.<주제>.<동사>`)이 맥락을 주므로 함수 이름에 되풀이하지 않습니다. |
| 원어 용어 | 식별자로 쓰지 않습니다. `glossary.py`의 `TERMS`에 원어 용어와 식별자를, `AVOID`에 쓰지 않을 낱말과 대신 쓸 식별자를 적습니다. |
| 상수 | 숫자 낱말로 짓지 않습니다(`TWELVE`). |

- 코드에서 지키는 이름 관례:
  - 고정 상한은 `MAX_*`, 바꿀 수 있는 기본값은 `DEFAULT_*`
  - 인자 검사 함수는 `require_*(module, field, value)`. 코어 어디서나 쓰는 검사는 `kernel/checks.py`(`is_count`, `require_count`, `require_text`, `require_flag`) 하나에 두고 같은 검사를 모듈마다 다시 만들지 않습니다. 블록끼리만 쓰는 것은 `blocks/common.py`에 둡니다
  - 여러 곳이 쓰는 도구도 한 곳에만 둡니다: 소유자만 읽는 파일에 추가 쓰기 `ext/fileio.append_owned`(그룹·기타 사용자에게 열린 파일은 거부하고, `tighten_exposed=True`면 0600으로 바로잡은 뒤 씀. outbox 격리 파일이 이렇게 씀), 이벤트 루프마다 하나인 값(semaphore, lock) `platform/loops.PerLoop`, 말줄임 자르기 `kernel/text.shortened`, `scheme://host[:port]` 검사 `bridge/transport.bare_origin`, 여러 실패 중 첫 실패에 나머지를 적기 `sdk/execution/parallel._noting_the_rest`
  - 오류 경로 상수는 `MODULE`
  - 락은 `self._lock` 또는 `self._<대상>_lock`
- 예외 이름은 무엇이 일어났는지로 짓습니다. 자주 쓰는 접미사:
  - `Invalid`: 값이 계약에 맞지 않음
  - `Refused`·`Denied`: 정책이 거부함
  - `Failed`: 실행이 실패함
  - `Unavailable`: 의존성이나 서비스가 없음
  - `Corrupt`: 저장된 자료가 손상됨
  - `Exceeded`: 상한을 넘음

## 3. 공개 API

- 처리 대상은 위치 인자로, 옵션은 키워드 전용 인자(`*` 뒤)로 받습니다.
  - 기본값이 있는 인자는 키워드 전용입니다. 팩은 [CI] `TYS101`, 코어는 리뷰로 봅니다(bool은 `FBT002`가 코어에도 적용).
  - bool 인자는 키워드 전용입니다 [CI] `FBT001`·`FBT002`.
  - 위치 인자는 `ctx`를 포함해 4개 이하입니다 [CI] `PLR0917`.
  - 인자는 모두 6개 이하가 기준이고 팩은 [CI] `PLR0913`이 봅니다. 외부 API의 요청 구조를 그대로 옮기는 integration 어댑터(`encode`, `fetch`)는 `# noqa: PLR0913 -- 사유`로 넘길 수 있습니다. 코어의 조립 함수(`Runtime.local` 등)는 리뷰로 봅니다.
  - 인자를 줄이려고 설정 객체를 만들지 않습니다. 함께 바뀌고 함께 검사되는 값만 하나로 묶습니다. 서로 관련 없는 인자를 객체 하나에 넣어도 복잡성은 그대로입니다.
- 위치 전용 `/`는 함수를 받는 데코레이터와 래퍼(`ctx.delegate`, `run`/`arun`)에만 씁니다.
- 비동기가 먼저입니다.
  - 블록은 모두 `async def`이고 첫 인자는 `ctx`입니다.
  - 동기 진입점은 쌍으로 둡니다: `run`/`arun`, `check`/`acheck`. 동기 쪽은 실행 중인 이벤트 루프 안에서 부르면 `SdkError`로 거부합니다.
  - 비동기 닫기는 `aclose`입니다.
- `ctx`는 권한(principal, 호출 범위, 효과 저널)을 나르므로 블록과 효과에는 명시적으로 넘깁니다. 감사, 추적, Profile 같은 공통 관심사는 `@block` 래퍼가 처리하고, 입력만으로 결과가 정해지는 순수 함수는 `ctx`를 받지 않습니다.
- 표준 블록이 쓰는 `ctx` 메서드는 `invoke`, `annotate`, `parallel`, `release`이고, 팩은 외부 호출에 `http`도 씁니다. 감사 이벤트는 블록이 직접 내지 않고 sdk가 냅니다.
- Profile 설정:
  - `service.py`에 `<이름>: Setting[T] = Setting("<주제>.<인자>", check=require_x)`로 선언합니다.
  - 블록이 `@block(settings=[...])`로 Profile이 채울 인자를 선언합니다.
  - 블록 본문은 Profile을 읽지 않습니다.
  - 공개 이름, 시그니처, 팩 도구 ID, Profile 설정이 바뀌면 스냅샷을 갱신합니다 [CI]: `TYSTIO_UPDATE_PUBLIC_SURFACE=1 uv run pytest tests/project/test_project_public_surface.py`. 코어 API는 `tests/project/public_surface.json`, 팩 API는 `packs/_shared/tests/public_surface.json`에 따로 기록합니다. 코어 스냅샷은 `src/tystio/agent/_surface.py`가 Public·Extension으로 정한 모듈만 기록합니다. 그 밖의 모듈은 Internal이라 스냅샷 없이 바꿀 수 있고, 팩은 Public·Extension 모듈로만 코어를 import합니다. 애플리케이션이 쓸 새 모듈은 `PUBLIC`에, 바깥 구현이 맞출 프로토콜 모듈은 `EXTENSION`에 더합니다.
- 확장은 코어를 고치지 않고 정해진 지점으로 합니다: Profile/Setting, Provider, `Pack(extends=)`, `tystio.agent.bridge.http.client`.
  - 변경의 폐쇄성(A4): 기존 확장 계약으로 표현되는 기능을 더할 때 고치는 곳은 아래뿐입니다. `Kernel`, `Runtime`, `Context`를 함께 고쳐야 한다면 경계가 모자란다는 신호이고, 계약을 먼저 고칩니다.

    | 새 기능 | 고치는 곳 |
    |---|---|
    | 언어·국가·도메인 팩 | 새 팩, 등록 정보(루트 `pyproject.toml`), 테스트 |
    | 모델 제공자 | 그 어댑터, 등록 정보, 테스트 |
    | 감사 싱크, 효과 저널, 검증기 | 그 구현, 등록 정보, 테스트 |

  - 확장 지점에는 바깥 구현 하나를 더하는 계약 테스트를 둡니다(예: `JournalContract`, `tests/blocks/test_blocks_verifier_contract.py`). 계약 테스트가 없는 확장 지점을 고치면 그 테스트를 함께 만듭니다.
- 동적 속성 접근(`getattr`, `hasattr`)은 금지하지 않습니다. 문제는 내부 계약이 암묵적인 것입니다. 속성 탐색은 경계에서 한 번만 하고, 안쪽은 확정된 타입을 씁니다.

  | 쓰는 곳 | 판단 |
  |---|---|
  | 내부 필수 기능이 있는지 추측하기 | 금지. 타입이나 `Protocol`로 요구합니다 |
  | 판정에 영향을 주는 속성에 임의 기본값 주기 | 금지 |
  | 선택적 확장 기능 찾기 | 정해진 경계에서 허용 |
  | 외부 SDK 호환, 직렬화·리플렉션, 테스트 도구 | 허용 |
  | 진단 정보 모으기 | 계약에 따라 허용 |
  - 런타임이 주입하는 확장 지점(저널, 감사 싱크, 서명기)은 작은 `Protocol`로, 함수 하나면 되는 것(clock, ID 생성)은 `Callable` 별칭으로 정의합니다. 쓰는 쪽은 구현이 아니라 이 타입에 의존합니다.
  - 블록의 Provider는 비동기 호출 하나를 감싼 frozen dataclass(`JsonProvider` 계열)입니다. 구현은 `ParserProvider.pymupdf()` 같은 클래스 메서드로 만듭니다.
  - Verifier는 `verifier_version`을 가진 클래스입니다.
- 이름(`<팩>`)이나 도구 ID가 이미 설치된 팩과 겹치면 `app.include`가 거부합니다.

## 4. 타입과 데이터

- mypy strict를 통과합니다 [CI]. `# type: ignore`는 타입 정보가 없는 외부 라이브러리 import에만 씁니다. 타입을 좁히는 검사 함수는 `bool` 대신 `TypeGuard`를 돌려줍니다.
  - 도달할 수 없는 코드는 오류입니다 [CI] `warn_unreachable`. 죽은 코드면 지우고, 실행 중에 정말 오는 값이면 타입을 넓힙니다. 받은 값을 다시 검사하는 함수(설정 `check`, 거부·검증 경로)는 매개변수를 `object`로 받습니다.
- 최신 문법을 씁니다: `X | None`과 PEP 695 제네릭 [CI] `UP`. 새 별칭은 `type X = ...`로 씁니다. `Clock = Callable[...]` 같은 기존 대입식 별칭은 런타임에 호출 타입으로도 쓰여 그대로 두고, 이 부분은 리뷰로 봅니다.
- 값의 종류가 정해져 있으면 문자열 대신 타입으로 표현합니다.
  - 상태와 종류: `StrEnum`
  - 작은 결과 표시: `Literal`
  - 같은 이름이나 속성(`x`, `x.kind`)을 세 가지 이상의 문자열과 비교하지 않습니다(`match`의 `case` 포함, [CI] `TYS104`).
  - Enum이나 `Literal` 값마다 갈라지는 `if`/`elif`가 모든 값을 다뤄야 하면 값마다 `is`로 비교하고 끝에 `typing.assert_never(value)`를 둡니다(예: `certainty_of`, `PolicyHolder.denial_reason`). 값을 더하면 mypy가 다루지 않은 곳을 모두 알려 줍니다. 나머지 값이 모두 같은 처리를 받는 것이 의도인 곳(허용 목록 뒤의 거부, 기본값)에는 두지 않습니다.
  - 중재가 내장 규칙으로 거부한 사유는 `kernel/reasons.RefusalReason`, 감사 `decision`은 `sdk/audit/emitter.AuditDecision`(판정·공개·승인·효과 상태 Enum과 `Outcome`)입니다. 사용자가 만든 규칙과 guard는 다른 문자열도 돌려줄 수 있습니다.
- 함수 인자와 dataclass의 JSON Schema는 `sdk/schema.py` 하나가 만듭니다(구조화 출력, Claude 도구). `Annotated[T, "설명"]`의 문자열은 `description`이 됩니다. 도구 인자는 변환 없이 함수에 가므로 `Decimal` 인자는 문자열로 받습니다(구조화 출력은 문자열과 숫자를 모두 받아 `Decimal`로 바꿉니다).
- 결과 값은 frozen dataclass로 둡니다.
  - 생성 시 검사는 `__post_init__`에서 합니다.
  - 정규화가 필요하면 `object.__setattr__`를 씁니다.
  - 고칠 수 있는 dataclass는 비공개 작업 상태(`_Walk`, `_RunLedger`)에만 씁니다. 값 객체와 작업 상태를 구분하고, 작업 상태까지 frozen으로 만들지는 않습니다.
- 설정과 플래그:
  - 서로 배타적인 설정은 bool 여러 개 대신 Enum이나 구별되는 설정 타입으로 둡니다. 새 플래그를 더하기 전에 기존 상태 모델로 표현할 수 있는지 봅니다.
  - 설정 사이의 제약은 설정 객체를 만들 때 검사합니다.
  - 같은 설정을 여러 구성요소가 각자 해석하지 않습니다. 한 구현만 쓰는 설정은 그 구현이 가집니다.
  - 기본값은 공식 정의 위치를 하나만 가집니다. 여러 함수가 같은 정책 기본값을 쓰면 `DEFAULT_*` 상수 하나를 함께 씁니다.
- 영속 형식(영수증, 정책 번들, 효과 저널, 감사 이벤트, 실행 기록, 복구 상태, 재생 기록):
  - 저장되는 자료형과 내부 작업용 자료형을 나눕니다. 공개 Python API가 그대로여도 저장 형식이 바뀌면 호환성 변경입니다.
  - 형식을 바꾸면 이전 버전의 실제 데이터 fixture(`tests/project/fixtures/`)를 지금 버전이 읽는지 확인합니다 [CI] `test_project_data_compatibility.py`.
  - 직렬화 결과가 바뀌면 서명·다이제스트·복구에 미치는 영향을 확인하고, 없어진 필드와 새 필드를 읽을 때의 처리를 정합니다.
- JSON으로 내보내기:
  - 결과 값은 `kernel/values.py`의 `json_value` 하나로 바꿉니다: dataclass는 필드 객체, `Decimal`은 문자열, Enum은 값, 날짜는 ISO 형식이 됩니다.
  - 필드를 그대로 옮기는 `to_dict()`는 두지 않습니다. 모양이 필드와 다를 때만 `to_dict()`를 두고, `json_value`가 그것을 씁니다(예: `ParsedPeriod`의 ISO 기간, dart `Filing`의 `url`).
  - 숫자 값은 JSON에서 문자열입니다.
- 상수는 읽기 전용으로 둡니다: `frozenset`, `tuple`, `MappingProxyType` [CI]. JSON으로 내보낼 때는 그 자리에서 `dict(...)`로 바꿉니다. 모듈 전역의 변경 가능한 상태는 두지 않고, 프로세스 단위 등록부는 weakref로만 둡니다.
- 결과의 모양은 뜻으로 정합니다. 튜플 길이는 리뷰 신호입니다.

  | 결과 | 모양 |
  |---|---|
  | 독립적인 뜻을 가진 속성의 조합 | 이름 있는 결과 타입(frozen dataclass) |
  | 공개 API에서 앞으로 늘어날 수 있는 복합 결과 | 이름 있는 결과 타입 |
  | 같은 종류의 순서 있는 값(색 채널, 좌표), 수학·표준 구조 | 튜플 |
  | 내부에서 잠깐 풀어 쓰는 값 | 튜플 |

  - 팩의 공개 함수가 종류가 다른 값 3개 이상을 튜플로 돌려주면 CI가 막습니다 [CI] `TYS102`. 같은 모듈의 타입 별칭도 풀어서 봅니다. `tuple[bool, bool]`처럼 짧아도 뜻이 불분명하면 리뷰에서 이름 있는 타입을 요구합니다.
- 금액과 비율:
  - `Decimal`로 다룹니다. 팩에서는 `float()`를 쓰지 않습니다 [CI].
  - 공개 함수는 `float` 인자를 받지 않습니다(`Decimal`, `int`, 숫자 문자열). 예외는 Verifier가 읽는 출력 JSON의 숫자입니다. 표준 JSON 해석에서 소수는 `float`가 되므로 받되, 곧바로 `Decimal(str(value))`로 바꿉니다(finance `loan/verifiers.py`).
  - 이자율(`require_rate`)은 0–1입니다. 할인율과 수익률(`npv`, `irr`)은 음수 금리가 있으므로 -1보다 크면 받습니다.
  - 반올림 방식과 자릿수를 명시합니다. 법·규정·표준이 정한 방식(절사, 은행가 반올림 등)이 있으면 그것을 따르고 규칙 데이터(9.3절)나 상수에 근거와 함께 둡니다. 정한 것이 없을 때만 `ROUND_HALF_UP`을 씁니다. `-0`은 돌려주지 않습니다.
  - 계산은 정밀도를 정한 `localcontext` 안에서 합니다. 숫자 읽기 팩은 `contracts.number`의 `PRECISION`과 `normalize`를 씁니다.
- 바뀔 수 있는 정책과 여러 번 쓰는 뜻 있는 값에 이름을 붙입니다. 숫자의 크기는 기준이 아닙니다.

  | 값 | 둘 곳 |
  |---|---|
  | 재시도 횟수, 시간 제한, 메모리·크기 상한 | 이름 있는 상수(`DEFAULT_*`, `MAX_*`)나 설정 |
  | 업무 기준값 | 이름 있는 도메인 상수 |
  | 법령·규정 기준 | 출처가 있는 규칙 데이터(9.3절) |
  | 표준 프로토콜 값 | 표준 타입이나 뜻 있는 상수 |
  | 단순 인덱스, 자명한 구조 연산(`pixels[:3]`, `months * 12`) | 그대로 |

  - 팩에서 이름이 정책을 뜻하는 매개변수의 기본값이나 키워드 인자(`retries=3`, `timeout=30`, `max_items=50`)에 숫자를 바로 쓰면 CI가 막습니다 [CI] `TYS103`. 상수는 모듈 맨 위, import 바로 아래에 모읍니다.

## 5. 오류

- 메시지 형식은 `<경로>: <인자>: <문제>`입니다 [CI]. 고칠 방법까지 적는 것은 리뷰로 봅니다.
  - 경로는 `src/tystio` 기준 모듈 경로입니다. 모듈마다 `MODULE = "<경로>"`를 두고 `f"{MODULE}: ..."`로 씁니다. 자기 경로를 문자열로 직접 쓰지 않습니다 [CI].
  - 경로는 사용자가 호출한 공개 API 위치를 가리켜도 됩니다.
  - CI는 `ValueError`, `TypeError`, `SdkError`의 문자열 메시지만 검사합니다. 다른 예외도 같은 형식을 씁니다.
  - 다른 오류를 감싸면 안쪽 메시지를 경로째 잇습니다.
- 어떤 예외를 쓸지:
  - 인자와 설정이 잘못됨 → `ValueError`. 팩은 타입이 틀린 입력에도 `TypeError` 대신 `ValueError`를 씁니다.
  - `sdk`와 그 위층의 실행 오류 → `SdkError`의 하위 클래스
  - 블록에서 모델·Provider의 응답이 계약에 맞지 않음 → `<명사>Invalid(BlockInvalid)`
  - `kernel`·`ports`·`platform`·`adapters`·`_internal`은 `sdk`를 import할 수 없으므로, `ext`는 저장소·통합의 오류가 `sdk`의 실행 오류가 아니므로 영역별 기반 클래스(`PersistenceError` 등)를 `Exception`에서 만듭니다.
  - 보안 판정 거부(`MediationDenied`, `ApprovalError`, `*Refused`)의 메시지는 snake_case 사유 코드(`dispatch_deadline_passed`)이고, 예외의 `.reason`에도 같은 값을 둡니다. 감사 기록과 테스트는 이 코드로 판정합니다.
  - 팩의 외부 서비스 응답 오류는 팩의 `ResponseError`로 냅니다.
- `except` 안에서 다시 raise할 때는 항상 `from`을 씁니다. 안쪽 오류에 비밀이나 내부 세부가 있으면 `from None`을 씁니다.
- `except Exception`은 다시 raise하거나 로그를 남기거나, `noqa: BLE001`로 안전한 값으로 바꾸는 경계임을 표시합니다 [CI].
- 모호한 입력은 추측하지 않습니다. 팩 함수는 동사마다 다음처럼 답합니다.

| 동사 | 읽을 수 없거나 모호한 입력 |
|---|---|
| `parse`, `normalize`, `calculate` | `ValueError` |
| `extract`, `detect` | 건너뛰고 찾은 것만 튜플로 돌려줌 |
| `resolve` | `None` |
| `validate` | `Validation(valid=False, reason=...)` |
| 값이 없을 수 있는 응답 필드 | `None`. 0이나 빈 문자열로 바꾸지 않음 |

## 6. 부수 효과와 동시성

- 외부 호출은 `ctx`를 통해서만 합니다. 팩의 HTTP 호출은 `http.client(ctx, provider)`(`from tystio.agent.bridge import http`)로 하고, 자격 증명은 `CredentialTransport`로 붙입니다.
- 현재 시각을 직접 읽지 않습니다 [CI]: `datetime.now`, `date.today`, `utcnow`, `time.time`, `time_ns`. `platform/clock.py`의 `wall_clock` 하나만 시각을 읽고, 나머지는 `clock: Clock`을 받거나 `wall_clock`을 기본값으로 씁니다.
  - 시각이 필요한 객체는 `clock: Clock`(`kernel/clock.py`)을 받습니다.
  - 마감 시간 측정에는 `time.monotonic`을 써도 됩니다.
- 무작위 식별자를 직접 만들지 않습니다 [CI]: `uuid1`, `uuid4`, `uuid7`. 식별자(run·operation·event·요청)는 `platform/ids.py`의 `new_id`로 만들고, 테스트와 재현 실행은 `ids_from(...)`으로 바꿉니다.
  - 비밀 토큰(승인 요청, permit, 서명 키 ID)은 `secrets.token_hex(<이름>_BYTES)`로 만들고 바꿀 수 없게 둡니다.
- 함께 해석하는 상태는 한 번의 조회로 얻습니다(B2). 정책 기준과 정책 버전처럼 짝을 이루는 값을 따로 읽지 않고, 그 상태를 가진 객체가 내주는 스냅샷 하나에서 읽습니다(예: `PolicyHolder.snapshot()`). 새 관리 서비스나 전역 락을 더하지 않고 기존 소유 객체의 책임을 넓힙니다.
- 자원의 획득과 해제는 짝을 이룹니다(B3): `open`/`close`, `acquire`/`release`, `register`/수명 종료, `start`/`stop`, `create_task`/완료·취소·회수, `subscribe`/해제, `begin`/완료·실패·복구 가능 상태. 획득하는 모든 경로는 정상 완료, 입력 오류, 내부 예외, 취소, 시간 초과, 부분 초기화 실패, 두 번 닫기를 처리하고, 이 경로를 테스트합니다.
- 캐시와 판정 근거를 나눕니다(B4).
  - 캐시는 비우거나 퇴출해도 계약상 결과가 같아야 합니다. 호출 횟수와 속도만 달라집니다.
  - 판정 근거는 계약상 유효 기간 동안 보존합니다. 자료구조의 크기 한도나 퇴출 정책이 판정을 바꾸지 않습니다.
  - 저장소의 한도에 닿으면 정해진 실패나 제한으로 드러냅니다.
  - 캐시가 있는 판정은 캐시 사용, 캐시 없음, 강제 퇴출, 한도 도달에서 같은 뜻의 결과가 나오는지 테스트합니다.
- 스레드 사이에서 공유하는 상태는 `threading.Lock`으로 지킵니다. 블로킹 I/O(파일 저널, 문서 파싱)는 `asyncio.to_thread`나 offload로 이벤트 루프 밖에서 합니다.
- 루프 안에서 바뀌는 이름은 10개 이하로 두고, 상태는 객체 하나에 담습니다([CI] `TYS105`).
- 다섯 번 이상 이어지는 분기 대신 경우별 함수 표를 씁니다([CI] `TYS106`). 예: ko·en·zh `date.READERS`(정규식 그룹 이름 → 읽는 함수).
- 여러 단계로 쓰는 일(파일 교체, offset 기록, 녹화 저장, 감사 이벤트)은 세 가지를 지킵니다. 크래시 주입 테스트(`tests/ext/test_ext_crash_points.py`)에 단계마다 경우를 더합니다.
  - 되돌릴 수 없는 효과보다 의도를 먼저 기록합니다. 자리 예약, 보관 이름처럼 효과가 남길 흔적을 효과보다 먼저 남기고, 실패하면 거둡니다.
  - 값은 사건이 일어난 때 정합니다. 나중에 한꺼번에 쓰는 기록도 그때의 버전·시각·상태를 담습니다(예: 정책 변경 이벤트의 버전).
  - 검증과 판정은 알리기 전에 끝냅니다. 완료 감사 이벤트와 관찰자 알림은 검증을 통과한 뒤에 냅니다.
- "없음"과 "모름"은 통과가 아닙니다. 검증기는 읽을 필드가 없거나 대상이 dict가 아니면 PASS하지 않고(`tests/blocks/test_blocks_verifier_contract.py`가 모든 검증기에 확인합니다), 선택 기능이 없는 확장 지점은 안전한 쪽으로 동작하거나 경고합니다.

## 7. 보안과 입력 한도

- 외부 입력에는 크기·개수·깊이의 상한을 둡니다.
  - 상한은 `MAX_*` 상수로 두고, 공개 함수 입구에서 검사합니다.
  - 언어·지역 팩의 텍스트 입력은 공통 기준을 따릅니다(`tystio.packs._shared.limits`): 값 하나를 통째로 읽는 함수(`parse`, `resolve`, `validate`)는 256자, 긴 텍스트를 훑는 함수(`extract`, `detect`, `compose` 같은 변환)는 1,000,000자입니다. 입구에서 `value_text`·`running_text`로 검사하고, 넘으면 `ValueError`입니다. 날짜 `resolve`만은 넘는 입력을 모델에게 넘기도록 `None`을 돌려줍니다.
  - 금액·코드처럼 형식이 정해진 도메인 필드는 더 짧은 자체 상한을 둘 수 있습니다(finance `MAX_TEXT`, dart `amount.MAX_TEXT`).
  - 바꿀 수 있는 상한은 `DEFAULT_*`를 기본값으로 하는 설정 객체에 두고, 만들 때 검사합니다.
- 휴리스틱 텍스트 규칙(숫자·수량·날짜 읽기)을 바꾸면 그 팩의 `tests/corpus/*.tsv` 기준 말뭉치가 그대로 통과해야 합니다. 회귀는 말뭉치가 아니라 코드를 고쳐 해결합니다. 말뭉치에는 올바른 결과만 적고, 틀리게 읽는 문장은 따로 표시해 두지 않고 같은 변경에서 코드를 고칩니다. 새 규칙에는 잡아야 할 문장과 건드리지 말아야 할 문장을 함께 더합니다.
- 신뢰할 수 없는 텍스트에 쓰는 정규식은 선형 시간이어야 하고, 긴 적대적 입력 테스트를 둡니다(언어 팩은 `test_<팩>_limits.py`). 테스트는 절대 초가 아니라 입력을 8배로 늘렸을 때 CPU 시간이 몇 배 느는지를 같은 순간에 재서 확인합니다(`tystio.agent.sdk.testing`의 `text_growth`·`size_growth`, 코어 테스트와 팩 테스트가 함께 씁니다). 병렬 부하에서도 결과가 흔들리지 않습니다.
- 팩의 정규식은 `\d` 대신 `[0-9]`로 숫자를 찾습니다 [CI]. `\d`는 아라비아-인도 숫자(`٣`) 같은 다른 문자 체계의 숫자도 맞춥니다. 전각 숫자(`３`)는 공개 함수 입구에서 `_shared.digits.ascii_digits`로 접습니다(길이와 위치는 그대로). NFKC 전체 정규화는 한글 호환 자모(`ㅋ`)까지 바꾸므로 쓰지 않습니다.
- 개인정보 마스킹(`pii.mask`)은 숫자를 ASCII로 접은 사본에서 패턴을 맞추고 원문의 같은 위치를 가립니다. 패턴은 `[0-9]`로 쓰면 되고, 전각이나 다른 문자 체계의 숫자로 쓴 번호도 가려집니다. `\d`는 다른 문자 체계의 숫자도 맞춥니다.
- 비밀값은 감사 기록, 로그, 에러 메시지, `repr` 어디에도 남기지 않습니다. `field(repr=False)`를 쓰거나 `__repr__`이 `<hidden>`을 출력하게 합니다.
- JSON 응답은 크기를 먼저 확인하고, 너무 깊은 JSON(`RecursionError`)은 응답 오류로 바꿉니다. `json.loads`를 감싸는 `except`는 `ValueError`와 함께 `RecursionError`도 잡습니다.
- JSON은 `tystio.agent.kernel.digest` 하나로 다룹니다.
  - 읽기: `strict_json`(중복 키, NaN·Infinity, 256단 넘는 중첩을 `JsonRefused`로 거부). 다른 프로그램이 만든 값(도구·모델 결과)은 `exact_json`(정밀도를 잃는 실수도 거부). 이 모듈 밖에서 `json.loads`, `json.load`, `JSONDecoder`, 응답의 `.json()`을 쓰지 않습니다 [CI].
  - 다이제스트·서명·같음 비교용 쓰기: `canonical_json`, `canonical_bytes`
  - JSON 값으로 깊은 복사: `json_copy`
  - 모델 응답에서 객체 찾기: `json_object_in`
  - 사람이 읽는 출력(CLI, 프롬프트, 로그)만 `json.dumps`를 직접 씁니다.
- 정규식 선택지를 낱말 목록으로 만들 때는 각 낱말에 `re.escape`를 씁니다.
- XML은 DOCTYPE·ENTITY를 거부하고 요소 수에 상한을 둡니다.
- 압축은 풀기 전에 항목 수, 항목별 크기, 전체 크기를 확인하고 `..` 경로를 거부합니다.

## 8. 선택 의존성

- 선택 의존성은 extra(`tystio-agent[otel]`)로 설치합니다.
- 선택 의존성을 쓰는 모듈은 맨 위에서 `try: import ... except ImportError`로 불러옵니다. 없으면 경로와 설치 안내를 붙여 `ImportError`를 다시 냅니다. 모듈 자체가 선택 부분이므로, 코어의 나머지는 이 모듈을 import하지 않습니다.
- 한 함수만 선택 의존성을 쓰면 그 함수 안에서 import합니다.
- 타입에만 필요하면 `TYPE_CHECKING` 아래에서 import합니다.
- 설치 안내는 `INSTALL_HINT = "install the optional dependency with: pip install 'tystio-agent[<extra>]'"` 형식으로 씁니다.
- 팩의 서드파티 의존성도 같습니다. 의존성은 그 팩 이름의 extra에 적고(9.4절), 코어만 설치한 환경에서 팩을 import하면 `pip install 'tystio-agent[<팩>]'`를 안내하는 `ImportError`를 냅니다(예: `tystio.packs.pdf._reader`). 안내 문장은 `tystio.agent.sdk.errors.install_hint("<팩>")`로 만듭니다.

### 8.1 팩이 쓰는 라이브러리

팩은 바퀴를 다시 만들지 않습니다. 공개된 형식·프로토콜·표준을 다루는 검증된 라이브러리가 있으면 그것을 팩 extra로 씁니다.

- 직접 구현은 아래 중 하나일 때만 하고, 이유를 PR에 적습니다.
  - 쓸 만한 라이브러리가 없습니다(예: `hwpx`).
  - 신뢰할 수 없는 입력을 읽는데 라이브러리가 7절의 한도(크기·개수 제한, DOCTYPE 거부)를 지킬 수 없고, 필요한 것이 읽기의 일부뿐입니다. `xlsx`·`docx`·`pptx`는 이 이유로 `packs/_shared`의 한도 있는 ZIP·XML 리더로 본문과 표만 읽습니다. 쓰기나 서식처럼 범위가 넓어지면 라이브러리로 옮깁니다.
  - 필요한 부분이 짧은데 라이브러리가 그보다 훨씬 큰 의존성을 끌어옵니다.
- 고르는 기준:
  - 라이선스: 그 팩 extra가 설치하는 모든 배포본(하위 의존성 포함)이 MIT, BSD, Apache-2.0, ISC, MPL-2.0, PSF-2.0 같은 허용 목록만으로 충족되어야 합니다 [CI]. GPL·LGPL·AGPL과 라이선스를 밝히지 않은 배포본은 실패합니다. 메타데이터에 라이선스가 없는 배포본은 그 저장소에서 확인해 `scripts/test_pack.py`의 `REVIEWED`에 적습니다.
  - 버전: 패키지 색인의 이름으로 `이름>=하한,<다음 메이저`처럼 적습니다 [CI]. URL이나 경로 의존성은 쓰지 않습니다 [CI].
  - 알려진 취약점이 없어야 합니다 [CI](`audit`).
  - Python 3.12·3.13·3.14용 wheel, 최근의 릴리스, 타입 정보(`py.typed`나 stub)는 리뷰로 봅니다.
- 붙이는 순서는 13절 "새 팩 체크리스트"의 4단계와 같습니다. extra에 적으면 `test_pack.py`가 그 extra만 설치한 환경에서 테스트와 라이선스를 확인합니다.

### 8.2 설계 결정 기록(ADR)

아래 중 하나를 더하는 PR은 `docs/adr/`에 ADR을 함께 씁니다(`docs/adr/0000-template.md`를 복사해 다음 번호로).

- 프로토콜, 파일 형식 파서, 범용 엔진(스키마, 검증, 재시도, 정책 평가 등)을 직접 구현할 때. 공개된 라이브러리가 있으면 그것이 왜 맞지 않는지 적습니다(8.1절).
- 코어의 필수 의존성을 더할 때.
- 배포본이나 저장소 구조처럼 되돌리기 어려운 결정을 바꿀 때.

ADR은 Problem, Existing Solutions, Why Insufficient, Decision, Complexity Cost, Verification, Removal Criteria를 이 순서로 적고 `docs/adr/README.md`의 목록에 더합니다 [CI]. 직접 구현의 Verification에는 참조 구현과 비교하는 차등 테스트를 둡니다(11절). 결정을 바꾸면 새 ADR을 쓰고 기존 ADR은 지웁니다. 평가만 하고 결정을 미룬 주제는 ADR이 아니라 `ROADMAP.md`의 "Open evaluations"에 적습니다.

## 9. 팩 구현

### 9.1 도구

- `_tools.py`는 모델이 쓰는 도구 함수만 둡니다.
  - 도구 함수는 `async def <동사>_<주제>`이고, 주제 모듈의 동기 함수를 부릅니다.
  - 결과는 `json_value(...)`, 그 목록, 또는 문자열로 돌려줍니다. 금액과 수는 문자열로 내보냅니다.
- 도구는 `__init__.py`에서 `pack.tool(name="<주제>.<동사>")(_tools.<동사>_<주제>)`로 등록합니다. 팩 이름은 앞에 자동으로 붙습니다.
- 블록은 `@pack.block(role="<팩>.<주제>.<동사>")`로 등록합니다. role에는 팩 이름까지 적습니다.
- `_tools.py`의 docstring은 모델이 읽는 도구 설명입니다. 받는 값, 돌려주는 값, 값의 형식을 적습니다.

### 9.2 그룹별 규칙

- **`integration`**:
  - 주제 모듈을 순수 함수 `encode`(요청 만들기)와 `parse`(응답 읽기), 그리고 `ctx`를 받는 `fetch` 블록으로 나눕니다.
  - `fetch`는 상태 코드와 응답 크기를 확인합니다.
  - 실제 서비스 테스트는 별도 CI 작업으로 둡니다.
- **`format`**: 파싱은 `asyncio.to_thread`에서 합니다. `document.parse`의 Provider를 내보냅니다.
- **`domain`**:
  - 입력은 `require_*` 함수로 검사합니다.
  - Verifier는 같은 함수로 다시 계산합니다. 값이 없으면 `UNKNOWN`, 잘못된 값이면 `FAIL`이고, 불일치 사유는 `*_mismatch`입니다.

### 9.3 규정 기반 Pack

법이나 규정의 수치로 계산하는 Pack은 아래를 따릅니다. 당사자의 금액을 계산하면(세무, 노무, 보상 기준) `domain`, 조직의 규제 의무를 판정하면 `governance`입니다(1.3절). `_rules` 폴더가 있는 팩은 `scripts/check_rules.py`가 검사합니다 [CI](14.6.1절).

- 규정 수치와 항목은 `_rules/y<연도>/<주제>.py`에 둡니다. 이 모듈에는 frozen dataclass 인스턴스와 상수만 두고, 함수, 분기, 입출력은 두지 않습니다 [CI]. 항목의 모양(dataclass)은 `_rules/__init__.py`에 둡니다.
- 규칙 항목은 `id`(ASCII), `term`(원어 용어), `source`(근거 조문), `effective`(적용 기간)를 가집니다. 규정이 반올림·절사 방식과 단위를 정하면 그것도 항목에 적습니다.
- 로직 모듈은 규정 수치를 직접 쓰지 않고 규칙 데이터를 읽습니다. 항목별 처리는 분기 대신 규칙 표를 읽는 엔진 하나로 합니다.
- 연도가 바뀌면 연도 폴더를 더합니다. 지난 연도는 오류만 고치고 CHANGELOG에 적습니다.
- 계산 결과는 `applied`(적용한 규칙 id)를 담고, Verifier는 같은 규칙 데이터로 다시 계산합니다.
- 규칙 id마다 테스트가 하나 이상 있고, 기대값은 공식 계산 사례에서 가져옵니다.

### 9.4 배포

- 배포본은 둘입니다. 코어 `tystio-agent`(루트 `pyproject.toml`)와 모든 팩을 담은 `tystio-packs`(`packs/pyproject.toml`)입니다. 팩마다 따로 배포본이나 PyPI 프로젝트를 만들지 않습니다(0.3의 `motif-pack-*`는 올리지 않습니다). 두 배포본은 같은 버전으로 함께 내고, `tystio-packs`는 같은 버전의 `tystio-agent`를 요구합니다(`tystio-agent==<버전>`). 릴리스마다 `dist/`에는 두 배포본의 wheel과 sdist 네 파일만 있습니다(ADR 0009).
- 저장소는 uv 작업 공간입니다(루트 `[tool.uv.workspace] members = ["packs"]`). 개발 환경(`make setup`)은 `tystio-packs[all]`을 편집 설치합니다.
- 팩의 정보가 있는 곳:
  - 서드파티 의존성: `packs/pyproject.toml`의 팩 이름 extra(`pdf = ["pypdf[crypto]>=7.3.1,<8"]`, 없으면 `ko = []`). 고르는 기준과 버전 범위는 8.1절에 있습니다. `all`은 모든 팩 extra의 합집합입니다 [CI]. 아래층 팩을 import하는 팩의 extra는 그 팩 extra의 의존성도 담습니다 [CI].
  - 코어의 팩 extra: 루트 `pyproject.toml`의 `<이름> = ["tystio-packs[<이름>]==<버전>"]`, `all = ["tystio-packs[all]==<버전>"]` [CI]. 사용자는 코어 extra로 팩을 설치합니다.
  - entry point: `packs/pyproject.toml`의 `[project.entry-points."tystio.packs"]`에 `<이름> = "tystio.packs.<이름>:pack"`. 코어는 팩 entry point를 두지 않습니다 [CI].
  - 빌드 경로: `packs/pyproject.toml` wheel의 `packages`(`<그룹>/<팩>/src/tystio`)와 `dev-mode-dirs`(편집 설치), sdist의 `only-include`(`<그룹>/<팩>`) [CI].
  - 그룹: 폴더 `packs/<그룹>/`.
  - `packs/_shared` 사용(`shared = true`)과 import할 아래층 팩(`packs = ["ko"]`): 팩 폴더의 `pyproject.toml`의 `[tool.tystio]`.
- 팩 폴더의 `pyproject.toml`은 저장소 도구(pytest, 검사 스크립트)만 읽고 빌드하지 않으므로 `[project]` 표를 두지 않습니다 [CI]. `test_pack.py`가 팩 폴더에서 pytest를 실행하므로 pytest 설정은 그 폴더에 있어야 하고, 팩만의 설정도 그 옆에 두어 팩과 함께 옮기고 지웁니다. 서드파티 의존성은 실제로 배포되는 `packs/pyproject.toml`의 extra에만 적어 같은 목록이 두 곳에 생기지 않게 합니다.
- `LICENSE`와 `py.typed`: 코어 wheel에는 루트 `LICENSE`, `tystio-packs` wheel에는 같은 내용의 `packs/LICENSE`가 들어갑니다 [CI]. 팩마다 `py.typed`를 둡니다.
- 사용자는 `pip install "tystio-agent[<이름>]"`으로 설치합니다. 이 extra는 `tystio-packs`와 그 팩의 서드파티 의존성을 함께 설치합니다. `tystio-packs`가 설치되면 모든 팩이 `tystio-agent pack list`에 나오고, 서드파티 의존성이 없는 팩은 그대로 import됩니다. 코어만 설치하면 팩은 하나도 없습니다 [CI].
- 버전은 `scripts/set_version.py`로 바꿉니다. 두 `pyproject.toml`의 버전과 서로를 고정한 요구사항(`tystio-agent==`, `tystio-packs[...]==`)을 함께 바꿉니다.
- 코어와 팩은 서로 없이도 검사됩니다. `packs/`를 떼어 낸 코어만의 저장소와, `src/` 없이 코어를 wheel로 설치한 팩만의 저장소에서 `make lint`, `make typecheck`, 테스트가 그대로 돕니다.
  - `Makefile`은 있는 폴더만 넘기고(`SOURCES`), 검사 스크립트는 코어나 팩이 없으면 그 쪽 규칙을 건너뜁니다(예: `check_shape`의 코어 기준선, `check_shared`).
  - 실제 팩을 데이터로 쓰는 저장소 테스트는 `packs/`가 없으면, 코어 소스를 데이터로 쓰는 테스트는 `src/`가 없으면 건너뜁니다. API 스냅샷은 소스가 있는 이름공간만 봅니다.
  - ruff는 설치된 쪽도 우리 코드로 보도록 `tystio`를 first-party로 둡니다.
  - 코어 전용: `scripts/bench_*`, `scripts/eval_recipes.py`, `test_project_data_compatibility.py`, `test_project_quick_start.py`, `test_project_readme_examples.py`, `test_project_guide_examples.py`, `test_project_docs_recipes.py`, `test_project_ruff_baseline.py`. 팩 전용: `scripts/test_pack.py`, `scripts/new_pack.py`, `scripts/check_shared.py`, `guide/content/*/pack-reference.html`. 나머지 검사 스크립트와 그 테스트는 양쪽이 함께 씁니다.
  - `make test-core-alone`(CI `core-alone`)은 `tystio-packs`를 빼고 설치한 환경에서 코어 테스트(`tests`, `tests/project` 제외)를 돌립니다. 배포 검사(`check_dist.py`)는 코어 wheel만 설치한 환경에 팩이 없는지도 봅니다.
- 이 저장소 밖의 팩은 자기 배포본을 만들고 `tystio-agent>=V,<다음 메이저`처럼 범위로 의존합니다.

## 10. 코드 스타일

- PEP 8 이름, import 순서, 줄 길이 100, `ruff format`을 따릅니다 [CI].
- 변경 가능한 기본 인자와 흔한 버그 패턴을 쓰지 않습니다 [CI].
- 상대 import를 쓰지 않습니다 [CI].
- `print`를 쓰지 않습니다 [CI]. CLI, 앱 배너, trace, fork 보고, scripts, tests만 예외입니다.
- 주석은 코드가 하는 일을 설명하지 않습니다. 이름과 구조로 설명합니다. 주석으로 남긴 코드는 두지 않습니다 [CI] `ERA001`. 그 밖의 주석은 리뷰로 봅니다.
  - 쓰는 주석은 코드만 읽어서는 틀리게 이해하기 쉬운 이유(안전 논증, 불변식, 의도한 특이점)이고, 관례로 `# Why: `로 시작합니다. 코드를 다시 말하는 주석은 리뷰에서 지웁니다.
    - 좋은 예: `# Why: DISPATCHED is durable before the call leaves, so a crash at any later point recovers as UNKNOWN (maybe executed)` — 순서를 바꾸면 안 되는 이유
    - 나쁜 예: `# Why: record DISPATCHED, then dispatch` — 코드가 하는 일의 반복
- `noqa`에는 코드와 사유를 적습니다(`# noqa: CODE -- 사유`) [CI]. 코어와 팩 모두 필수입니다. 사유는 그 예외가 왜 정당한지(예: "관측 실패는 기록만 하고 실행을 멈추지 않음", "검증 오류는 서명이 맞지 않는 것으로 봄")를 씁니다.
- docstring은 한 줄입니다 [CI]. `_tools.py`만 예외입니다.
  - docstring에는 시그니처로 알 수 없는 계약(반올림, `None`의 뜻, 우선순위, 보안 동작)만 적습니다.
  - 사용 예는 `docs/`에 둡니다.
- 코어와 팩 소스는 순환 복잡도 10 이하, 함수 하나의 분기 12개 이하이고 [CI] `C901`·`PLR0912`, 이름은 ASCII입니다 [CI]. 쓰이지 않는 `noqa`는 소스, 테스트, scripts 어디에도 두지 않습니다 [CI] `RUF100`. 쓰이지 않는 코드는 지웁니다 [CI] `vulture`.

## 11. 테스트

- 테스트 파일 이름 [CI]:
  - 코어: `tests/<영역>/test_<영역>_<주제>.py`
  - 팩: `packs/<그룹>/<팩>/tests/test_<팩>_<주제>.py`
- 테스트 함수 이름은 동작을 서술하는 문장으로 씁니다.
- 여러 파일이 쓰는 가짜 객체는 `tests/*_fakes.py`에, 실행 도구는 `tests/*_support.py`에 둡니다. 여러 구현이 같이 통과해야 하는 계약은 `tests/*_contract.py`에 클래스로 둡니다(예: `JournalContract`).
- 비동기 테스트는 그냥 `async def test_...`로 씁니다(`asyncio_mode = "auto"`). `unittest.mock` 대신 가짜 객체와 `monkeypatch`를 씁니다.
- 에러 경로마다 테스트를 둡니다. 확인하는 것은 그 오류의 계약입니다. 메시지가 계약인 인자·설정 오류는 `pytest.raises(..., match=...)`로 메시지까지, 사유 코드가 계약인 거부는 `.reason`으로, 예외 타입만 계약이면 타입으로 확인합니다.
- 테스트는 프로세스 병렬 실행(`make test-fast`)에서도 통과해야 합니다. 파일은 `tmp_path`에 쓰고, 서버는 0번 포트로 열고, 환경 변수와 전역 상태는 `monkeypatch`로 바꿉니다.
- 테스트에서 네트워크를 쓰지 않습니다. 외부 연동은 가짜 transport로 시험합니다. 실제 서비스는 환경 변수(`TYSTIO_TEST_POSTGRES_DSN`)가 있을 때만 실행하고, CI의 별도 작업에서 돌립니다.
- 기대값은 정확한 값으로 적습니다. `float`로 하는 수치 계산(점수, 유사도, 측정값)만 허용 오차를 밝힌 `pytest.approx`를 씁니다. 금액과 비율은 `Decimal`이므로 정확히 비교합니다.
- 커버리지 기준:
  - 전체 85% 이상 [CI]
  - 팩은 코어와 그 팩만 설치한 환경에서 100% [CI]: `scripts/test_pack.py`
- 문서 예제는 테스트가 실행합니다 [CI]:
  - README의 Quick Start
  - 가이드 레시피 페이지(`guide/content/*/recipes.html`)의 출력
  - 가이드 팩 레퍼런스(`guide/content/*/pack-reference.html`)의 이름과 주석에 적은 값
  - 영어와 한국어 문서의 코드가 같은지
- 속성 기반 테스트는 `hypothesis`로 씁니다. `settings(derandomize=True, database=None, deadline=None)`으로 매번 같은 입력을 돌리고 파일을 남기지 않습니다. 대상은 입력 범위가 넓고 성질로 말할 수 있는 코드입니다: JSON 왕복(`tests/core/test_core_properties.py`), 청크가 글자를 빠짐없이 덮음(`tests/blocks/test_blocks_properties.py`), 숫자 읽기(`test_ko_properties.py`), 상환표 합계(`test_finance_properties.py`).
- 상태가 있는 코드는 `hypothesis.stateful`의 모델 테스트로 검사합니다. 단순한 파이썬 모델과 구현에 같은 호출을 보내고 매 단계 결과를 비교합니다: 저널 계약(`tests/journal_model_support.py`, 모든 저널 구현에 적용), `ManagedEffect`의 실행·재시도·중단·경합(`test_core_effect_model.py`), 앵커가 있는 상태 로그의 잘림과 변조(`test_ext_chainlog_model.py`). 신뢰할 수 없는 입력을 읽는 코드(JSON, 숫자·날짜 팩, HWPX, 인용, PII, 체인 로그)는 `*_fuzz.py`에서 임의 입력과 유효한 입력에 가까운 변형으로 문서화된 예외 외에는 나지 않는지 확인합니다. 코어 테스트는 `tests/hypothesis_support.py`의 `examples`로, 팩 테스트는 같은 고정 설정을 직접 적어 예제 수를 정합니다.
- 표준이나 널리 쓰이는 라이브러리가 이미 정한 동작을 직접 구현한 코드는 그 라이브러리와 결과를 비교하는 차등 테스트를 둡니다(`*_against_<라이브러리>.py`): OOXML 팩과 openpyxl·python-docx·python-pptx, `finance`와 numpy-financial, `sdk/schema.py`와 Pydantic. 비교 라이브러리는 dev 그룹에만 넣고 `pytest.importorskip`으로 불러, 팩 extra나 런타임 의존성이 되지 않게 합니다. 일부러 다르게 동작하는 곳은 속성 테스트에서 빼고, 그 차이를 이름으로 말하는 테스트를 따로 씁니다.
- 사람이 읽는 출력(추적 mermaid·JSON)은 골든 파일과 비교합니다: `tests/golden.py`의 `assert_golden`, 파일은 `tests/golden/`. 바꿀 때는 `TYSTIO_UPDATE_GOLDEN=1`로 다시 쓰고 diff를 리뷰합니다. 실행마다 바뀌는 값(시간, ID)은 `ids_from(CountingIds())`와 치환으로 고정합니다.
- 식별자가 들어가는 결과는 `ids_from(CountingIds(prefix=...))`로 고정해 비교합니다(6절).
- 돌연변이 테스트: `make mutation`이 `mutmut`으로 `pyproject.toml`의 `[tool.mutmut]` 모듈(`kernel/digest.py`, `kernel/values.py`, `kernel/checks.py`, `kernel/text.py`)을 바꿔 보고 살아남은 돌연변이를 보여줍니다. 오래 걸려 CI에서는 돌리지 않고, 테스트를 보강할 때 씁니다. 결과는 `mutants/`(git 무시). 지금 살아남는 돌연변이는 모두 결과가 같은 돌연변이입니다(`make mutation`으로 확인).

## 12. 문서와 공개 글

- 코드와 메시지는 영어로, CHANGELOG와 `*.ko.md`는 한국어로 씁니다. 영어 문서와 한국어 문서는 같은 코드를 씁니다.
- 동작이 바뀌면 CHANGELOG의 `Unreleased`에 적습니다. 호환되지 않는 변경은 따로 표시합니다.
- 개발자 가이드는 `guide/`에 있습니다. 원본은 `guide/content/{en,ko}`(두 언어 쌍), 그림은 `guide/generator/dg`이고, `guide/index.html`은 생성물입니다. 공개 API가 바뀌면 가이드도 고치고 `python3 guide/generator/build.py`로 다시 만듭니다. CI `guide` 작업이 재생성 여부, README 그림, 감사 이벤트·런타임 한도와 소스의 일치, 가이드 예제 실행을 검사합니다 [CI].
- 공개 글(추적 파일, 커밋 메시지, PR 제목과 설명)은 코드가 하는 일만 설명합니다 [CI]. 사업이나 상품 정보를 적지 않고, 걸러낼 표현은 `scripts/wording.sha256`에 해시로만 둡니다.

## 13. 성장 기준

구조는 커질 때 정한 자리로만 늘어납니다. 한 폴더에서 이름 앞부분이 다른 항목은 8종 안팎을 넘기지 않습니다(`tax.py`, `tax_rules.py`, `_tax/`는 한 종, 리뷰로 봄).

| 상황 | 하는 일 |
|---|---|
| 새 팩이 필요함 | `scripts/new_pack.py <이름> --group <그룹>`으로 `packs/<그룹>/<팩>/`에 만듭니다. |
| 팩 안의 주제가 늘어남 | 주제당 모듈 하나를 둡니다. 모듈이 300줄을 넘으면 주제를 나눌지 검토합니다(1.4절). |
| 팩 폴더의 항목이 8종을 넘음 | 영역 폴더로 묶고 import 경로에 드러냅니다(`tystio.packs.finance.loan`, `.valuation`). 도구 ID(`<팩>.<주제>.<동사>`)는 바꾸지 않습니다. |
| 팩에 외부 연동이 필요함 | `integration` 그룹의 팩에 둡니다(9.2절). |
| 두 팩이 같은 모양의 결과를 주고받음 | 그 계약을 `tystio.agent.contracts`로 올립니다. |
| 코어에 새 부분이 필요함 | `scripts/check_boundary.py`의 `CORE_LAYERS`에 층을 정해 더합니다 [CI]. |
| 팩을 없앰 | 메이저 릴리스에서 팩 폴더, `packs/pyproject.toml`의 extra·entry point·빌드 경로, 루트 `pyproject.toml`의 그 팩 extra를 함께 내리고 CHANGELOG에 적습니다. |

### 새 팩 체크리스트

1. `uv run python scripts/new_pack.py <이름> --group <그룹> --title <이름> --summary <하는 일>`(`locale` 팩은 `--languages <코드,...>`도, `packs/_shared`를 쓰는 팩은 `--shared`도)
   - `--shared`는 `[tool.tystio] shared = true`와 두 링크를 만듭니다. 이미 있는 팩에 공용 코드를 들이면 플래그를 적고 `uv run python scripts/check_shared.py --link`를 실행합니다.
2. 주제 모듈, `_tools.py`, `profile`을 채우고 `packs/<그룹>/<팩>/tests/`에 테스트를 둡니다(커버리지 100%). `locale`, `domain`, `governance` Pack은 생성된 `glossary.py`에 원어 용어를 적습니다.
3. `TYSTIO_UPDATE_PUBLIC_SURFACE=1 uv run pytest tests/project/test_project_public_surface.py`로 스냅샷을 갱신하고, 패키징 테스트의 팩 목록에 추가합니다.
4. 팩이 서드파티 패키지를 쓰면 `packs/pyproject.toml`의 그 팩 extra와 `all`, 루트 dev 그룹에 적고 `uv lock`을 실행합니다(기준은 8.1절). 아래층 팩을 import하면 `[tool.tystio] packs`에 적습니다.
5. `make quality`, `uv run python scripts/test_pack.py <이름>`, `make dist-check`가 통과하는지 확인합니다. 팩은 `tystio-packs`에 들어가므로 PyPI에서 할 일은 없습니다.
6. 가이드 팩 레퍼런스(`guide/content/{en,ko}/pack-reference.html`)와 CHANGELOG에 설치와 사용 예를 적습니다.

## 14. 자동 검사 전체 목록

이 절은 CI, Makefile, 설정 파일, 검사 스크립트, 저장소 규칙 테스트가 실제로 검사하는 것을 모두 적습니다. 다른 절의 [CI] 표시는 여기 있는 검사를 가리킵니다. 검사 코드를 바꾸면 이 절도 함께 고칩니다.

검사 스크립트 10개(`check_naming`, `check_boundary`, `check_shared`, `check_style`, `check_rules`, `check_shape`, `check_structure`, `check_wording`, `check_dead_code`, `check_dist`)는 규칙마다 코드, 대상, 실패 조건을 모듈의 `RULES` 상수에 두고, `--table`로 그 표를 출력합니다. 14.4–14.11절의 `| 코드 | 대상 | 실패 조건 |` 표는 그 출력을 그대로 붙인 것이고, `test_project_rule_tables.py`가 둘이 같은지 봅니다. 규칙을 바꾸면 `RULES`를 고치고 `uv run python scripts/<검사>.py --table`의 출력을 해당 절에 붙입니다. 14.2절 ruff 표는 같은 테스트가 `pyproject.toml`과 비교합니다.

### 14.1 언제 무엇이 실행되나

| 명령 | 실행하는 것 |
|---|---|
| `make setup` | `uv sync --frozen`(잠금 파일 그대로 개발 환경 설치) |
| `make lint` | `ruff check`, `ruff format --check`(있는 것만: src, tests, scripts, packs) → `check_naming` → `check_boundary` → `check_shared` → `check_style` → `check_rules` → `check_shape` → `check_structure` → `check_wording` → `check_dead_code`(vulture로 죽은 코드) |
| `make typecheck` | `mypy`(strict) |
| `make test` | `pytest -n auto --cov --cov-report=term --durations=10`(tests와 packs 전체를 `pytest-xdist`로 CPU 수만큼 나눠 실행, 커버리지 85%, 가장 느린 테스트 10개 표시) |
| `make test-fast` | `pytest -q -n auto -p no:randomly`(`pytest-xdist`로 CPU 수만큼 프로세스를 나눠 실행, 커버리지 없음). 커버리지를 재지 않는 빠른 확인용이고, `make quality`와 CI는 `make test`를 씁니다 |
| `make test-core` | `pytest -q -n auto -p no:randomly tests`(코어 테스트만, 팩 제외, 커버리지 없음) |
| `make test-sdk` | `tests/sdk`만 같은 방식으로 |
| `make test-core-alone` | `uv sync --frozen --no-install-package tystio-packs` → `pytest -q -n auto -p no:randomly tests --ignore=tests/project` → `uv sync --frozen`(팩 없이 코어 테스트) |
| `make test-pack PACK=<팩>` | `scripts/test_pack.py <팩>`(코어 wheel과 `tystio-packs` wheel에 그 팩 extra만 설치해 테스트, 커버리지 100%). `PACK` 없이 부르면 팩 목록을 보이고 종료 코드 2 |
| `make test-docs` | README Quick Start·예제, 가이드 예제 출력과 팩 레퍼런스·레시피 페이지 테스트, `guide/generator/build.py --check`, `guide/generator/check_sources.py` |
| `make quality` | lint + typecheck + test |
| `make build` | `dist/`를 지우고 `uv build --all-packages -o dist`(`tystio-agent`와 `tystio-packs`마다 sdist를 만들고, 그 sdist에서 wheel을 빌드) |
| `make dist-check` | build → `twine check --strict dist/*` → `check_dist.py --extras --install` |
| `make release-check` | quality + dist-check |
| `make mutation` | `mutmut run` → `mutmut results`(CI 밖) |
| `make bench` | `bench_verification.py --quick`, `bench_verification_extended.py --quick`. 잘못 공개·차단하거나 작업·슬롯·permit이 남으면 실패하고, 속도는 기록만 합니다 |

| CI 작업(`.github/workflows/ci.yml`) | 언제 | 하는 일 |
|---|---|---|
| `checks` | 모든 PR, `main` push | Python 3.12, 3.13, 3.14에서 `uv lock --check`(`uv.lock`이 `pyproject.toml`과 맞는지), `uv sync --frozen` 후 `make quality`. |
| `core-alone` | 모든 PR, `main` push | Python 3.12에서 `make test-core-alone` |
| `wording` | PR만 | PR의 커밋 메시지(`origin/<base>..HEAD`)와 PR 제목·설명에 `check_wording.py` |
| `postgres` | 모든 PR, `main` push | Postgres 16 서비스에서 `test_ext_effects_postgres_live.py`, `test_ext_journal_contract_postgres.py`(Python 3.12, 3.13, 3.14) |
| `audit` | 모든 PR, `main` push | `uv export`로 잠긴 서드파티 의존성 전체(모든 extra와 그룹)를 뽑아 `pip-audit --strict`로 알려진 취약점을 검사. `tystio-viewer`도 PyPI 배포본으로 잠가 함께 검사합니다 |
| `bench` | 모든 PR, `main` push | `make bench` |
| `dist` | 모든 PR, `main` push | Python 3.12, 3.13, 3.14에서 `make dist-check` |
| `guide`(`.github/workflows/guide.yml`) | `guide/`, `src/`, 의존성이 바뀐 PR과 `main` push | `build.py --check`(생성물이 최신), `dg.assets --check`(README 그림), `check_sources.py`(감사 이벤트·런타임 한도·이전 안내의 옮긴 import 경로, 가이드와 예제의 import가 Public·Extension 모듈인지), `guide/generator/snippets`와 `start/demo.py` 실행. `v*` 태그에서는 GitHub Pages로 배포 |
| `pack-list` → `packs` | 모든 PR, `main` push | `test_pack.py --list`로 팩 목록을 만들고, 팩과 Python 3.12·3.13·3.14의 조합마다 `test_pack.py --python <버전> <팩>`(하나가 실패해도 나머지는 계속) |

| 배포 작업(`.github/workflows/publish.yml`) | 하는 일 |
|---|---|
| 트리거 | `v*` 태그 push만 |
| `build` | 태그가 `v` + `pyproject.toml`의 버전과 같은지 확인 → `uv sync --frozen` → `make release-check`(`RELEASE_TAG` 설정) → `dist/`에 `tystio_agent-<버전>`과 `tystio_packs-<버전>`의 `.tar.gz`와 `-py3-none-any.whl` 네 파일만 있는지 확인 → 산출물 업로드 |
| `testpypi` | 환경 `testpypi`, trusted publishing(`id-token: write`, 토큰 없음). `dist/`의 네 파일을 한 번에 올림. PyPI와 TestPyPI의 `tystio-agent`, `tystio-packs` 두 프로젝트에 이 워크플로를 trusted publisher로 등록해야 합니다. 0.4.0처럼 프로젝트가 아직 없는 첫 릴리스는 대기 중인 게시자(pending publisher)로 등록합니다 |
| `pypi` | `testpypi`가 성공한 뒤, 환경 `pypi`에서 같은 순서로 올림 |

워크플로 공통 규칙: 권한은 `contents: read`이고 배포 작업만 `id-token: write`를 가집니다. 모든 action은 커밋 SHA로 고정합니다. checkout은 `persist-credentials: false`로 하고, 의존성은 `uv sync --frozen`으로 `uv.lock`과 똑같이 설치합니다.

### 14.2 ruff (`pyproject.toml`)

- 줄 길이 100. `ruff format`으로 포맷합니다.
- 켠 규칙과 적용 범위(○ 적용, - 제외):

| 규칙 | 뜻 | 코어 `src` | 팩 소스 | `tests`, 팩 tests | `scripts` |
|---|---|---|---|---|---|
| `E`, `F`, `I`, `B`, `UP`, `N` | pycodestyle, pyflakes, import 순서, 버그 패턴, 최신 문법, PEP 8 이름(`N818` 제외) | ○ | ○ | ○ | ○ |
| `ERA` | 주석으로 남긴 코드 | ○ | ○ | ○ | ○ |
| `TID` | 상대 import 금지(`ban-relative-imports = "all"`) | ○ | ○ | ○ | ○ |
| `T20` | `print` 금지 | ○(아래 8개 파일 제외) | ○ | - | - |
| `BLE` | `except Exception` | ○ | ○ | - | ○ |
| `C90` | 순환 복잡도 10 이하 | ○ | ○ | - | - |
| `PLR0912` | 분기 12개 이하 | ○ | ○ | - | - |
| `PLR0913` | 인자 6개 이하 | - | ○ | - | - |
| `PLR0917` | 위치 인자 4개 이하 | ○ | ○ | - | - |
| `FBT001` | bool 위치 인자 금지 | ○ | ○ | - | - |
| `FBT002` | bool 기본값 위치 인자 금지 | ○ | ○ | - | - |
| `PLC2401`, `PLC2403` | ASCII 이름, ASCII import 이름 | ○ | ○ | ○ | ○ |
| `RUF100` | 쓰이지 않는 `noqa` 금지 | ○ | ○ | ○ | ○ |

- `PLR0913`(인자 6개)은 코어의 조립 함수(`Runtime.local` 등)가 키워드 인자를 많이 받는 설계라 팩에만 적용합니다.
- `print`를 쓸 수 있는 코어 파일: `cli/commands.py`, `cli/dev.py`, `cli/inspection.py`, `cli/run.py`, `cli/trace.py`, `app/application.py`, `app/trace.py`, `platform/forking.py`.
- `external = ["TYS"]`: `check_shape`의 `# noqa: TYSnnn`을 ruff가 모르는 코드로 보고하지 않습니다.

### 14.3 mypy, pytest, 커버리지

- **mypy**:
  - `strict = true`, `python_version = 3.12`, 대상은 `src`, `tests`, `scripts`, `packs`입니다. `mypy_path`에 팩마다 `src`를 적습니다.
  - `warn_unreachable = true`이고 `ignore-without-code`, `truthy-bool`, `possibly-undefined` 오류 코드를 켭니다. `redundant-expr`는 켜지 않습니다. 공개 함수, 도구 인자, dataclass 필드를 실행 중에 다시 검사하는 코드(`not isinstance(value, str) or not value`)가 많고, 타입은 호출자(LLM이 만든 JSON, `Any`인 프로필 값, 사용자 코드)가 지킬 약속일 뿐이라 이 검사를 지우지 않기 때문입니다.
  - 예외는 `ext.test_ext_fastapi`의 `disallow_untyped_decorators = false` 하나입니다.
- **pytest**:
  - `asyncio_mode = "auto"`, fixture 루프는 함수 단위입니다.
  - 대상은 `tests`와 `packs`이고, `pythonpath = ["scripts"]`라서 테스트가 검사 스크립트를 import할 수 있습니다.
  - `--strict-markers`라서 등록하지 않은 marker는 실패합니다.
  - `filterwarnings`가 `ResourceWarning`과 `PytestUnraisableExceptionWarning`을 오류로 올립니다. 닫지 않은 런타임, 파일, 소켓, 이벤트 루프가 남으면 그 테스트가 실패합니다.
- **커버리지**: `tystio.agent`와 `tystio.packs`, 분기 커버리지, 85% 미만이면 실패. `assert_never(` 줄은 셈에서 뺍니다(`exclude_also`).

### 14.4 `scripts/check_naming.py`

이름 문법은 `tystio.agent.sdk.naming`에 있습니다. `--no-packs`는 entry point로 설치된 팩을 건너뜁니다(코어만 볼 때).

| 코드 | 대상 | 실패 조건 |
|---|---|---|
| `NAM101` | 공개 import 경로: `agent/blocks`, `agent/contracts`, 각 팩 아래의 모듈 경로(`_`로 시작하는 부분부터 아래는 제외) | 경로의 이름 부분이 아래 이름 부분 규칙을 어김 |
| `NAM102` | 표준 블록 이름(`blocks.catalog`의 모든 이름) | 이름 부분 규칙을 어기거나, 마지막 부분이 `VERBS`의 동사가 아님(`NOUN_BLOCKS`의 `guardrail` 제외) |
| `NAM103` | 내보낸 함수: 팩의 공개 모듈, 표준 블록 모듈, `contracts`, `sdk.naming`, `sdk.profile`의 `__all__` | 함수 이름이 `VERBS`의 동사 한 단어가 아님(`EXEMPT_FUNCTIONS` 제외) |
| `NAM104` | `EXEMPT_FUNCTIONS` | 예외로 적은 이름이 내보낸 함수가 아니거나, 예외로 적은 모듈을 검사하지 않음 |
| `NAM105` | NAM103 모듈의 `Profile`·`Setting` 설정 이름 | 이름 부분 규칙을 어김(동사는 요구하지 않음) |
| `NAM106` | 설치된 팩(`--no-packs`면 건너뜀) | `packs/` 아래 팩이 entry point로 설치되어 있지 않음 |
| `NAM107` | 설치된 팩 | 팩 이름이 이름 부분 규칙을 어기거나, 도구 이름이나 블록 role이 동사로 끝나지 않음 |
| `NAM108` | 설치된 팩 | 팩 폴더의 그룹이 `Pack.group`과 다름 |
| `NAM109` | 설치된 `language`·`locale` 팩 | `language` 팩의 두 글자 이름이 `languages`에 없거나, `locale` 팩의 두 글자 이름의 대문자가 `locales`에 없거나, `locale` 팩 도구가 `LOCALE_VERBS` 밖의 동사를 씀 |
| `NAM110` | 팩 식별자: `glossary.py`를 뺀 팩 소스의 함수·클래스·타입 별칭 이름, 대입한 이름, 모든 인자 | 단어가 3개를 넘거나(snake_case는 `_`, CamelCase는 대문자로 나눔), 약어나 `glossary.py`의 `AVOID` 낱말을 씀 |
| `NAM111` | `locale`·`domain`·`governance` 팩 | `glossary.py`가 없음 |

- **이름 부분**:
  - `^[a-z][a-z0-9]*$`입니다(밑줄 없는 소문자와 숫자).
  - 숫자는 표준 이름(`^(base|crc|iso|md|sha|utf)[0-9]+$`, 예: `iso20022`)에만 씁니다.
  - 약어를 쓰지 않습니다: `amt`→`amount`, `cnt`→`count`, `idx`→`index`, `msg`→`message`, `num`→`number`, `tmp`→`temporary`, `val`→`value`, `calc`→`calculate`, `cfg`→`configuration`, `doc`→`document`, `eval`→`evaluation`, `expr`→`expression`, `fin`→`finance`, `norm`→`normalize`.
  - 예약어도 쓰지 않습니다. 예약어 목록은 SHA-256 해시로만 둡니다.
- **동사(`VERBS`, 48개)**: aggregate, answer, calculate, chunk, clarify, classify, compare, compose, convert, decode, decompose, decrypt, detect, dispatch, encode, encrypt, evaluate, extract, fetch, fill, filter, format, generate, hash, link, mask, match, merge, normalize, pack, parse, query, rank, reconcile, redact, render, rerank, resolve, retrieve, route, search, sign, sort, tokenize, track, transform, validate, verify.
- **`locale` 팩 도구 동사(`LOCALE_VERBS`)**: detect, extract, format, mask, match, normalize, parse, resolve, validate.
- **예외**: `NOUN_BLOCKS`에는 `guardrail` 하나가 사유(0.1에서 공개한 이름이라 바꾸면 앱이 깨짐)와 함께 있습니다. `EXEMPT_FUNCTIONS`는 비어 있습니다. `sdk.naming`은 `encode`, `decode`만 내보내고 나머지 문법 함수는 내부용입니다.
- 검사하지 않는 것: 팩 이름에 나라 이름을 붙이지 않는다는 규칙은 리뷰로 지킵니다. 표준 블록 이름을 팩 이름으로 쓰는 것은 `Pack(...)`과 `new_pack.py`가 거부합니다.

### 14.5 `scripts/check_boundary.py`

| 코드 | 대상 | 실패 조건 |
|---|---|---|
| `BND101` | `src/tystio/agent` | `tystio.packs`를 import함 |
| `BND102` | `src/tystio/packs` | `.py` 파일이 있음 |
| `BND103` | `tystio.agent` 안의 층(1.1절, `tystio.agent` 바로 아래 파일 제외) | 같은 층이나 위층을 import하거나, 층이 없는 폴더가 있음(`ALLOWED_UPWARD` 제외, 지금 비어 있음) |
| `BND104` | 코어 문자열 상수(docstring 제외) | 한글, 한자, 가나(반각·호환·확장 영역 포함)나, NFKC 정규화 뒤 국가 전화 코드(`+82` 등)가 있음(`ALLOWED` 제외, 지금 비어 있음) |
| `BND105` | 코어 테스트 | `tystio.packs`를 import함 |
| `BND106` | 팩, 팩 테스트 | 층이 낮지 않거나 자기 `[tool.tystio] packs`에 적지 않은 팩을 import함 |
| `BND107` | 팩 `pyproject.toml`의 `[tool.tystio] packs` | 낮은 층이 아닌 팩이나 없는 팩을 적음 |
| `BND108` | 팩, 팩 테스트, 공용 코드 | `tystio.agent`의 `_`로 시작하는 경로를 import하거나, `from tystio.agent.X import N`의 `N`이 `X.__all__`에 없거나, `import tystio.agent.X`의 `X`에 `__all__`이 없음 |
| `BND109` | 팩 | 코어를 `contracts`·`sdk`·`blocks`·`bridge`의 Public·Extension 모듈(`tystio/agent/_surface.py`)과 `app.pack`의 `Pack` 밖에서 import함. 팩 테스트는 `tystio.agent`와 `tystio.agent.app.pack`도 쓸 수 있음 |
| `BND110` | `integration` 밖의 팩 | 도구 등록(`@….tool`, `await` 없이 부른 `….tool(...)`)에 `key_scope='call'`이 없음 |
| `BND111` | `integration` 밖의 팩, 공용 코드 | `PURE_STDLIB` 밖의 표준 라이브러리나, `tystio`와 자기 extra의 의존성 밖의 모듈을 import하거나, 내장 `open`을 씀 |
| `BND112` | 공용 코드 | 팩을 import함 |
| `BND113` | `locale` 팩 | `Money`를 import함 |
| `BND114` | 코어, 코어 테스트, 팩, 팩 테스트, 공용 코드 | 상대 import를 씀(ruff `TID252`를 `noqa`로 꺼도 실패) |
| `BND115` | 코어, 코어 테스트, 팩, 팩 테스트, 공용 코드 | 실행 중 import(`import_module`, `__import__`, `pkgutil.resolve_name`, `importlib.util.find_spec`, `as`로 바꾼 이름 포함)가 정적 import와 같은 위 규칙을 어김 |
| `BND116` | 코어, 팩, 팩 테스트, 공용 코드 | 대상을 끝까지 읽을 수 없는 실행 중 import가 있음(`ALLOWED_RUN_TIME` 제외) |
| `BND117` | 모든 예외 목록 | 대상이 사라졌거나 더는 필요 없음 |
| `BND118` | `kernel`, `ports` | 시각·I/O·잠금·스레드·asyncio를 쓰는 표준 라이브러리(`IMPURE_STDLIB`)를 import하거나 내장 `open`을 씀 |
| `BND119` | `_internal/runtime` | `tystio.agent.adapters`를 import함. 구체 구현은 조립 지점이 `ports`로 넘김 |
| `BND120` | `adapters`, `bridge`, `ext` | `tystio.agent._internal`(실행 엔진)을 import함. 포트 구현은 `kernel`, `ports`, `platform`, `sdk`의 공개 계약만 씀 |

- 실행 중 import는 대상을 문자열, 모듈 수준 문자열 상수, 그 둘을 `+`나 f-string으로 이은 것, `import_module(".x", package=...)`까지 읽습니다.
- `ALLOWED_RUN_TIME`에는 `app/__init__.py`(`PRODUCTION_NAMES`의 지연 로딩), `blocks/catalog.py`(`blocks/standard.py`가 적은 모듈에서 표준 블록 로딩), `blocks/document/provider.py`(선택 파서 라이브러리)가 사유와 함께 있습니다.
- 팩 API 스냅샷은 코어 테스트가 아니라 `test_project_public_surface.py`가 `importlib`로 `tystio.packs`를 찾아 기록합니다.
- 팩이 실제로 일으키는 I/O는 팩 테스트의 `packs/_shared/tests/pack_io_guard.py`가 막습니다. 이 감사 훅은 `ALLOWED_EVENTS`에 없는 감사 이벤트를 모두 거부합니다(팩이 시작한 스레드의 이벤트 포함, import 중 이벤트 제외).

### 14.5.1 `scripts/check_shared.py`

| 코드 | 대상 | 실패 조건 |
|---|---|---|
| `SHR101` | `[tool.tystio] shared = true`인 팩 | `tests/shared` 링크가 없거나, `packs/_shared/tests`가 아닌 곳을 가리키거나, 실제 폴더로 복사되어 있음 |
| `SHR102` | 팩 소스 | `_shared` 폴더나 링크가 있음 |
| `SHR103` | `shared`를 선언하지 않은 팩 | `tests/shared`가 있음 |

- `--link`는 링크를 만들거나 고칩니다. 실제 파일이나 폴더는 지우지 않습니다.
- pytest는 `packs/_shared`를 직접 모으지 않습니다(팩의 링크로만 실행).
- wheel은 `packages`의 `packs/_shared/src/tystio`로 공용 코드를 한 번 담고, sdist는 `packs/_shared` 전체를 담습니다. 팩 테스트의 `tests/shared` 링크는 sdist에 실제 파일로 들어갑니다.
- `make dist-check`는 링크를 따라가 배포본과 소스를 비교하고, sdist에 링크가 남아 있으면 실패합니다.

### 14.6 `scripts/check_style.py`

ruff가 보지 않는 규칙만 둡니다. 주석 형식(`# Why: `만 허용)과 팩 모듈 크기·폴더 항목 수 경고는 0.4에서 뺐습니다. 주석으로 남긴 코드는 ruff `ERA001`이 잡고, 나머지는 리뷰로 봅니다.

14.6·14.7과 `vulture`의 "팩 소스"는 팩마다의 `src/tystio/packs/<팩>`과 공용 코드 `packs/_shared/src/tystio/packs/_shared`입니다. `check_boundary`는 공용 코드에도 팩의 import 규칙을 적용하고, 공용 코드가 팩을 import하지 않는지 봅니다. `check_naming`은 공용 코드를 보지 않습니다. 공용 코드에는 공개 이름이 없습니다.

| 코드 | 대상 | 실패 조건 |
|---|---|---|
| `STY101` | 코어 `src`, 팩 소스 | docstring이 여러 줄임(`_tools.py` 제외) |
| `STY102` | 코어 `src`, 팩 소스 | `noqa`에 ` -- 사유`가 없음 |
| `STY103` | 코어 `src`, 팩 소스 | `raise ValueError`·`TypeError`·`SdkError`의 첫 인자가 문자열 리터럴이나 f-string인데 실제 모듈 경로(`sdk/naming.py`, `packs/ko/text.py` 등) + `: `로 시작하지 않음. `{MODULE}:`, `{BLOCK}:`, `{module}:`, `{self.module}:`, `{policy.module}:`, `{source_file}:`, 경로 문자열 상수도 인정 |
| `STY104` | 코어 `src`, 팩 소스 | 모듈이 자기 경로(`sdk/x.py: `)로 시작하는 문자열을 직접 쓰거나(`{MODULE}`로 씀), `MODULE` 상수의 값이 자기 경로가 아님 |
| `STY105` | 코어 `src`, 팩 소스 | 모듈 경로(`kernel/x.py`, `kernel/x.py: ...`)를 문자열로 씀. 대문자 상수(`MODULE = "..."`)의 값만 예외이고, 다른 모듈의 경로는 그 모듈의 `MODULE`을 import해 씀 |
| `STY106` | 코어 `src` | `kernel`·`ports`·`platform`·`adapters`·`_internal`·`sdk`·`ext`·`bridge`·`devtools`의 모듈(이름이 `_`로 시작하지 않고 `__init__.py`가 아님)에 모듈 수준 `__all__`이 없음 |
| `STY107` | 코어 `src`, 팩 소스 | `secrets.token_hex`·`token_urlsafe`·`token_bytes`에 크기를 숫자 리터럴로 주거나 생략함. `<이름>_BYTES` 상수로 줌 |
| `STY108` | 코어 `src`, 팩 소스 | `RefusalReason`의 값과 같은 문자열을 그대로 씀(`kernel/reasons.py`만 예외). `RefusalReason.<이름>`으로 씀 |
| `STY109` | 코어 `src`, 팩 소스 | `uuid1`·`uuid4`·`uuid7`을 부름(`platform/ids.py`만 예외) |
| `STY110` | 코어 `src`, 팩 소스 | 현재 시각을 읽음: `date`/`datetime`의 `now`·`today`·`utcnow`, `time.time`·`time_ns`. 읽을 수 있는 모듈은 `platform/clock.py` 하나이고 `time.monotonic`은 허용 |
| `STY111` | 팩 소스 | `float()`를 부름 |
| `STY112` | 팩 소스 | 문자열 안에 `\d`를 씀. `[0-9]`를 씀 |
| `STY113` | 코어 `src`, 팩 소스 | `json.loads`·`json.load`·`JSONDecoder`·`.json()`을 씀(`kernel/digest.py`만 예외) |
| `STY114` | 코어 `src`, 팩 소스 | 대문자 모듈 상수가 dict·list·set(리터럴, 컴프리헨션, `dict()` 등)임. `MappingProxyType`, tuple, frozenset을 씀 |
| `STY115` | `tests`, 팩 tests(`tests/` 바로 아래 파일 제외) | 테스트 파일 이름이 팩은 `test_<팩>_*.py`, 그 밖의 폴더는 `test_<바로 위 폴더>_*.py`가 아님 |

### 14.6.1 `scripts/check_rules.py`

`src/tystio/packs/<팩>/_rules`가 있는 팩(규정 기반 Pack, 9.3절)만 봅니다.

| 코드 | 대상 | 실패 조건 |
|---|---|---|
| `RUL101` | `_rules` 폴더 | `__init__.py`와 `y<네 자리 연도>` 폴더 밖의 항목이 있거나, 연도 폴더 안에 폴더가 있음 |
| `RUL102` | 연도 폴더의 `__init__.py` | 없거나 docstring 밖의 문장이 있음 |
| `RUL103` | 연도 폴더의 모듈 | docstring, `from` import, 대입 밖의 문장(`import`, 함수·클래스 정의, `if`·반복문, 식 문장)이 있거나, 조건식, 비교, `and`·`or`, 컴프리헨션, `lambda`가 있음 |
| `RUL104` | 연도 폴더의 모듈 | `datetime`·`decimal`·`tystio` 밖에서 import하거나, 그 모듈이 import한 이름 밖의 것을 부름(`open()`, `date.today()` 등) |
| `RUL105` | 규칙 항목(`id=`를 받는 생성자 호출) | `id`(ASCII snake_case 문자열), `term`(비지 않은 원어 문자열), `source`(`제N조`를 담은 문자열), `effective` 중 빠진 것이 있거나 꼴이 틀림 |
| `RUL106` | 규칙 id | 팩 안에서 겹치거나, 팩 `tests/` 바로 아래 `test_*.py` 어디에도 따옴표로 둘러싼 그대로(`"<id>"`) 나오지 않음 |

### 14.7 `scripts/check_shape.py`

팩 소스는 모든 규칙을 따릅니다. 코어(`src/tystio/agent`)는 `TYS104`·`TYS105`·`TYS106`·`TYS108`만 따릅니다. `TYS101`·`TYS102`·`TYS103`은 코어의 기존 공개 시그니처를 바꾸지 않고는 지킬 수 없어 팩에만 적용합니다. 각 검사는 함수마다 그 함수 자신의 본문만 보고 안쪽에 정의한 함수는 따로 보므로, 같은 위반을 두 번 보고하지 않습니다. `noqa`의 사유는 `check_style`이 코어와 팩 모두에서 봅니다.

예외는 보고된 줄에 `# noqa: TYSnnn -- 사유`를 붙입니다. 코드 없는 `# noqa`는 MOT 규칙을 끄지 않습니다.

| 코드 | 대상 | 실패 조건 |
|---|---|---|
| `TYS101` | 팩 소스 | 위치 인자에 기본값이 있음 |
| `TYS102` | 팩 소스 | 공개 모듈의 공개 함수·메서드(이름이 `_`로 시작하지 않고 다른 함수 안에 있지 않음)의 반환 타입 `tuple[...]`이 항목 3개 이상이고 항목의 타입이 모두 같지는 않음. 같은 모듈의 타입 별칭(`type X = tuple[...]`, `X = tuple[...]`)은 풀어서 봄. `tuple[X, ...]`, `tuple[int, int, int]`, `_`로 시작하는 모듈은 통과 |
| `TYS103` | 팩 소스(함수 본문, 모듈·클래스 본문, 데코레이터) | 이름을 `_`로 나눈 낱말에 `POLICY_WORDS`(`timeout`, `deadline`, `retries`, `attempts`, `limit`, `max`, `capacity`, `delay`, `backoff`, `interval`, `ttl`, `seconds`, `bytes` 등)가 있는 매개변수의 기본값, 또는 그런 이름의 키워드 인자에 숫자 리터럴(부호 포함)을 씀. 그 밖의 숫자(인덱스, `months * 12`)는 검사하지 않음 |
| `TYS104` | 코어 `src/tystio/agent`, 팩 소스 | 한 함수에서 같은 이름이나 속성(`x`, `x.kind`)을 서로 다른 문자열 3개 이상과 비교함. `==`·`!=`(어느 쪽에 있든), `x in ("a", "b")`, `match x`의 `case "a"`를 셈. `"a" in x`(키 확인)는 세지 않음 |
| `TYS105` | 코어 `src/tystio/agent`, 팩 소스 | 루프 안에서 값이 바뀌는 이름이 10개 초과 |
| `TYS106` | 코어 `src/tystio/agent`, 팩 소스 | `if`/`elif` 사슬, 또는 `else` 없이 같은 값을 `x[...]`, `x.get(...)`, `"키" in x`로 시험하는 `if`가 5번 이상 이어짐 |
| `TYS108` | 코어 `src/tystio/agent`, 팩 소스 | 숫자 값을 가진 대문자 상수의 이름이 숫자 낱말로만 됨(`TWELVE`, `ONE_HUNDRED`) |

### 14.7.1 `scripts/check_structure.py`

고친 결함이 같은 이유로 다시 생기지 않게 막는 구조 규칙입니다. 예외는 `noqa`가 아니라 스크립트의 표에 이유와 함께 적습니다. `FRIENDS`는 `_` 이름을 정의한 모듈마다 그것을 읽어도 되는 모듈과 이유를, `MODULE_STATE`는 프로세스 전체에서 하나여야 하는 모듈 상태와 이유를, `REAL_TIME_TESTS`는 실제 스레드나 서버의 시간을 재야 해서 벽시계로 기다리는 시험 파일과 이유를 적습니다. 표에 적은 파일이 없어지면 그 항목도 실패로 보고합니다. 시험은 `tests/waiting.py`의 `park`(취소될 때까지 기다림), `until`(조건이 설 때까지 루프를 양보함), `run_ready_tasks`(준비된 태스크를 다음 대기까지 돌림)로 기다립니다.

| 코드 | 대상 | 실패 조건 |
|---|---|---|
| `STR101` | 코어 `src/tystio/agent` | 다른 모듈이 정의한 `_` 이름을 `x._name`으로 읽거나 `from ... import _name`으로 가져옴. `x`가 클래스로 주석된 매개변수면 그 클래스를 정의한 모듈을 주인으로 보고, 아니면 같은 이름을 정의한 모든 모듈을 주인으로 봄. 주인 모듈이 `FRIENDS`에 이유와 함께 읽는 모듈을 적었거나, 같은 패키지의 `_` 모듈을 가져오면 통과. `self`·`cls`의 속성은 검사하지 않음 |
| `STR102` | 코어 `src/tystio/agent` | 모듈 최상단에서 바뀌는 값(`[]`, `{}`, `set()`, `dict()`, `defaultdict()`, `WeakSet()`, `WeakKeyDictionary()` 등)을 이름에 묶음, 또는 `global`을 씀. `__all__`과 `MODULE_STATE`에 이유와 함께 적은 이름은 통과 |
| `STR103` | 코어 `src/tystio/agent`, 팩 소스 | 한 클래스에 동기 메서드 `name`과 비동기 `aname`(`_name`/`_aname`, `__enter__`/`__aenter__`)이 함께 있는데 한쪽이 다른 쪽을 부르지 않고, 같은 `_` 도우미를 함께 부르지 않고, 짝 메서드(`close`/`aclose`)를 나란히 부르지도 않음. 동기 쪽이 `raise` 한 줄이거나 두 본문이 같으면 통과 |
| `STR104` | 코어 `src/tystio/agent` | `_`로 시작하지 않는 같은 이름의 클래스를 모듈 최상단에 두 곳 이상에서 정의함 |
| `STR105` | `tests`, 팩 `tests` | `time.sleep(...)`이나 `asyncio.sleep(...)`을 0이 아닌 값으로 부름. `REAL_TIME_TESTS`에 이유와 함께 적은 파일은 통과. 목록의 파일에 그런 대기가 더 없으면 목록에서 빼라고 실패 |
| `STR106` | 코어 `src/tystio/agent` | 한 모듈이 `__all__`이나 그 패키지의 `__all__`로 내보내는 공개 함수 이름을 다른 모듈이 모듈 최상단 공개 함수로 또 정의함. 내보내지 않는 모듈 안 도우미끼리 이름이 같은 것은 검사하지 않음. `SHARED_FUNCTION_NAMES`에 이유와 함께 적은 이름은 통과 |
| `STR107` | 코어 `src/tystio/agent` | 실행 엔진(`WIRED_CLASSES`: `Kernel`, `ReleaseGate`, `ManagedEffect`, `AuditEmitter` 등)을 조립 모듈(`sdk/execution/assembly.py`, `sdk/execution/wiring.py`) 밖에서 만듦 |
| `STR108` | 코어 `src/tystio/agent` | 실행 엔진(`sdk/execution/`, `sdk/agents/`, `sdk/release/`) 밖의 모듈이 `frame_of`, `derived`, `services_of`를 import함 |

### 14.8 `scripts/check_wording.py`

| 코드 | 대상 | 실패 조건 |
|---|---|---|
| `WRD101` | `git ls-files`의 `.py`, `.md`, `.toml`, `.yml`, `.yaml`, `.txt`, `.json`(`LICENSE`, `uv.lock`, `wording.sha256` 제외) | 줄에 `scripts/wording.sha256`에 있는 표현이 있음 |
| `WRD102` | `--commits`로 준 커밋 메시지, `--env`로 준 글(CI에서는 PR의 커밋 메시지와 제목·설명) | `scripts/wording.sha256`에 있는 표현이 있음 |

- 방법:
  1. 줄을 소문자로 바꿉니다.
  2. 영어는 낱말 하나와 이웃한 두 낱말을, 한글은 이어진 2–4글자를 SHA-256으로 바꿉니다.
  3. 그 해시를 `scripts/wording.sha256`과 비교합니다.
- 걸린 표현은 출력하지 않고 위치만 보고합니다.

### 14.8.1 `vulture` (`pyproject.toml`의 `[tool.vulture]`, `scripts/check_dead_code.py`, `make lint`)

| 코드 | 대상 | 실패 조건 |
|---|---|---|
| `DEA101` | `src`(없으면 설치된 코어를 함께 읽음), `tests`, `scripts`, `packs` | vulture가 이 저장소의 폴더에서 쓰이지 않는 함수·클래스·변수·속성을 찾음(확신도 60% 이상, `ignore_decorators`·`ignore_names` 제외) |
| `DEA102` | vulture 실행 | vulture가 0이나 3이 아닌 종료 코드로 끝남 |

- 코어 소스(`src`)가 없으면 설치된 코어를 대신 함께 읽어 코어가 쓰는 이름을 쓰인 것으로 보고, 이 저장소의 폴더(src, tests, scripts, packs)에서 나온 결과만 보고합니다.
- 테스트에서만 쓰이는 공개 API는 쓰인 것으로 봅니다. 아무도 부르지 않는 공개 메서드는 지우거나 테스트를 붙입니다.
- `ignore_decorators`: 등록용 데코레이터(`@agent`, `@*.agent`, `@*.block`, `@*.tool`, `@*.check`, `@register`, `@*.verifier`, `@pytest.fixture`, `@*.fixture`, FastAPI `@*.post`, hypothesis 상태 기계의 `@rule`·`@invariant`·`@precondition`)가 붙은 함수는 이름으로 불리지 않아도 쓰입니다.
- `ignore_names`(이름마다 사유):
  - 인터페이스가 정한 인자: `__exit__`의 `traceback`·`error_type`, `__deepcopy__`의 `memo`, botocore·LangChain·OTel·Claude 훅 콜백의 `amt`·`run_manager`·`timeout_millis`·`tool_use_id`, 테스트 가짜의 `addresses`·`calls_`
  - 프로토콜이 부르는 이름: expat 핸들러(`StartElementHandler` 등), LangChain `_generate`·`_arun`, `http.server`의 `do_GET`·`log_message`·`protocol_version`, `flush`
  - 값으로 읽거나 같음 비교에 쓰는 필드: `last_payment`, `previous_term`, 벤치마크 결과의 `model_bytes_per_request`, 중재 바인딩의 `adapter_generation`·`policy_epoch`
  - 값으로 만들어지는 Enum 멤버: `INTERNAL`, `SUPERSEDED`, `UNREGISTERED` 등과 테스트 Enum
  - 문자열 주석에만 쓰는 import: `Span`
  - 다른 방식으로 불리는 테스트 값: entry point 문자열로 읽는 `MISNAMED`·`NOT_A_PACK`, `pytestmark`
- 새 예외는 같은 범주일 때만 더하고, 범주가 새로우면 여기에 사유를 적습니다.


### 14.9 저장소 규칙 테스트 (`tests/project/`, `make test`)

| 테스트 | 검사하는 것 |
|---|---|
| `test_project_public_surface.py` | `__all__`이 있는 코어의 Public·Extension 모듈과 모든 팩 모듈의 공개 이름, 인자 이름·종류·기본값 유무, 클래스가 선언하거나 tystio 클래스에게서 물려받은 공개 메서드·속성·열거 멤버와 그 인자, 팩의 도구·블록·검사·agent, Profile 설정이 이름공간별 스냅샷(`tystio.agent`는 `tests/project/public_surface.json`, `tystio.packs`는 `packs/_shared/tests/public_surface.json`)과 같음. `packs/`가 없으면 코어만 봄. 새 모듈이나 바뀐 이름은 실패. `TYSTIO_UPDATE_PUBLIC_SURFACE=1`로 갱신 |
| `test_project_packaging.py` | `py.typed`가 있음. `tystio/`·`tystio/packs/`에 `__init__.py`가 없음(네임스페이스 패키지). 팩 목록이 정해진 그룹·이름 목록과 같음. 코어 wheel의 `packages`는 `src/tystio` 하나이고 sdist에 팩이 없음. `packs/pyproject.toml` wheel의 `packages`가 `_shared/src/tystio`와 모든 팩의 `src/tystio`, `dev-mode-dirs`가 그 부모 폴더, sdist의 `only-include`가 README·`LICENSE`·설정·`_shared`·모든 팩 폴더를 담고, `packs/LICENSE`가 루트 `LICENSE`와 같음. `mypy_path`에 모든 팩의 `src`. 루트가 `packs`를 멤버로 둔 uv 작업 공간이고 dev 그룹에 `tystio-packs[all]`이 있음. 팩 폴더의 `pyproject.toml`은 `[tool.pytest.ini_options]`와 `[tool.tystio]`(`shared`, `packs`)만 두고 `LICENSE`가 없으며, README와 `__init__.py`, `py.typed`, 테스트를 가짐. 코어는 팩마다 `tystio-packs[<팩>]==<버전>` extra와 `all = ["tystio-packs[all]==<버전>"]`을 두고 팩 entry point가 없음. `tystio-packs`는 같은 버전·라이선스·Python 범위이고 `tystio-agent==<버전>`만 요구하며, 팩마다 extra를 두고, 그 요구 사항은 모두 `이름>=하한,<상한` 꼴이며(URL·경로 없음), 아래층 팩 extra를 포함하며, `all`은 그 합집합이고 dev 그룹에도 있음. entry point `tystio.packs`는 모든 팩. 런타임 의존성은 없고 `viewer` extra가 `tystio-viewer>=0.3,<0.4`, 모든 코어의 `pip install '` 설치 안내가 모두 `pip install 'tystio-agent[`를 담음(`INSTALL_HINT`의 나머지 문장은 리뷰로 봄) |
| `test_project_data_compatibility.py` | 0.1.1의 효과 저널과 감사 로그(`fixtures/v0_1_1/`)를 지금 버전이 읽고, 복구하고, 이어 씀 |
| `test_project_quick_start.py` | README 두 개의 Quick Start가 실행되고 바로 아래 출력과 같은 내용을 출력함. 두 언어의 코드가 같음 |
| `test_project_guide_examples.py` | `guide/generator/snippets`의 예제가 영어·한국어 가이드에 `python <파일>` 바로 아래 적힌 출력과 같은 내용을 출력함. 두 언어에 적힌 출력이 같음 |
| `test_project_readme_examples.py` | README 그림 경로가 실제 파일을 가리킴. 아키텍처 그림은 README마다 2개, script·image·foreignObject가 없는 SVG |
| `test_project_docs_recipes.py` | 가이드 레시피 페이지의 예제 10개가 실행되고 적힌 출력과 같음. 두 언어가 같음 |
| `test_project_adr.py` | `docs/adr/`의 기록이 템플릿의 일곱 절을 순서대로 갖고, 목록(`README.md`)에 모두 있음 |
| `test_project_docs_packs.py` | 가이드 팩 레퍼런스의 이름이 모두 있고, 주석에 적은 값 33개가 실제 결과와 같음. 두 언어의 코드가 같음 |
| `test_project_bench_recipes.py` | 레시피가 그 블록을 직접 쓴 코드와 같은 호출을 함. `json_value`의 dataclass 필드 캐시가 `MAX_CACHED_CLASSES`를 넘지 않음 |
| `test_project_bench_verification.py` | 두 검증 벤치마크의 `failures()`가 잘못 공개·차단, 남은 작업만 실패로 보고 속도는 보지 않음 |
| `test_project_rule_tables.py` | 14.4–14.11절의 규칙표가 각 검사 스크립트의 `--table` 출력과 같고 규칙 코드가 겹치지 않음. 14.2절 ruff 표가 `select`의 규칙을 모두 담고, 범위 칸이 `per-file-ignores`와 맞으며, `ignore`의 규칙과 `print`를 쓸 수 있는 코어 파일을 적음 |
| `test_project_eval_recipes.py` | 평가 도구가 기준 답에 만점, 침묵하는 모델에 0점을 줌 |
| `test_project_check_*.py`, `test_project_set_version.py`, `test_project_new_pack.py`, `test_project_test_pack.py` | 각 검사 스크립트의 규칙과, 저장소 자체가 모든 검사를 통과함 |

### 14.10 `scripts/test_pack.py` (CI `packs`)

모든 팩이 `tystio-packs` wheel 하나에 들어 있으므로, 이 검사는 "다른 팩이 설치되어 있지 않은가"가 아니라 "다른 팩과 그 의존성 없이도 이 팩이 동작하는가"를 봅니다.

1. 소스에서 `tystio-agent`와 `tystio-packs` wheel을 빌드하고(`uv build --wheel`), 팩마다 새 가상 환경에 코어 wheel, `<tystio-packs wheel>[<팩>]`과 pytest·pytest-asyncio·pytest-cov·hypothesis만 설치합니다. 버전은 dev 그룹과 같습니다. CI는 Python 3.12·3.13·3.14 각각에서 돌립니다.
2. 격리를 확인합니다.
   - 팩이 저장소가 아니라 설치된 wheel에서 import됩니다(공용 코드도 wheel에 실제 파일로 들어 있어야 통과).
   - `find_packs()`의 배포본이 `tystio-packs` 하나입니다.
   - 다른 팩의 extra에만 있는 서드파티 의존성(예: `ko`에는 `httpx2`, `pypdf`)이 설치되어 있지 않습니다.
   - 실행 중 import 차단기(pytest 플러그인 `motif_pack_guard`)가 그 팩과 `[tool.tystio] packs`에 적은 팩 말고는 `tystio.packs.*` import를 모두 거부합니다. `check_boundary.py`가 소스에서 보는 규칙을 동적 import까지 실제로 확인합니다.
3. 그 팩 extra가 설치한 배포본을 `tystio-packs`의 요구 사항부터 하위 의존성까지 따라가며 라이선스를 확인합니다(8.1절). `License-Expression`, 라이선스 분류자, `License` 순서로 읽고, SPDX 식을 허용 목록만으로 충족할 수 있어야 통과합니다. 읽을 수 없으면 `REVIEWED`에 적으라고 안내하며 실패합니다.
4. 그 팩의 테스트를 차단기를 켠 채 **분기 커버리지 100%** 기준으로 실행합니다.

### 14.11 `scripts/check_dist.py`, `scripts/set_version.py` (`make dist-check`)

| 코드 | 대상 | 실패 조건 |
|---|---|---|
| `DST101` | 루트 `pyproject.toml` | 버전이 릴리스 형식(`1.2.3`, `1.2.3rc1` 등)이 아님 |
| `DST102` | `packs/pyproject.toml`과 README·`docs/`·`guide/`의 버전 표기(`tystio-agent==`, `tystio-packs==`, `guide/site/home.html`·`build.py`의 `v<버전>`) | 루트 `pyproject.toml`의 버전과 다름 |
| `DST103` | 런타임 의존성, extra, dependency group | 0.3의 `motif-pack-*` 배포본을 요구함 |
| `DST104` | 팩 폴더(`packs/<그룹>/<팩>`)의 `pyproject.toml` | `[project]` 표가 있음 |
| `DST105` | `--tag`(기본값 `RELEASE_TAG`) | `v<버전>`과 다름 |
| `DST106` | `dist/` | `tystio_agent`와 `tystio_packs`의 wheel(`.whl`)과 sdist(`.tar.gz`) 네 파일이 아님 |
| `DST107` | wheel 파일 | `tystio/__init__.py`나 `tystio/packs/__init__.py`가 있거나, `tystio-agent` wheel에 `tystio/agent/` 밖의 파일이, `tystio-packs` wheel에 `tystio/packs/<팩>/` 밖의 파일이 있거나, 파일 목록이 소스 트리(링크를 따라간 `_shared` 포함)와 다르거나, `LICENSE`가 없음 |
| `DST108` | wheel 메타데이터 | 이름, 버전, Python 범위, 라이선스, 의존성, extra가 각 `pyproject.toml`과 다르거나, `tystio-agent`의 entry point가 console script가 아니거나 팩을 등록하거나, `tystio-packs`의 `tystio.packs` entry point가 `packs/`의 모든 팩이 아님 |
| `DST109` | sdist | `tystio-agent` sdist에 `pyproject.toml`, `PKG-INFO`, 영어·한국어 README, recipes 문서, `LICENSE`, `check_dist.py`, `tests/conftest.py`, 코어 소스, 모든 `test_*.py` 중 빠진 것이 있거나, `tystio-packs` sdist에 `pyproject.toml`, `PKG-INFO`, `README.md`, `LICENSE`, `conftest.py`, `_shared`, 팩마다 `pyproject.toml`·`README.md`·소스·모든 `test_*.py` 중 빠진 것이 있거나, 링크가 있음 |
| `DST110` | `tystio-agent` wheel만 설치한 새 가상 환경 | `tystio-agent` 밖의 배포본이 설치되거나, `tystio.agent.*` import가 `pip install 'tystio-agent[`를 안내하는 `ImportError` 밖의 이유로 실패하거나, 팩이 하나라도 보이거나, `tystio-agent --help`가 `usage: tystio-agent`로 시작하지 않거나, `python -m tystio.agent.cli --help`가 실패하거나, README Quick Start 출력이 다름 |
| `DST111` | `--extras`: 두 wheel과 `docling`을 뺀 모든 extra를 설치한 새 가상 환경 | 모듈 import가 실패함 |
| `DST112` | `--install`: `dist/`에서만 `core`, `core[pdf]`, `core[all]`을 설치한 새 가상 환경 | `core`에 팩이 보이거나, `core[pdf]`·`core[all]`에서 모든 팩이 `find_packs()`와 `tystio-agent pack list`에 배포본 `tystio-packs`로 나오지 않거나, `load_pack`이 설치하지 않은 extra 안내 밖의 이유로 실패함(`core[all]`에서는 어떤 이유로든 실패함) |
| `DST113` | 두 `pyproject.toml`의 extra | 코어의 팩 extra가 `tystio-packs[<팩>]==<버전>`이 아니거나, 코어 `all`이 `tystio-packs[all]==<버전>`이 아니거나, `tystio-packs`에 팩 extra가 없거나, `tystio-packs`의 `all`이 어느 팩 extra의 요구사항을 빠뜨림 |

- 버전의 원본은 루트 `pyproject.toml`이고 `set_version.py`로만 바꿉니다. 루트 버전과 README·`docs/`·`guide/`의 버전 표기를 함께 고치고 `uv lock`을 실행합니다.
- `check_dist.py`는 `dist/`에서 `.whl`과 `.tar.gz`만 세고, 다른 파일이 섞이면 배포 작업(`publish.yml`)이 거부합니다.
- `make build`는 sdist에서 wheel을 빌드하므로 sdist가 같은 wheel을 만든다는 것도 함께 확인됩니다.
- `--extras`가 `docling`을 빼는 이유: torch 같은 수 GB의 모델 의존성을 끌어와 작업마다 설치하기에 너무 큽니다. 그 연결 코드(`blocks/document/provider.py`)는 `tests/blocks/test_blocks_document.py`가 가짜 `docling` 모듈로 검사합니다.
- `--install`은 서드파티 의존성만 패키지 색인에서 받습니다. `pdf`처럼 extra가 필요한 팩은 코어만 설치했을 때 자기 extra를 안내하며 불러오지 못하는 것이 정상입니다.

### 14.12 `scripts/new_pack.py`가 만드는 것

- 이름과 그룹은 `Pack(...)`으로 검사합니다. 이미 있는 팩, 코어 extra나 entry point와 같은 이름, 표준 블록 이름은 거부합니다.
- 배포본을 만들지 않습니다. 생성하는 파일: `pyproject.toml`(pytest 설정만), README, `__init__.py`, `py.typed`, `tests/test_<팩>_tools.py`(이름·그룹·라이선스·언어·지역 선언과 빈 도구 목록 검사)
  - README 첫 줄은 기존 팩과 같은 꼴입니다: `<title> <그룹> pack for tystio-agent: <summary>`(`--title`, `--summary`, 한 줄).
  - `language` 팩은 `languages=["<팩>"]`, `locale` 팩은 `locales=["<팩 대문자>"]`와 `--languages`로 받은 `languages`를 적습니다(`locale` 팩은 `--languages`가 필수).
  - `locale`·`domain`·`governance` 팩에는 `glossary.py`와 그 테스트도 만듭니다.
- `--shared`는 `pyproject.toml`에 `[tool.tystio] shared = true`를 적고 `check_shared.py --link`와 같은 링크(`tests/shared` → `packs/_shared/tests`)를 만듭니다.
- 루트 `pyproject.toml`에 빈 extra(`<팩> = []`, `all` 앞), entry point, wheel `packages`와 `dev-mode-dirs`, sdist `only-include`, `mypy_path`를 더하고 `uv lock`, `uv sync`를 실행합니다(`--no-lock`이면 건너뜀). 서드파티 의존성은 직접 extra와 `all`에 적습니다.

## 15. 알려진 예외

위 규칙과 어긋나는 현재 코드를 여기에 적습니다. 이 코드를 따라 하지 말고, 고칠 때 이 목록에서 지웁니다. 지금은 없습니다. 규칙 자체의 예외(사유가 있는 것)는 각 규칙 옆에 적습니다.

