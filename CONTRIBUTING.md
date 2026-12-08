# 기여 안내

## 표준 블록과 Pack의 경계

표준 블록(`motif.agent`)은 **처리 방식**을 담고, Pack(`motif.packs.*`)은 **지식**을 담습니다.

| | 표준 블록 | Pack |
|---|---|---|
| 담는 것 | 처리 엔진, 공통 계약(`motif.agent.contracts`), 확장 지점, 표준의 형식 | 한 언어·국가·도메인·포맷·프로토콜·서비스의 낱말, 코드 목록, 할당표, 법·규정 |
| 예 | `pii.mask`, `date.resolve`, `normalize`, `Money`, `ParsedNumber` | 한국어 수사, 주민등록번호 규칙, 중국어 단위, 공휴일, 세율, XBRL |
| 바뀌는 이유 | 엔진이 개선될 때 | 언어 사용, 법, 기관 자료가 바뀔 때 |

### 어디에 둘지 정하는 순서

위에서부터 처음 "예"가 나오는 곳에 둡니다.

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

### Pack이 표준 블록과 이어지는 방법

- 블록에 인자로 넘깁니다: `pii.mask(ctx, text, patterns=kr.patterns.PATTERNS)`, `date.resolve(ctx, text, today=today, rules=ko.date.resolve)`, `normalize(ctx, text, steps=ko.text.STEPS)`, `provider=`, `prompt=`. 표준 블록의 기본값은 어느 언어·국가에서나 맞는 것만 씁니다.
- 같은 설정을 앱 전체에 쓸 때는 Pack이 `Profile`을 제공하고 앱이 한 번 고릅니다: `App.development(profile=Profile.merge(ko.profile, kr.profile))`. 블록은 `@block(settings=[...])`로 Profile이 채울 인자를 선언하고, 본문에서는 Profile을 읽지 않습니다. 우선순위는 호출 인자, Profile, 블록 기본값 순입니다.
- `ctx`는 권한(principal, 호출 범위, 효과 저널)을 나르므로 블록과 효과에는 명시적으로 넘깁니다. 감사, 추적, Profile 같은 공통 관심사는 `@block` 래퍼가 처리하고, 입력만으로 결과가 정해지는 순수 함수는 `ctx`를 받지 않습니다.
- 자기 도구와 블록을 `<pack>.<주제>.<동사>` 이름으로 등록합니다. 앱은 `app.include(pack)`로 명시한 Pack만 씁니다.
- 하지 않는 것:
  - 표준 블록의 상태를 바꾸거나 몽키패치하기
  - `motif.agent`의 `_`로 시작하는 내부 경로를 import하기
  - 같은 층이나 위층의 Pack을 import하기. 아래층 Pack은 자기 `pyproject.toml`의 의존성에 `motif-pack-<이름>`으로 적었을 때만 import합니다. 같은 층의 여러 Pack이 함께 쓸 것은 계약으로 만들어 표준 블록으로 올립니다.
- 의존은 한 방향입니다. Pack은 표준 블록을 쓰고, 표준 블록은 Pack을 import하지 않습니다.
- 승격과 강등:
  - 두 개 이상의 Pack이 같은 모양의 결과를 주고받아야 하면 그 계약을 표준 블록으로 올립니다. 구현이 비슷할 뿐인 중복은 그대로 둡니다.
  - 표준 블록에 있던 것을 Pack으로 옮기는 일은 메이저 릴리스에서만 합니다.

### 검사

`make lint`가 `scripts/check_boundary.py`를 실행합니다. 이 스크립트는 다음을 확인합니다.

- 표준 블록과 코어 테스트(`tests/`)가 Pack을 import하지 않는지
- Pack과 Pack 테스트가 공개 경로만 쓰고, 아래층이면서 의존성으로 적은 Pack만 import하는지
- `locale` Pack이 금액(`Money`)을 다루지 않는지
- `motif.agent`의 각 부분이 아래층만 import하는지: `contracts`·`core` → `sdk` → `blocks`·`bridge`·`ext` → `devtools`·`recipes` → `app`. 예외는 `ALLOWED_UPWARD`에 사유와 함께 둡니다.
- 표준 블록의 문자열에 한글·한자·가나와 국가 전화 코드(`+82` 등)가 없는지. 독스트링과 주석, 전각·CJK 문장 부호는 검사하지 않습니다.

예외 목록(`ALLOWED`)은 비어 있습니다. 언어나 국가 자료는 예외로 두지 말고 Pack에 두세요. 예외는 언어 자료가 아닌데 검사에 걸리는 경우에만, 사유를 적어 추가합니다. 대상이 사라진 예외는 검사가 실패로 보고합니다.

## Pack의 층과 자리

### 층

Pack은 아래층만 import합니다. 같은 층끼리, 위층은 import하지 않습니다.

| 층 | 그룹 | 담는 것 |
|---|---|---|
| 1 | `language` | 한 언어의 표현: 수사, 날짜 표현, 문자 정규화 |
| 2 | `locale` | 한 나라에서 무언가를 식별하고 표기하는 형식: 식별번호, 전화, 주소, 공휴일 |
| 3 | `format`, `protocol` | 파일과 메시지의 구조 |
| 4 | `integration` | 외부 서비스 연동 |
| 5 | `domain` | 금액, 권리, 의무를 판정하는 업무 규칙 |
| 6 | `governance` | 통제와 규제 |

### 어느 그룹에 둘지

위에서부터 처음 "예"가 나오는 곳에 둡니다.

1. 금액, 비율, 자격, 의무를 계산하거나 판정하나요? → `domain`
2. 한 나라에서 사람·물건·장소·날짜를 식별하거나 표기하는 형식인가요? → 두 도메인 이상에서 쓰거나 도메인 밖에서도 쓰이면 `locale`, 한 도메인 안에서만 의미가 있으면 그 `domain`
3. 파일이나 메시지의 구조인가요? → `format`, `protocol`
4. 외부 서비스 연동인가요? → `integration`
5. 한 언어의 표현인가요? → `language`

### Pack과 식별자의 이름

| 대상 | 규칙 |
|---|---|
| `language` Pack | ISO 639-1 코드(`ko`, `en`)로 짓고 `languages`에 그 코드를 적습니다. |
| `locale` Pack | ISO 3166-1 코드의 소문자(`kr`)로 짓고 `locales`에 대문자 코드를 적습니다. 도구 동사는 `validate`, `detect`, `normalize`, `parse`, `format`, `mask`, `extract`, `match`, `resolve`만 씁니다. |
| 그 밖의 Pack | 포맷, 표준, 서비스, 도메인의 낱말로 짓습니다. 나라 이름을 붙이지 않습니다. |
| 식별자 | ASCII 영어, 세 단어 이하. 공개 이름(`<팩>.<주제>.<동사>`)이 맥락을 주므로 함수 이름에 되풀이하지 않습니다. |
| 원어 용어 | 식별자로 쓰지 않습니다. `locale`, `domain`, `governance` Pack은 `glossary.py`의 `TERMS`에 원어 용어와 식별자를, `AVOID`에 쓰지 않을 낱말과 대신 쓸 식별자를 적습니다. |

## 코드 스타일

### CI가 검사하는 규칙

`make lint`(CI의 `make quality`)가 검사합니다. 어기면 CI가 실패합니다.

| 규칙 | 검사 |
|---|---|
| PEP 8 이름, import 순서, 줄 길이 100, 포맷 | ruff `E`, `N`, `I`, `ruff format` |
| 변경 가능한 기본 인자, 흔한 버그 패턴 금지 | ruff `B` |
| 최신 문법(`X \| None`, PEP 695 제네릭) | ruff `UP` |
| 상대 import 금지 | ruff `TID` (`ban-relative-imports = "all"`) |
| `print` 금지. CLI, 앱 배너, trace, fork 보고, scripts, tests만 예외 | ruff `T20` |
| `except Exception`은 다시 raise하거나 로그를 남기거나, `noqa: BLE001`로 안전한 값으로 바꾸는 경계임을 표시 | ruff `BLE` |
| 타입 검사 | mypy strict |
| 주석 금지. 도구 지시(`type:`, `noqa`, `pragma`, `fmt:`)만 허용. `noqa`에는 `# noqa: CODE -- 사유`로 사유를 붙일 수 있음 | `scripts/check_style.py` |
| docstring은 한 줄. 모델에 가는 도구 설명(`_tools.py`)만 예외 | `scripts/check_style.py` |
| 에러 메시지는 `src/motif`의 모듈 경로(또는 `{MODULE}:`처럼 계산된 경로)로 시작 | `scripts/check_style.py` |
| 팩에서 `float()` 금지 | `scripts/check_style.py` |
| 현재 시각은 clock 모듈에서만 읽음(`datetime.now`, `date.today`, `time.time`) | `scripts/check_style.py` |
| 테스트 파일 이름은 `tests/<영역>/test_<영역>_<주제>.py`, 팩은 `packs/<그룹>/<팩>/tests/test_<팩>_<주제>.py` | `scripts/check_style.py` |
| 팩 폴더의 그룹이 `Pack(group=...)`과 같음 | `scripts/check_naming.py` |
| 공개 이름 문법과 동사, 팩 이름 | `scripts/check_naming.py` |
| 표준 블록과 Pack의 경계, Pack의 층, `motif.agent` 안의 층 | `scripts/check_boundary.py` |
| 팩 소스: 순환 복잡도 10 이하, 인자 6개 이하, 위치 인자 4개 이하(`ctx` 포함), bool은 키워드 전용, ASCII 이름, 쓰이지 않는 `noqa` 금지 | ruff `C90`, `PLR0912`, `PLR0913`, `PLR0917`, `FBT001`, `FBT002`, `PLC2401`, `PLC2403`, `RUF100` |
| 팩 함수의 모양(아래 표) | `scripts/check_shape.py` |
| 팩 식별자는 세 단어 이하, 약어와 용어표가 피하는 낱말 금지. 언어·국가 Pack 이름과 `locale` 동사 | `scripts/check_naming.py` |
| 공개 글(추적 파일, 커밋 메시지, PR 제목과 설명)은 코드가 하는 일만 설명 | `scripts/check_wording.py`, CI `wording` 작업 |
| 공개 이름, 시그니처, 팩 도구 ID, Profile 설정이 바뀌면 스냅샷 갱신 | `tests/project/test_project_public_surface.py` |
| 커버리지 85% 이상 | pytest-cov |

`scripts/check_shape.py`가 팩 소스에서 검사하는 모양입니다. 정당한 예외는 그 줄에 `# noqa: MOTnnn -- 사유`를 붙입니다. 사유 없는 `noqa`는 실패합니다.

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

`scripts/check_style.py`는 CI를 실패시키지 않는 경고(`warn`)도 출력합니다. 팩 모듈이 300줄을 넘을 때, 팩의 `_tools.py`가 150줄을 넘을 때, 팩 안의 한 폴더에 서로 다른 모듈과 폴더가 8개를 넘을 때입니다. 경고가 나오면 주제를 나누거나 영역 폴더로 묶을지 검토합니다.

### 리뷰로 지키는 규칙

기계로 판단하기 어려워 리뷰에서 확인합니다.

리뷰는 아래 다섯 가지를 먼저 봅니다. 나머지 항목은 그 뒤에 봅니다.

1. 모호한 입력은 추측하지 않고 `None`을 돌려주거나 거부하는가
2. 부수 효과(외부 호출, 시각, 난수)는 `ctx`나 clock을 통하는가
3. 금액과 비율은 `Decimal`이고 반올림이 명시되어 있는가
4. 외부 입력에 크기·개수·깊이 상한이 있고 정규식이 선형 시간인가
5. 비밀값이 로그, 감사 기록, 에러, `repr`에 남지 않는가

**설계**
- 모호하면 추측하지 않습니다. `None`을 돌려주거나 거부합니다.
- 확장은 코어를 고치지 않고 정해진 지점으로 합니다: Profile/Setting, Provider, `Pack(extends=)`, `ctx.http`.
- 하나의 모듈과 함수는 한 가지 일을 합니다. 블록은 `block.py`·`service.py`·`verifiers.py`로, 팩은 주제당 파일 하나로 나눕니다. Profile 설정(`Setting`)은 블록의 `service.py`에 둡니다.
- 확장 지점은 작은 Protocol로 정의하고, 블록은 구현이 아니라 Protocol에 의존합니다. 구현은 런타임이 주입합니다.
- 팩 사이의 중복은 허용합니다. 두 팩 이상이 같은 모양의 결과를 주고받아야 하면 계약으로 만들어 코어로 올립니다.
- 함수가 50줄을 넘거나 키워드 인자가 6개를 넘으면 나누거나 설정 객체로 묶을지 검토합니다.

**공개 API**
- 처리 대상은 위치 인자로, 옵션은 키워드 전용 인자(`*` 뒤)로 받습니다.
- 에러 메시지는 `<경로>: <인자>: <문제>` 형식으로 쓰고, 고칠 방법까지 적습니다. 경로는 보통 자기 파일이지만, 사용자가 호출한 공개 API 위치를 가리켜도 됩니다. 다른 오류를 감싸면 안쪽 메시지가 경로째로 이어집니다.
- 공개 이름은 기능이나 동작을 나타내는 단어로 짓습니다. 쓸 수 없는 단어는 `scripts/check_naming.py`가 검사합니다.

**데이터**
- 금액은 `Decimal`로 다루고 float는 받지 않습니다. 반올림 방식과 자릿수는 명시합니다.
- 결과 값은 frozen dataclass(`to_dict` 포함)로, 상수는 읽기 전용(`MappingProxyType`, tuple)으로 둡니다.
- 모듈 전역의 변경 가능한 상태는 두지 않습니다. 프로세스 단위 등록부는 weakref로만 둡니다.
- 입력은 공개 함수 입구에서, 설정값은 만들 때 검사합니다.

**부수 효과와 보안**
- 외부 호출은 `ctx`를 통해서만 합니다. 입력만으로 결과가 정해지는 순수 함수는 `ctx`를 받지 않습니다.
- 팩 코드는 `ctx`의 비공개 속성(`ctx._runtime` 등)에 접근하지 않습니다.
- 외부 입력에는 크기·개수·깊이의 상한을 둡니다. 신뢰할 수 없는 텍스트에 쓰는 정규식은 선형 시간이어야 하고, 긴 입력 테스트를 둡니다.
- 비밀값은 감사 기록, 로그, 에러 메시지, `repr` 어디에도 남기지 않습니다.
- XML은 DOCTYPE·ENTITY를 거부하고, 압축은 풀기 전에 크기를 확인합니다.
- 선택 의존성은 쓰는 함수 안에서 import합니다.

**문서**
- docstring에는 시그니처로 알 수 없는 계약(반올림, `None`의 뜻, 우선순위, 보안 동작)만 적습니다. 사용 예는 `docs/`에 둡니다.
- `_tools.py`의 docstring은 모델이 읽는 도구 설명입니다. 받는 값, 돌려주는 값, 값의 형식을 적습니다.
- 코드와 메시지는 영어로, CHANGELOG와 `*.ko.md`는 한국어로 씁니다.
- 코드, docstring, 문서, 커밋 메시지, PR에 사업이나 상품 정보를 적지 않습니다. 걸러낼 표현은 `scripts/wording.sha256`에 해시로만 둡니다.

**테스트**
- 테스트 함수 이름은 동작을 서술하는 문장으로 씁니다.
- 에러 경로마다 테스트를 둡니다. 팩은 커버리지 100%를 유지합니다.
- 테스트에서 네트워크를 쓰지 않습니다. 외부 연동은 가짜 transport로 시험합니다.
- 기대값은 근사가 아니라 정확한 값으로 적습니다.

### 규정 기반 Pack

법이나 규정의 수치로 계산하는 Pack(세무, 노무, 보상 기준 등)은 아래를 따릅니다. 검사는 처음 규정 기반 Pack을 들일 때 CI에 더합니다.

- 규정 수치와 항목은 `_rules/y<연도>/<주제>.py`에 둡니다. 이 모듈에는 frozen dataclass 인스턴스와 상수만 두고, 함수, 분기, 입출력은 두지 않습니다.
- 규칙 항목은 `id`(ASCII), `term`(원어 용어), `source`(근거 조문), `effective`(적용 기간)를 가집니다.
- 로직 모듈은 규정 수치를 직접 쓰지 않고 규칙 데이터를 읽습니다. 항목별 처리는 분기 대신 규칙 표를 읽는 엔진 하나로 합니다.
- 연도가 바뀌면 연도 폴더를 더합니다. 지난 연도는 오류만 고치고 CHANGELOG에 적습니다.
- 계산 결과는 `applied`(적용한 규칙 id)를 담고, Verifier는 같은 규칙 데이터로 다시 계산합니다.
- 규칙 id마다 테스트가 하나 이상 있고, 기대값은 공식 계산 사례에서 가져옵니다.

## 성장 기준

구조는 커질 때 정한 자리로만 늘어납니다. 한 폴더의 항목은 8개 안팎을 넘기지 않습니다.

| 상황 | 하는 일 |
|---|---|
| 새 팩이 필요함 | `scripts/new_pack.py <이름> --group <그룹>`으로 `packs/<그룹>/<팩>/`에 만듭니다. 그룹은 `language`, `locale`, `domain`, `format`, `protocol`, `integration`, `governance`입니다. |
| 팩 안의 주제가 늘어남 | 주제당 모듈 하나를 둡니다. 모듈이 300줄을 넘으면 주제를 나눕니다. |
| 팩 폴더의 항목이 8개를 넘음 | 영역 폴더로 묶고 import 경로에 드러냅니다(`motif.packs.finance.loan`, `.valuation`). 도구 ID(`<팩>.<주제>.<동사>`)는 바꾸지 않습니다. |
| 팩에 외부 연동이 필요함 | 네트워크 호출은 `integration` 그룹의 팩에만 둡니다. `ctx.http`와 `CredentialTransport`로 호출하고, 실제 서비스 테스트는 별도 CI 작업으로 둡니다. |
| 두 팩이 같은 모양의 결과를 주고받음 | 그 계약을 `motif.agent.contracts`로 올립니다. |
| 팩을 없앰 | 메이저 릴리스에서 extra와 배포본을 함께 내리고 CHANGELOG에 적습니다. |
| 외부 팩 | 이 저장소 밖의 팩은 `motif-agent>=V,<다음 메이저`처럼 범위로 의존합니다. 이름(`<팩>`)과 도구 ID가 설치된 팩과 겹치면 `app.include`가 거부합니다. |

### 새 팩 체크리스트

1. `uv run python scripts/new_pack.py <이름> --group <그룹>`
2. 주제 모듈, `_tools.py`, `profile`을 채우고 `packs/<그룹>/<팩>/tests/`에 테스트를 둡니다(커버리지 100%). `locale`, `domain`, `governance` Pack은 생성된 `glossary.py`에 원어 용어를 적습니다.
3. `MOTIF_UPDATE_PUBLIC_SURFACE=1 uv run pytest tests/project/test_project_public_surface.py`로 스냅샷을 갱신하고, 패키징 테스트의 팩 목록에 추가합니다.
4. `make quality`, `uv run python scripts/test_pack.py <이름>`, `make dist-check`가 통과하는지 확인합니다.
5. 첫 릴리스 전에 PyPI와 TestPyPI에 `motif-pack-<이름>` 프로젝트의 pending trusted publisher(저장소 `motif-agent/motif-agent`, 워크플로 `publish.yml`, 환경 `pypi`/`testpypi`)를 등록합니다.
6. `docs/packs.md`, `docs/packs.ko.md`, CHANGELOG에 설치와 사용 예를 적습니다.

## 이름

공개 이름 규칙은 `motif.agent.sdk.naming`과 `scripts/check_naming.py`를 따릅니다. 이름의 각 부분은 밑줄 없는 소문자와 숫자로 쓰고, 동작은 `VERBS`에 있는 동사로 씁니다.

표준 블록은 경로가 하나입니다. `<주제>.<동사>` 블록은 `motif.agent.blocks.<주제>` 패키지에 두고 함수 이름을 동사로 씁니다(`pii.mask`는 `blocks/pii/block.py`의 `mask`). 한 단어 블록은 같은 이름의 패키지에 둡니다(`classify`). 한 주제에 블록이 여럿이면 같은 패키지의 `block.py`에 나란히 둡니다(`sql.generate`, `sql.query`). `@block(role=...)`은 이 공개 이름이고, 표준 블록 목록은 `motif.agent.blocks.catalog`가 가집니다.
