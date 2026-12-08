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
  - 다른 Pack을 import하기. 여러 Pack이 함께 쓸 것은 계약으로 만들어 표준 블록으로 올립니다.
- 의존은 한 방향입니다. Pack은 표준 블록을 쓰고, 표준 블록은 Pack을 import하지 않습니다.
- 승격과 강등:
  - 세 개 이상의 Pack이 같은 모양을 필요로 하면 그 계약을 표준 블록으로 올립니다.
  - 표준 블록에 있던 것을 Pack으로 옮기는 일은 메이저 릴리스에서만 합니다.

### 검사

`make lint`가 `scripts/check_boundary.py`를 실행합니다. 이 스크립트는 다음을 확인합니다.

- 표준 블록이 Pack을 import하지 않는지
- Pack이 공개 경로만 쓰고 다른 Pack을 import하지 않는지
- 표준 블록의 문자열에 한글·한자·가나와 국가 전화 코드(`+82` 등)가 없는지. 독스트링과 주석, 전각·CJK 문장 부호는 검사하지 않습니다.

예외 목록(`ALLOWED`)은 비어 있습니다. 언어나 국가 자료는 예외로 두지 말고 Pack에 두세요. 예외는 언어 자료가 아닌데 검사에 걸리는 경우에만, 사유를 적어 추가합니다. 대상이 사라진 예외는 검사가 실패로 보고합니다.

## 기본 Pack과 확장 Pack

같은 이름의 Pack을 두 배포로 나눌 수 있습니다. 기본 Pack은 이 저장소(`motif.packs.<이름>`)에 두고, 확장 Pack은 별도 배포(예: `motif.vault.<이름>`)에 둡니다.

```python
# 별도 배포의 확장 Pack
from motif.agent import Pack
from motif.packs.finance import pack as base

pack = Pack(
    "finance", group="domain", distribution="private", license="LicenseRef-...", extends=base
)

@pack.tool(name="portfolio.optimize")   # 기본 Pack에 없는 도구만 더함
async def optimize(...): ...
```

- `extends=`로 만든 확장 Pack은 기본 Pack의 도구·블록·검증기·에이전트를 모두 가진 채로 시작하고, 자기 것을 더합니다.
- 이름과 group은 기본 Pack과 같아야 합니다. 그래야 두 Pack에 공통인 도구의 정식 ID(`finance.npv.calculate`)가 같고, 앱이 둘 사이를 옮겨도 레시피, 정책, 감사 기록이 바뀌지 않습니다.
- 앱은 둘 중 하나만 `app.include`합니다. 같은 이름의 Pack을 둘 다 넣으면 거부됩니다.
- 확장 Pack은 기본 Pack의 도구를 다시 등록할 수 없습니다. 같은 정식 ID는 같은 동작이어야 재실행과 감사가 일관되기 때문입니다. 더 나은 구현은 새 이름으로 더합니다.
- 확장 Pack은 자기가 확장하는 기본 Pack만 import할 수 있습니다. 다른 Pack은 import하지 않는다는 규칙의 유일한 예외입니다.
- 기본 Pack은 그것만으로 완결되어야 합니다. 확장 Pack이 있어야 동작하는 자리를 남기지 않습니다.
- 확장 Pack의 Profile은 기본 Pack의 Profile과 합치지 않고, 필요한 설정을 모두 담은 자기 Profile을 따로 둡니다(`Profile.merge`는 같은 설정이 두 번 나오면 거부합니다).
- 두 배포 모두 entry point 그룹 `motif.packs`에 같은 이름으로 등록합니다. `motif-agent pack list`는 둘을 배포 이름과 함께 보여 줍니다.
- 공개 이름에는 등급을 나타내는 말(`pro`, `premium`, `enterprise` 등)을 쓰지 않습니다. 이름 검사가 거부합니다. 구분은 `distribution`과 `license`, 그리고 배포 위치로 합니다.

## 이름

공개 이름 규칙은 `motif.agent.sdk.naming`과 `scripts/check_naming.py`를 따릅니다. 이름의 각 부분은 밑줄 없는 소문자와 숫자로 쓰고, 동작은 `VERBS`에 있는 동사로 씁니다.
