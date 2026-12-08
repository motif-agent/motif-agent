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

- 블록에 인자로 넘깁니다: `pii.mask(ctx, text, patterns=kr.patterns.PATTERNS)`, `date.resolve(ctx, text, today=today, rules=ko.date.resolve)`, `provider=`, `prompt=`.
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

Pack 이전부터 표준 블록에 있던 언어 자료는 `ALLOWED`에 사유와 함께 올라 있습니다. 공개 위치가 따로 있는 항목은 그 위치와 옮길 릴리스도 함께 적혀 있습니다.

| 파일 | 사유 | 공개 위치 | 기한 |
|---|---|---|---|
| `blocks/resolve_date/service.py` | 한국어 날짜 규칙(이전 기본값) | `motif.packs.ko.date` | 1.0 |
| `blocks/mask_pii/service.py` | 한국 전화·주민등록번호 패턴(이전 기본값) | `motif.packs.kr.patterns` | 1.0 |
| `blocks/normalize/service.py` | NFKC가 바꾸지 않도록 둔 호환 자모의 Unicode 범위 | 없음 | 없음 |

새 예외는 사유가 분명할 때만 추가합니다. 옮길 수 있는 자료라면 Pack에 두세요.

## 이름

공개 이름 규칙은 `motif.agent.sdk.naming`과 `scripts/check_naming.py`를 따릅니다. 이름의 각 부분은 밑줄 없는 소문자와 숫자로 쓰고, 동작은 `VERBS`에 있는 동사로 씁니다.
