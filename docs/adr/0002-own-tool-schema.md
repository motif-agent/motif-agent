# 0002. 도구 인자 스키마와 변환을 직접 만듦

- 상태: 채택
- 날짜: 2026-12-13 (소급해 적음)

## Problem

도구와 에이전트의 파이썬 시그니처에서 모델에게 보낼 JSON Schema를 만들고, 모델이 만든 JSON 인자를 그 타입으로 바꿔야 합니다. 코어의 필수 의존성은 `tystio-viewer` 하나이고, 금액은 `Decimal`로 정확히 받아야 합니다.

## Existing Solutions

- Pydantic v2(MIT): `TypeAdapter`로 스키마와 검증을 함께 제공합니다. pydantic-core(Rust 확장)를 함께 설치합니다.
- msgspec(BSD), cattrs(MIT): 변환은 하지만 JSON Schema 생성은 일부만 지원합니다.

## Why Insufficient

- Pydantic을 코어 필수 의존성으로 두면 바이너리 의존성이 하나 늘고, Pydantic 메이저 버전에 코어가 묶입니다. 사용자 앱이 다른 Pydantic 버전을 쓸 때 충돌합니다.
- 도구 인자에는 Pydantic과 다른 규칙이 필요합니다: 금액이 부동소수점을 거치지 않도록 `Decimal`을 문자열로만 받고, JSON 모양이 하나로 정해지지 않는 타입(`set`, `datetime`, `bytes`, 길이 고정 `tuple`)은 거부하고, 데이터클래스는 모르는 필드를 거부하고, `Literal[1]`에 `true`를 받지 않습니다. Pydantic으로도 설정할 수 있지만 타입마다 설정이 필요합니다.

## Decision

`src/tystio/agent/sdk/schema.py`(약 270줄)가 지원하는 타입(`bool`, `int`, `float`, `str`, `date`, `Decimal`, `Literal`, `Enum`, `list`, `tuple[X, ...]`, `dict[str, X]`, 유니온, 데이터클래스)만 스키마와 변환기로 컴파일합니다. 그 밖의 타입은 `TypeError`입니다. 유니온은 맞는 첫 타입을 고릅니다.

## Complexity Cost

모듈 하나와 그 테스트를 유지합니다. JSON Schema나 모델 제공자의 도구 스키마 규칙이 바뀌면 따라갑니다. 지원 타입을 늘릴 때마다 스키마와 변환을 함께 고칩니다.

## Verification

`tests/sdk/test_sdk_schema_against_pydantic.py`가 임의로 만든 중첩 타입에 대해 스키마가 Pydantic `TypeAdapter`의 JSON Schema와 같은 뜻인지(유니온을 펼친 같은 표기로 비교), 값 변환이 Pydantic strict JSON 모드와 같은지 확인합니다. 위의 의도한 차이는 각각 테스트로 둡니다.

## Removal Criteria

- 지원 타입 목록이 Pydantic이 하는 일의 대부분으로 커지면 Pydantic을 선택 의존성으로 두고 옮깁니다.
- 코어가 Pydantic을 다른 이유로 필수 의존성으로 들이게 되면 이 모듈을 Pydantic 설정으로 바꿉니다.
