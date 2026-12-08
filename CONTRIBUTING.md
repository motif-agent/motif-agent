# 기여 안내

이 문서는 코어(`motif.agent`)와 Pack(`motif.packs.*`) 전체의 규칙입니다. 규칙은 지금 코드가 따르는 방식을 적은 것이고, 어긋난 곳은 마지막 절 "알려진 예외"에 모았습니다.

- **[CI]** 표시가 있는 규칙은 `make quality`(lint, mypy, 테스트)나 `make dist-check`가 검사합니다. 어기면 CI가 실패합니다. 어느 도구가 검사하는지는 "검사 목록"에 있습니다.
- 표시가 없는 규칙은 리뷰에서 확인합니다.
- 리뷰는 아래 다섯 가지를 먼저 봅니다.
  1. 모호한 입력은 추측하지 않고 `None`을 돌려주거나 거부하는가
  2. 부수 효과(외부 호출, 시각, 난수)는 `ctx`나 clock을 통하는가
  3. 금액과 비율은 `Decimal`이고 반올림이 명시되어 있는가
  4. 외부 입력에 크기·개수·깊이 상한이 있고 정규식이 선형 시간인가
  5. 비밀값이 로그, 감사 기록, 에러, `repr`에 남지 않는가

PR을 열기 전에 `make quality`를 실행합니다. 팩을 바꿨다면 `uv run python scripts/test_pack.py <팩>`도, 배포 설정을 바꿨다면 `make dist-check`도 실행합니다.

## 1. 구조와 경계

### 1.1 `motif.agent` 안의 층 [CI]

각 부분은 아래층만 import합니다. 같은 층끼리도 import하지 않습니다.

| 층 | 부분 | 담는 것 |
|---|---|---|
| 0 | `contracts`, `core` | 공통 결과 계약, 효과 저널·중재·정책·감사의 핵심 |
| 1 | `sdk` | `Runtime`, `Context`, `@agent`·`@block`, Profile, 감사 발행 |
| 2 | `blocks`, `bridge`, `ext` | 표준 블록, 외부 Agent SDK 연결, 저장소·통합·재생 |
| 3 | `devtools`, `recipes` | CLI·manifest·추적, 블록을 엮은 레시피 |
| 4 | `app` | `App`, `Module`, `Pack`, HTTP |

- 위층을 꼭 써야 하면 `scripts/check_boundary.py`의 `ALLOWED_UPWARD`에 사유와 함께 적습니다. 쓰이지 않게 된 예외는 검사가 실패로 보고합니다.
- `core`와 `ext`는 `sdk`를 import할 수 없으므로 자기 영역의 예외 기반 클래스를 둡니다(5절).

### 1.2 표준 블록과 Pack

표준 블록(`motif.agent`)은 **처리 방식**을 담고, Pack(`motif.packs.*`)은 **지식**을 담습니다.

| | 표준 블록 | Pack |
|---|---|---|
| 담는 것 | 처리 엔진, 공통 계약(`motif.agent.contracts`), 확장 지점, 표준의 형식 | 한 언어·국가·도메인·포맷·프로토콜·서비스의 낱말, 코드 목록, 할당표, 법·규정 |
| 예 | `pii.mask`, `date.resolve`, `normalize`, `Money`, `ParsedNumber` | 한국어 수사, 주민등록번호 규칙, 중국어 단위, 공휴일, 세율, XBRL |
| 바뀌는 이유 | 엔진이 개선될 때 | 언어 사용, 법, 기관 자료가 바뀔 때 |

어디에 둘지는 위에서부터 처음 "예"가 나오는 곳으로 정합니다.

1. 한 언어·국가·도메인·포맷·서비스를 알아야만 동작하나요? → Pack
2. 법이나 기관이 정하고 바뀔 수 있는 자료(공휴일, 검증 숫자 규칙, 세율, 코드표)가 필요한가요? → Pack
3. 여러 Pack이 같은 모양의 결과를 내나요? → 그 모양(계약)만 `motif.agent.contracts`에, 구현은 각 Pack에 둡니다.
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
- 의존은 한 방향입니다. Pack은 표준 블록을 쓰고, 표준 블록은 Pack을 import하지 않습니다 [CI]. 코어 테스트(`tests/`)도 Pack을 import하지 않습니다 [CI].
- 하지 않는 것:
  - 표준 블록의 상태를 바꾸거나 몽키패치하기
  - `motif.agent`의 `_`로 시작하는 내부 경로나 `__all__`에 없는 이름을 import하기 [CI]
  - `ctx`의 비공개 속성(`ctx._runtime` 등)에 접근하기
  - 표준 블록의 문자열에 한글·한자·가나나 국가 전화 코드(`+82` 등)를 두기 [CI]. 독스트링, 주석, 전각·CJK 문장 부호는 검사하지 않습니다. 예외 목록(`ALLOWED`)은 비어 있고, 언어 자료가 아닌데 검사에 걸릴 때만 사유를 적어 추가합니다.
- 승격과 강등:
  - 두 개 이상의 Pack이 같은 모양의 결과를 주고받아야 하면 그 계약을 표준 블록으로 올립니다. 구현이 비슷할 뿐인 중복은 그대로 둡니다.
  - 표준 블록에 있던 것을 Pack으로 옮기는 일은 메이저 릴리스에서만 합니다.

### 1.3 Pack의 층과 그룹

Pack은 아래층만 import합니다. 같은 층끼리, 위층은 import하지 않습니다. 아래층 Pack도 자기 `pyproject.toml`의 의존성에 `motif-pack-<이름>`으로 적었을 때만 import합니다 [CI]. 같은 층의 여러 Pack이 함께 쓸 것은 계약으로 만들어 표준 블록으로 올립니다.

| 층 | 그룹 | 담는 것 |
|---|---|---|
| 1 | `language` | 한 언어의 표현: 수사, 날짜 표현, 문자 정규화 |
| 2 | `locale` | 한 나라에서 무언가를 식별하고 표기하는 형식: 식별번호, 전화, 주소, 공휴일. 금액(`Money`)은 다루지 않습니다 [CI]. |
| 3 | `format`, `protocol` | 파일과 메시지의 구조 |
| 4 | `integration` | 외부 서비스 연동. 네트워크 호출은 이 그룹에만 둡니다. |
| 5 | `domain` | 금액, 권리, 의무를 판정하는 업무 규칙 |
| 6 | `governance` | 통제와 규제 |

어느 그룹에 둘지는 위에서부터 처음 "예"가 나오는 곳으로 정합니다.

1. 금액, 비율, 자격, 의무를 계산하거나 판정하나요? → `domain`
2. 한 나라에서 사람·물건·장소·날짜를 식별하거나 표기하는 형식인가요? → 두 도메인 이상에서 쓰거나 도메인 밖에서도 쓰이면 `locale`, 한 도메인 안에서만 의미가 있으면 그 `domain`
3. 파일이나 메시지의 구조인가요? → `format`, `protocol`
4. 외부 서비스 연동인가요? → `integration`
5. 한 언어의 표현인가요? → `language`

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
- **코어의 나머지 부분**(`core`, `sdk`, `ext`, `bridge`, `devtools`)은 `__init__.py`를 비워 두고, 각 모듈이 자기 `__all__`을 가집니다. 공개 진입점은 `motif.agent`, `motif.agent.sdk`, `motif.agent.app`이 내보냅니다.
- **팩**은 `packs/<그룹>/<팩>/`에 두고, 주제당 모듈 하나를 둡니다.
  - 모든 팩에 있는 것: `pyproject.toml`, `README.md`, `src/motif/packs/<팩>/__init__.py`(Pack 정의와 도구 등록), `py.typed`, `tests/`
  - 주제 모듈 외에 둘 수 있는 것:
    - `_tools.py`: 모델이 쓰는 도구 함수
    - `profile`: 앱 전체에 쓰는 설정
    - `glossary.py`: 원어 용어표. `locale`, `domain`, `governance` 팩에는 반드시 둡니다 [CI].
    - `_pack.py`: 주제 모듈이 `@pack.block`을 쓸 때 순환 import를 피하려고 Pack을 따로 정의하는 곳
  - 공개 모듈은 끝에 `__all__`을 두고, 비공개 모듈(`_walk.py`, `_archive.py`)은 `__all__`을 두지 않습니다.
- 경고 기준(CI를 실패시키지 않음): 팩 모듈 300줄, 팩 `_tools.py` 150줄, 팩 안 한 폴더의 항목 8개. 경고가 나오면 주제를 나누거나 영역 폴더로 묶습니다(10절).
- 함수가 50줄을 넘거나 키워드 인자가 6개를 넘으면 나누거나 설정 객체로 묶을지 검토합니다.

## 2. 이름

- 공개 이름 규칙은 `motif.agent.sdk.naming`과 `scripts/check_naming.py`를 따릅니다 [CI].
  - 이름의 각 부분은 밑줄 없는 소문자와 숫자로 씁니다.
  - 동작은 `VERBS`에 있는 동사로 씁니다.
  - 공개 import 경로에는 밑줄, 약어, 예약어를 쓰지 않습니다.
  - `__all__`로 내보내는 함수 이름은 승인된 동사 하나입니다(`parse`, `extract`, `validate`, `calculate`, `fetch` 등).
- 표준 블록은 경로가 하나입니다.
  - `<주제>.<동사>` 블록은 `motif.agent.blocks.<주제>` 패키지에 두고 함수 이름을 동사로 씁니다(`pii.mask`는 `blocks/pii/block.py`의 `mask`).
  - 한 단어 블록은 같은 이름의 패키지에 둡니다(`classify`).
  - 한 주제에 블록이 여럿이면 같은 패키지의 `block.py`에 나란히 둡니다(`sql.generate`, `sql.query`).
  - `@block(role=...)`은 이 공개 이름이고, 표준 블록 목록은 `motif.agent.blocks.catalog`가 가집니다.
- 팩과 팩 식별자의 이름 [CI]:

| 대상 | 규칙 |
|---|---|
| `language` Pack | ISO 639-1 코드(`ko`, `en`)로 짓고 `languages`에 그 코드를 적습니다. |
| `locale` Pack | ISO 3166-1 코드의 소문자(`kr`)로 짓고 `locales`에 대문자 코드를 적습니다. 도구 동사는 `validate`, `detect`, `normalize`, `parse`, `format`, `mask`, `extract`, `match`, `resolve`만 씁니다. |
| 그 밖의 Pack | 포맷, 표준, 서비스, 도메인의 낱말로 짓습니다. 나라 이름을 붙이지 않습니다. 표준 블록 이름(`pii`, `sql` 등)은 쓸 수 없습니다. |
| 식별자 | ASCII 영어, 세 단어 이하, 약어 금지. 공개 이름(`<팩>.<주제>.<동사>`)이 맥락을 주므로 함수 이름에 되풀이하지 않습니다. |
| 원어 용어 | 식별자로 쓰지 않습니다. `glossary.py`의 `TERMS`에 원어 용어와 식별자를, `AVOID`에 쓰지 않을 낱말과 대신 쓸 식별자를 적습니다. |
| 상수 | 숫자 낱말로 짓지 않습니다(`TWELVE`). |

- 코드에서 지키는 이름 관례:
  - 고정 상한은 `MAX_*`, 바꿀 수 있는 기본값은 `DEFAULT_*`
  - 인자 검사 함수는 `require_*(module, field, value)`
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

- 처리 대상은 위치 인자로, 옵션은 키워드 전용 인자(`*` 뒤)로 받습니다. 팩에서는 기본값이 있는 인자가 모두 키워드 전용이고 [CI], bool 인자는 키워드 전용이며 [CI], 위치 인자는 `ctx`를 포함해 4개, 인자는 모두 6개 이하입니다 [CI].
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
  - 공개 이름, 시그니처, 팩 도구 ID, Profile 설정이 바뀌면 스냅샷을 갱신합니다 [CI]: `MOTIF_UPDATE_PUBLIC_SURFACE=1 uv run pytest tests/project/test_project_public_surface.py`.
- 확장은 코어를 고치지 않고 정해진 지점으로 합니다: Profile/Setting, Provider, `Pack(extends=)`, `ctx.http`.
  - 런타임이 주입하는 확장 지점(저널, 감사 싱크, 서명기, clock)은 작은 `Protocol`로 정의하고, 쓰는 쪽은 구현이 아니라 Protocol에 의존합니다.
  - 블록의 Provider는 비동기 호출 하나를 감싼 frozen dataclass(`JsonProvider` 계열)입니다. 구현은 `ParserProvider.pymupdf()` 같은 클래스 메서드로 만듭니다.
  - Verifier는 `verifier_version`을 가진 클래스입니다.
- 이름(`<팩>`)이나 도구 ID가 이미 설치된 팩과 겹치면 `app.include`가 거부합니다.

## 4. 타입과 데이터

- mypy strict를 통과합니다 [CI]. `# type: ignore`는 타입 정보가 없는 외부 라이브러리 import에만 씁니다.
- 최신 문법을 씁니다 [CI]: `X | None`, PEP 695 제네릭과 `type X = ...` 별칭.
- 값의 종류가 정해져 있으면 문자열 대신 타입으로 표현합니다.
  - 상태와 종류: `StrEnum`
  - 작은 결과 표시: `Literal`
  - 같은 변수를 세 가지 이상의 문자열과 비교하지 않습니다(팩 [CI] `MOT104`).
- 결과 값은 frozen dataclass로 둡니다.
  - 생성 시 검사는 `__post_init__`에서 합니다.
  - 정규화가 필요하면 `object.__setattr__`를 씁니다.
  - 고칠 수 있는 dataclass는 비공개 작업 상태(`_Walk`, `_RunLedger`)에만 씁니다.
- JSON으로 내보내기:
  - 공통 계약(`motif.agent.contracts`)과 팩 결과는 `to_dict()`를 가집니다.
  - 표준 블록 결과는 `blocks/values.py`의 `json_value`가 바꿉니다: `Decimal`은 문자열, Enum은 값, 날짜는 ISO 형식이 됩니다.
  - 숫자 값은 JSON에서 문자열입니다.
- 상수는 읽기 전용으로 둡니다: `frozenset`, `tuple`, `MappingProxyType`. 모듈 전역의 변경 가능한 상태는 두지 않고, 프로세스 단위 등록부는 weakref로만 둡니다.
- 세 개 이상의 고정 길이 튜플을 돌려주지 않고 dataclass로 돌려줍니다(팩 [CI] `MOT102`).
- 금액과 비율:
  - `Decimal`로 다룹니다. 팩에서는 `float()`를 쓰지 않습니다 [CI].
  - 반올림 방식과 자릿수를 명시합니다. 팩은 `ROUND_HALF_UP`을 쓰고 `-0`을 돌려주지 않습니다.
  - 계산은 정밀도를 정한 `localcontext` 안에서 합니다. 숫자 읽기 팩은 `contracts.number`의 `PRECISION`과 `normalize`를 씁니다.
- 함수 본문의 숫자는 0, 1, 2, 10, 100만 씁니다. 나머지는 이름 붙은 모듈 상수로 둡니다(팩 [CI] `MOT103`). 상수는 모듈 맨 위, import 바로 아래에 모읍니다.

## 5. 오류

- 메시지 형식은 `<경로>: <인자>: <문제>`이고, 고칠 방법까지 적습니다 [CI].
  - 경로는 `src/motif` 기준 모듈 경로입니다. 모듈마다 `MODULE = "<경로>"`를 두고 `f"{MODULE}: ..."`로 씁니다.
  - 경로는 사용자가 호출한 공개 API 위치를 가리켜도 됩니다.
  - 다른 오류를 감싸면 안쪽 메시지를 경로째 잇습니다.
- 어떤 예외를 쓸지:
  - 인자와 설정이 잘못됨 → `ValueError`. 팩은 타입이 틀린 입력에도 `TypeError` 대신 `ValueError`를 씁니다.
  - `sdk`와 그 위층의 실행 오류 → `SdkError`의 하위 클래스
  - 블록에서 모델·Provider의 응답이 계약에 맞지 않음 → `<명사>Invalid(BlockInvalid)`
  - `core`와 `ext`는 `sdk`를 import할 수 없으므로 영역별 기반 클래스(`PersistenceError` 등)를 `Exception`에서 만듭니다.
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

- 외부 호출은 `ctx`를 통해서만 합니다. 팩의 HTTP 호출은 `ctx.http(provider)`로 하고, 자격 증명은 `CredentialTransport`로 붙입니다.
- 현재 시각은 clock 모듈에서만 읽습니다 [CI]: `datetime.now`, `date.today`, `time.time`.
  - 시각이 필요한 객체는 `clock: Clock`(`core/runs/clock.py`)을 받습니다.
  - 마감 시간 측정에는 `time.monotonic`을 써도 됩니다.
- ID는 `uuid.uuid4().hex`로, 토큰은 `secrets.token_hex(<이름>_BYTES)`로 만듭니다.
- 스레드 사이에서 공유하는 상태는 `threading.Lock`으로 지킵니다. 블로킹 I/O(파일 저널, 문서 파싱)는 `asyncio.to_thread`나 offload로 이벤트 루프 밖에서 합니다.
- 루프 안에서 바뀌는 이름은 10개 이하로 두고, 상태는 객체 하나에 담습니다(팩 [CI] `MOT105`).
- 다섯 번 이상 이어지는 분기 대신 경우별 함수 표를 씁니다(팩 [CI] `MOT106`).

## 7. 보안과 입력 한도

- 외부 입력에는 크기·개수·깊이의 상한을 둡니다.
  - 상한은 `MAX_*` 상수로 두고, 공개 함수 입구에서 검사합니다.
  - 바꿀 수 있는 상한은 `DEFAULT_*`를 기본값으로 하는 설정 객체에 두고, 만들 때 검사합니다.
- 신뢰할 수 없는 텍스트에 쓰는 정규식은 선형 시간이어야 하고, 긴 적대적 입력 테스트를 둡니다.
- 숫자는 `\d` 대신 `[0-9]`로 찾습니다. `\d`는 다른 문자 체계의 숫자도 맞춥니다.
- 비밀값은 감사 기록, 로그, 에러 메시지, `repr` 어디에도 남기지 않습니다. `field(repr=False)`를 쓰거나 `__repr__`이 `<hidden>`을 출력하게 합니다.
- JSON 응답은 크기를 먼저 확인하고, 너무 깊은 JSON(`RecursionError`)은 응답 오류로 바꿉니다.
- XML은 DOCTYPE·ENTITY를 거부하고 요소 수에 상한을 둡니다.
- 압축은 풀기 전에 항목 수, 항목별 크기, 전체 크기를 확인하고 `..` 경로를 거부합니다.

## 8. 선택 의존성

- 선택 의존성은 extra(`motif-agent[otel]`)로 설치합니다.
- 선택 의존성을 쓰는 모듈은 맨 위에서 `try: import ... except ImportError`로 불러옵니다. 없으면 경로와 설치 안내를 붙여 `ImportError`를 다시 냅니다. 모듈 자체가 선택 부분이므로, 코어의 나머지는 이 모듈을 import하지 않습니다.
- 한 함수만 선택 의존성을 쓰면 그 함수 안에서 import합니다.
- 타입에만 필요하면 `TYPE_CHECKING` 아래에서 import합니다.
- 설치 안내는 `INSTALL_HINT = "install the optional dependency with: pip install 'motif-agent[<extra>]'"` 형식으로 씁니다.

## 9. 팩 구현

### 9.1 도구

- `_tools.py`는 모델이 쓰는 도구 함수만 둡니다.
  - 도구 함수는 `async def <동사>_<주제>`이고, 주제 모듈의 동기 함수를 부릅니다.
  - 결과는 `to_dict()`, dict 목록, 또는 문자열로 돌려줍니다. 금액과 수는 문자열로 내보냅니다.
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

법이나 규정의 수치로 계산하는 Pack(세무, 노무, 보상 기준 등)은 아래를 따릅니다. 검사는 처음 규정 기반 Pack을 들일 때 CI에 더합니다.

- 규정 수치와 항목은 `_rules/y<연도>/<주제>.py`에 둡니다. 이 모듈에는 frozen dataclass 인스턴스와 상수만 두고, 함수, 분기, 입출력은 두지 않습니다.
- 규칙 항목은 `id`(ASCII), `term`(원어 용어), `source`(근거 조문), `effective`(적용 기간)를 가집니다.
- 로직 모듈은 규정 수치를 직접 쓰지 않고 규칙 데이터를 읽습니다. 항목별 처리는 분기 대신 규칙 표를 읽는 엔진 하나로 합니다.
- 연도가 바뀌면 연도 폴더를 더합니다. 지난 연도는 오류만 고치고 CHANGELOG에 적습니다.
- 계산 결과는 `applied`(적용한 규칙 id)를 담고, Verifier는 같은 규칙 데이터로 다시 계산합니다.
- 규칙 id마다 테스트가 하나 이상 있고, 기대값은 공식 계산 사례에서 가져옵니다.

### 9.4 배포

- 팩마다 배포본 `motif-pack-<이름>`이 있습니다.
- `pyproject.toml`의 공통 내용:
  - 코어를 `motif-agent==<같은 버전>`으로 고정합니다.
  - entry point `motif.packs`에 `<이름> = "motif.packs.<이름>:pack"`을 둡니다.
  - `LICENSE`와 `py.typed`를 포함합니다.
- 코어의 extra(`motif-agent[<이름>]`, `all`)로 설치합니다.
- 버전은 `scripts/set_version.py`로 코어와 함께 바꿉니다.
- 이 저장소 밖의 팩은 `motif-agent>=V,<다음 메이저`처럼 범위로 의존합니다.

## 10. 코드 스타일

- PEP 8 이름, import 순서, 줄 길이 100, `ruff format`을 따릅니다 [CI].
- 변경 가능한 기본 인자와 흔한 버그 패턴을 쓰지 않습니다 [CI].
- 상대 import를 쓰지 않습니다 [CI].
- `print`를 쓰지 않습니다 [CI]. CLI, 앱 배너, trace, fork 보고, scripts, tests만 예외입니다.
- 주석을 쓰지 않습니다 [CI]. 도구 지시(`type:`, `noqa`, `pragma`, `fmt:`)만 허용합니다. `noqa`에는 `# noqa: CODE -- 사유`로 사유를 붙이고, 팩의 `noqa`는 사유가 필수입니다 [CI].
- docstring은 한 줄입니다 [CI]. `_tools.py`만 예외입니다.
  - docstring에는 시그니처로 알 수 없는 계약(반올림, `None`의 뜻, 우선순위, 보안 동작)만 적습니다.
  - 사용 예는 `docs/`에 둡니다.
- 팩 소스는 순환 복잡도 10 이하이고 [CI], 이름은 ASCII입니다 [CI]. 쓰이지 않는 `noqa`는 두지 않습니다 [CI].

## 11. 테스트

- 테스트 파일 이름 [CI]:
  - 코어: `tests/<영역>/test_<영역>_<주제>.py`
  - 팩: `packs/<그룹>/<팩>/tests/test_<팩>_<주제>.py`
- 테스트 함수 이름은 동작을 서술하는 문장으로 씁니다.
- 여러 파일이 쓰는 가짜 객체는 `tests/*_fakes.py`에, 실행 도구는 `tests/*_support.py`에 둡니다. 여러 구현이 같이 통과해야 하는 계약은 `tests/*_contract.py`에 클래스로 둡니다(예: `JournalContract`).
- 비동기 테스트는 그냥 `async def test_...`로 씁니다(`asyncio_mode = "auto"`). `unittest.mock` 대신 가짜 객체와 `monkeypatch`를 씁니다.
- 오류는 `pytest.raises(..., match=...)`로 메시지까지 확인합니다. 에러 경로마다 테스트를 둡니다.
- 테스트에서 네트워크를 쓰지 않습니다. 외부 연동은 가짜 transport로 시험합니다. 실제 서비스는 환경 변수(`MOTIF_TEST_POSTGRES_DSN`)가 있을 때만 실행하고, CI의 별도 작업에서 돌립니다.
- 기대값은 근사가 아니라 정확한 값으로 적습니다.
- 커버리지 기준:
  - 전체 85% 이상 [CI]
  - 팩은 코어와 그 팩만 설치한 환경에서 100% [CI]: `scripts/test_pack.py`
- 문서 예제는 테스트가 실행합니다 [CI]:
  - README의 Quick Start
  - `docs/recipes*.md`의 출력
  - `docs/packs*.md`의 이름과 주석에 적은 값
  - 영어와 한국어 문서의 코드가 같은지
- 무작위 입력 테스트는 시드를 고정합니다.

## 12. 문서와 공개 글

- 코드와 메시지는 영어로, CHANGELOG와 `*.ko.md`는 한국어로 씁니다. 영어 문서와 한국어 문서는 같은 코드를 씁니다.
- 동작이 바뀌면 CHANGELOG의 `Unreleased`에 적습니다. 호환되지 않는 변경은 따로 표시합니다.
- 공개 글(추적 파일, 커밋 메시지, PR 제목과 설명)은 코드가 하는 일만 설명합니다 [CI]. 사업이나 상품 정보를 적지 않고, 걸러낼 표현은 `scripts/wording.sha256`에 해시로만 둡니다.

## 13. 성장 기준

구조는 커질 때 정한 자리로만 늘어납니다. 한 폴더의 항목은 8개 안팎을 넘기지 않습니다.

| 상황 | 하는 일 |
|---|---|
| 새 팩이 필요함 | `scripts/new_pack.py <이름> --group <그룹>`으로 `packs/<그룹>/<팩>/`에 만듭니다. |
| 팩 안의 주제가 늘어남 | 주제당 모듈 하나를 둡니다. 모듈이 300줄을 넘으면 주제를 나눕니다. |
| 팩 폴더의 항목이 8개를 넘음 | 영역 폴더로 묶고 import 경로에 드러냅니다(`motif.packs.finance.loan`, `.valuation`). 도구 ID(`<팩>.<주제>.<동사>`)는 바꾸지 않습니다. |
| 팩에 외부 연동이 필요함 | `integration` 그룹의 팩에 둡니다(9.2절). |
| 두 팩이 같은 모양의 결과를 주고받음 | 그 계약을 `motif.agent.contracts`로 올립니다. |
| 코어에 새 부분이 필요함 | `scripts/check_boundary.py`의 `CORE_LAYERS`에 층을 정해 더합니다 [CI]. |
| 팩을 없앰 | 메이저 릴리스에서 extra와 배포본을 함께 내리고 CHANGELOG에 적습니다. |

### 새 팩 체크리스트

1. `uv run python scripts/new_pack.py <이름> --group <그룹>`
2. 주제 모듈, `_tools.py`, `profile`을 채우고 `packs/<그룹>/<팩>/tests/`에 테스트를 둡니다(커버리지 100%). `locale`, `domain`, `governance` Pack은 생성된 `glossary.py`에 원어 용어를 적습니다.
3. `MOTIF_UPDATE_PUBLIC_SURFACE=1 uv run pytest tests/project/test_project_public_surface.py`로 스냅샷을 갱신하고, 패키징 테스트의 팩 목록에 추가합니다.
4. `make quality`, `uv run python scripts/test_pack.py <이름>`, `make dist-check`가 통과하는지 확인합니다.
5. 첫 릴리스 전에 PyPI와 TestPyPI에 `motif-pack-<이름>` 프로젝트의 pending trusted publisher(저장소 `motif-agent/motif-agent`, 워크플로 `publish.yml`, 환경 `pypi`/`testpypi`)를 등록합니다.
6. `docs/packs.md`, `docs/packs.ko.md`, CHANGELOG에 설치와 사용 예를 적습니다.

## 14. 검사 목록

| 도구 | 검사하는 것 |
|---|---|
| ruff `E`, `N`, `I`, `B`, `UP`, `TID`, `T20`, `BLE`, `ruff format` | 이름, import, 포맷, 버그 패턴, 최신 문법, 상대 import, `print`, `except Exception` |
| ruff `C90`, `PLR0912`, `PLR0913`, `PLR0917`, `FBT001`, `FBT002`, `PLC2401`, `PLC2403`, `RUF100` (팩 소스) | 복잡도, 인자 수, bool 인자, ASCII 이름, 쓰이지 않는 `noqa` |
| mypy strict | 타입 |
| `scripts/check_naming.py` | 공개 이름 문법과 동사, 팩 이름과 그룹 폴더, 팩 식별자 길이와 약어, 용어표 |
| `scripts/check_boundary.py` | `motif.agent` 안의 층, 표준 블록과 Pack의 경계, Pack의 층, `locale`의 금액, 표준 블록의 언어·국가 자료 |
| `scripts/check_style.py` | 주석, 한 줄 docstring, 에러 경로, clock, 팩의 `float()`, 테스트 파일 이름, 크기 경고 |
| `scripts/check_shape.py` (팩 소스) | 아래 `MOT` 규칙 |
| `scripts/check_wording.py`, CI `wording` 작업 | 공개 글 |
| `tests/project/` | 공개 API 스냅샷, 문서 예제, 패키징, 지난 버전 자료 호환 |
| pytest-cov, `scripts/test_pack.py` | 커버리지 85%, 팩 100% |
| `make dist-check` | 배포본 내용, 설치, extra |

`scripts/check_shape.py`의 규칙입니다. 정당한 예외는 그 줄에 `# noqa: MOTnnn -- 사유`를 붙입니다.

| 코드 | 규칙 |
|---|---|
| `MOT101` | 기본값이 있는 인자는 키워드 전용(`*` 뒤) |
| `MOT102` | 세 개 이상의 고정 길이 튜플을 돌려주지 않음. frozen dataclass로 돌려줌 |
| `MOT103` | 함수 본문의 숫자는 0, 1, 2, 10, 100만. 나머지는 이름 붙은 모듈 상수 |
| `MOT104` | 같은 변수를 세 가지 이상의 문자열과 비교하지 않음. 상태는 enum으로 |
| `MOT105` | 루프 안에서 바뀌는 이름은 10개 이하. 상태는 객체 하나에 |
| `MOT106` | 다섯 번 이상 이어지는 분기 대신 경우별 함수 표 |
| `MOT107` | `noqa`에는 사유 |
| `MOT108` | 숫자 낱말로 지은 상수 이름 금지(`TWELVE`) |

## 15. 알려진 예외

아래는 위 규칙과 어긋나는 현재 코드입니다. 이 코드를 따라 하지 말고, 고칠 때 이 목록에서 지웁니다.

- **타입**
  - `App(mode: str)`은 이미 있는 `Mode` Literal 대신 문자열을 받습니다.
  - 중재 거부 사유와 감사 `decision`이 `str`입니다.
  - `ExecutionResult`는 성공 상태에도 `error`를 가질 수 있습니다.
  - `run_lifecycle.ALLOWED_OPERATIONS`는 정의만 있고 강제되지 않습니다.
  - dart `statement`의 `division` 인자가 공개된 `Division` Literal 대신 `str`입니다.
- **오류 경로**: 약 110개 모듈이 `MODULE` 상수 없이 경로를 직접 씁니다. 대부분 코어 모듈이고, 팩에서는 `finance/_common.py`입니다. `en/_walk.py`, `zh/_hanzi.py`, `kr/patterns.py`에는 `MODULE`이 없습니다.
- **블록**
  - `calculate(ctx, expression, variables=None)`의 옵션이 위치 인자입니다.
  - `tool.dispatch`가 위치 인자 5개를 받습니다.
- **상수**
  - `otel.py`, `core/effects.py`의 모듈 상수 일부가 고칠 수 있는 `dict`입니다.
  - `MAXIMUM_DEPTH`, `SUBJECT_LIMIT`처럼 `MAX_*` 관례를 따르지 않는 이름이 있습니다.
- **정규식**: `ko`의 `number`·`date`, `kr/patterns.py`, `zh/_hanzi.py`, `en/number.py`가 `\d`를 씁니다.
- **입력 상한**
  - `ko.date.resolve`, `ko.quantity`, `ko.hangul`, `kr.identifier.detect`, `kr.phone`에 길이 상한이 없습니다.
  - `ko`에는 적대적 입력 시간 테스트(`test_ko_limits.py`)가 없습니다.
  - finance Verifier의 `json.loads`에 크기 상한이 없습니다.
- **finance**
  - Verifier가 `float` 값을 받습니다.
  - `npv`는 `require_rate`의 0–1 범위 대신 -1 초과면 받습니다.
- **분기**: `en`·`zh`의 날짜 읽기(`_read`)가 6–9개 분기 사슬입니다. 함수 표를 쓰는 `ko`와 다르고, `MOT106` 검사를 피해 갑니다.
- **팩 생성기**: `new_pack.py`가 만드는 테스트 파일(`test_<팩>_pack.py`), README, `locale` 팩의 `languages`가 기존 팩과 다릅니다.
- **레거시**
  - 인자 세 개짜리 Verifier(`DeprecationWarning`)와 경로 없는 녹화(`Replayer(legacy_route=)`)가 남아 있습니다. 다음 메이저 릴리스에서 지웁니다.
  - dart `__init__`의 docstring에 한국어가 있습니다.
