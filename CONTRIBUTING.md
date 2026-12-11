# 기여 안내

PR을 열기 전에 `make quality`를 실행합니다. 팩을 바꿨다면 `uv run python scripts/test_pack.py <팩>`도, 배포 설정을 바꿨다면 `make dist-check`도 실행합니다.

검사할 수 있는 규칙은 모두 `make quality`(ruff, mypy, `scripts/check_*.py`, `tests/project/`)와 CI가 검사하고, 실패 메시지가 고칠 방법을 알려 줍니다. 이 문서는 검사가 판단할 수 없는 것만 적습니다.

## 리뷰가 먼저 보는 것

1. 모호한 입력은 추측하지 않고 `None`을 돌려주거나 거부하는가
2. 부수 효과(외부 호출, 시각, 난수)는 `ctx`나 clock을 통하는가
3. 금액과 비율은 `Decimal`이고 반올림이 명시되어 있는가
4. 외부 입력에 크기·개수·깊이 상한이 있고 정규식이 선형 시간인가
5. 비밀값이 로그, 감사 기록, 에러, `repr`에 남지 않는가

## 어디에 두나

표준 블록(`motif.agent`)은 처리 방식을, Pack(`motif.packs.*`)은 지식을 담습니다. 위에서부터 처음 "예"가 나오는 곳에 둡니다.

1. 한 언어·국가·도메인·포맷·서비스를 알아야만 동작하나? → Pack
2. 법이나 기관이 정하고 바뀔 수 있는 자료(공휴일, 검증 숫자 규칙, 세율, 코드표)가 필요한가? → Pack
3. 여러 Pack이 같은 모양의 결과를 내나? → 그 계약만 `motif.agent.contracts`에, 구현은 각 Pack에
4. 국제 표준인가? → 계약이 필요로 하는 **형식**(ISO 4217 세 글자, E.164의 `+`와 숫자)만 표준 블록에, 코드 목록·할당표·환산표는 Pack에
5. 모델 프롬프트는 언어 규칙이 아닙니다. 표준 블록에 영어 기본값을 두고 다른 언어는 `prompt=`로 넘깁니다.

Pack 그룹도 위에서부터 고릅니다: 조직이 규제기관·내부 통제에 지는 의무 판정 → `governance`, 거래 당사자의 금액·권리·의무 → `domain`, 외부 서비스 호출 → `integration`, 한 나라의 식별·표기 형식(두 도메인 이상에서 쓰임) → `locale`, 파일 구조 → `format`, 시스템 간 메시지 → `protocol`, 한 언어의 표현 → `language`.

- 구현이 비슷할 뿐인 중복은 그대로 둡니다. 두 Pack이 같은 모양의 결과를 주고받아야 할 때만 계약을 표준 블록으로 올립니다. 표준 블록에서 Pack으로 내리는 일은 메이저 릴리스에서만 합니다.
- 팩 이름에 나라 이름을 붙이지 않습니다.
- 밖으로 나가는 호출: motif가 프롬프트를 정하는 모델 호출은 `ctx.model`과 `ModelProvider`, 벤더 SDK가 루프를 만드는 호출은 `bridge/`, 모델이 아닌 서비스는 `bridge.http.client(ctx, provider)`입니다. 도구 연동(MCP, LangChain)은 `tool_call`입니다.

## 판단이 필요한 규칙

- **모호한 입력**: 팩 함수는 동사마다 이렇게 답합니다.

  | 동사 | 읽을 수 없거나 모호한 입력 |
  |---|---|
  | `parse`, `normalize`, `calculate` | `ValueError` |
  | `extract`, `detect` | 건너뛰고 찾은 것만 튜플로 |
  | `resolve` | `None` |
  | `validate` | `Validation(valid=False, reason=...)` |
  | 값이 없을 수 있는 응답 필드 | `None`(0이나 빈 문자열로 바꾸지 않음) |

- **예외 고르기**: 인자·설정 오류는 `ValueError`(팩은 타입이 틀린 입력도 `ValueError`), `sdk`와 그 위층의 실행 오류는 `SdkError` 하위 클래스, 모델·Provider 응답이 계약에 맞지 않으면 `<명사>Invalid(BlockInvalid)`, 팩의 외부 서비스 응답 오류는 팩의 `ResponseError`입니다. 보안 거부의 메시지와 `.reason`은 snake_case 사유 코드입니다. 이름은 일어난 일로 짓습니다(`Invalid`, `Refused`, `Denied`, `Failed`, `Unavailable`, `Corrupt`, `Exceeded`). 메시지에는 고칠 방법까지 적습니다.
- **금액**: 반올림 방식과 자릿수를 명시합니다. 법·규정·표준이 정한 방식이 있으면 근거와 함께 규칙 데이터나 상수에 두고, 없을 때만 `ROUND_HALF_UP`을 씁니다. `-0`은 돌려주지 않습니다. 계산은 정밀도를 정한 `localcontext` 안에서 합니다.
- **입력 한도**: 언어·지역 팩은 `_shared/limits.py`를 씁니다. 값 하나를 읽는 함수(`parse`, `resolve`, `validate`)는 `value_text`, 긴 텍스트를 훑는 함수(`extract`, `detect`)는 `running_text`입니다. 신뢰할 수 없는 텍스트에 쓰는 정규식은 선형 시간이어야 하고, `_shared/tests/scaling.py`로 입력을 키웠을 때의 증가율을 재는 테스트를 둡니다. 전각 숫자는 공개 함수 입구에서 `_shared.digits.ascii_digits`로 접습니다(NFKC는 쓰지 않음). XML은 DOCTYPE·ENTITY를 거부하고, 압축은 풀기 전에 개수·크기와 `..` 경로를 확인합니다.
- **비밀값**: `field(repr=False)`나 `<hidden>`을 내는 `__repr__`으로 감춥니다. 안쪽 오류에 비밀이 있으면 `raise ... from None`입니다.
- **타입**: 값의 종류가 정해져 있으면 `StrEnum`이나 `Literal`로 씁니다. 모든 값을 다뤄야 하는 분기는 `is`로 비교하고 끝에 `assert_never`를 둡니다. 결과 값은 frozen dataclass이고 JSON은 `core/values.json_value` 하나로 만듭니다(필드를 그대로 옮기는 `to_dict()`는 두지 않음).
- **`ctx`**: 권한을 나르므로 블록과 효과에는 명시적으로 넘깁니다. 입력만으로 결과가 정해지는 순수 함수는 받지 않습니다. 블로킹 I/O는 `asyncio.to_thread`로 이벤트 루프 밖에서 합니다.
- **확장**: 코어를 고치지 않고 Profile/Setting, Provider, `Pack(extends=)`, `bridge.http.client`로 합니다. 블록 본문은 Profile을 읽지 않고 `@block(settings=[...])`로 받습니다.
- **선택 의존성**: 모듈 맨 위에서 `try: import ... except ImportError`로 불러오고, 없으면 `INSTALL_HINT`(`pip install 'motif-agent[<extra>]'`)를 붙여 다시 냅니다. 팩의 서드파티 의존성은 루트 `pyproject.toml`의 팩 이름 extra와 `all`에 적습니다.
- **규정 기반 Pack**(`_rules/`): 기대값은 공식 계산 사례에서 가져오고, 결과에 적용한 규칙 id(`applied`)를 담습니다. 지난 연도는 오류만 고치고 CHANGELOG에 적습니다.
- **`# Why:` 주석**: 코드만 읽어서는 틀리게 이해하기 쉬운 이유(안전 논증, 불변식, 의도한 특이점)만 한두 줄로 적습니다. 코드를 다시 말하는 주석은 지웁니다.
  - 좋은 예: `# Why: DISPATCHED is durable before the call leaves, so a crash at any later point recovers as UNKNOWN (maybe executed)`
  - 나쁜 예: `# Why: record DISPATCHED, then dispatch`
- **docstring**은 시그니처로 알 수 없는 계약(반올림, `None`의 뜻, 우선순위, 보안 동작)만 적습니다. `_tools.py`의 docstring은 모델이 읽는 도구 설명이라 받는 값, 돌려주는 값, 형식을 적습니다.

## 테스트

- 함수 이름은 동작을 서술하는 문장으로 씁니다. 에러 경로마다 테스트를 둡니다.
- 네트워크를 쓰지 않습니다. 외부 연동은 가짜 transport로 시험하고, 실제 서비스는 환경 변수가 있을 때만 별도 CI 작업에서 돌립니다.
- 여러 파일이 쓰는 가짜 객체는 `tests/*_fakes.py`, 실행 도구는 `tests/*_support.py`, 여러 구현의 공통 계약은 `tests/*_contract.py`에 둡니다.
- 사람이 읽는 출력은 `tests/golden.py`의 `assert_golden`으로 비교하고 `MOTIF_UPDATE_GOLDEN=1`로 갱신한 뒤 diff를 봅니다. 공개 API가 바뀌면 `MOTIF_UPDATE_PUBLIC_SURFACE=1 uv run pytest tests/project/test_project_public_surface.py`로 스냅샷을 갱신합니다.

## 문서

- 코드와 메시지는 영어로, CHANGELOG와 `*.ko.md`는 한국어로 씁니다. 영어와 한국어 문서는 같은 코드를 씁니다.
- 동작이 바뀌면 CHANGELOG의 `Unreleased`에 적고, 호환되지 않는 변경은 따로 표시합니다.
- 팩의 공개 기능을 더하면 `docs/packs.md`와 `docs/packs.ko.md`에 사용 예를 적습니다.
- 공개 API가 바뀌면 `guide/content/{en,ko}`도 고치고 `python3 guide/generator/build.py`로 다시 만듭니다.
- 새 팩은 `uv run python scripts/new_pack.py <이름> --group <그룹>`으로 만듭니다.
