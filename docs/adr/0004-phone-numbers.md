# 0004. 국가 팩의 전화번호를 phonenumbers로 옮길지

- 상태: 보류 (평가만 기록. 도입은 따로 결정)
- 날짜: 2026-12-13

## Problem

`kr`·`us`·`cn`·`jp` 팩은 전화번호를 각자 번호 계획 표로 검증합니다(`phone.py`, 합계 약 380줄). 공개 함수가 팩마다 다릅니다. `kr`은 `validate`·`normalize`, `us`·`cn`은 `validate`·`parse`·`format(international=...)`, `jp`는 `validate`·`parse`·`format`(국제 형식 없음)입니다. 나라를 더할 때마다 표를 새로 씁니다.

## Existing Solutions

- phonenumbers 9.0(Apache-2.0, 순수 파이썬, 의존성 없음, wheel 2.6 MB): Google libphonenumber의 메타데이터로 모든 나라의 검증·형식화를 합니다.
- phonenumberslite(같은 라이선스, wheel 0.5 MB): 지역·통신사 이름 데이터를 뺀 판입니다. 검증과 형식화는 같습니다.

## Why Insufficient

그대로 바꾸면 결과가 달라집니다. 나라마다 임의 번호 3,000개(그 나라 접두사에 6–10자리)를 두 쪽으로 검증하면 일치율은 KR 90.5%, US 95.3%, CN 91.5%, JP 97.1%입니다(phonenumberslite 9.0.45).

- 팩만 받음: US `555-xxxx`(가상 번호), KR `060` 11자리, CN `168` 휴대전화 대역, JP `090` 다음 `0`.
- 라이브러리만 받음: KR `15xx`·`16xx`·`18xx` 대표번호 10자리, US `N11` 교환국, CN `400` 번호.

어느 쪽이 맞는지는 번호 계획 문서로 하나씩 정해야 합니다. 라이브러리 메타데이터는 매달 바뀌어, 결과가 라이브러리 버전에 묶입니다.

## Decision

지금은 옮기지 않습니다. 옮긴다면 이 순서로 합니다.

1. 네 팩의 공개 함수를 `validate`·`parse`·`format(international=...)`로 맞춥니다. 이것만으로도 반환 형식 문제가 풀리고, 라이브러리와 상관없이 할 수 있습니다.
2. phonenumberslite와 비교하는 차등 테스트를 dev 그룹에 둡니다. 차이마다 번호 계획 문서를 근거로 어느 쪽을 따를지 정해 테스트에 적습니다.
3. 의도한 차이가 적고 표 코드가 줄어드는 나라만 팩 extra에 `phonenumberslite`를 넣어 옮깁니다.

## Complexity Cost

옮기면 국가 팩 하나마다 약 100줄이 줄고, 메타데이터 갱신을 따라 라이브러리 버전을 올려야 합니다. 의도한 차이(가상 번호 거부 등)는 라이브러리 결과 위에 따로 둡니다.

## Verification

위 2단계의 차등 테스트입니다. 평가에 쓴 비교는 접두사와 길이를 무작위로 고른 번호를 두 쪽의 `validate`와 `is_valid_number`에 넣어 결과를 셉니다.

## Removal Criteria

국가 팩이 여섯 개를 넘거나, 한 나라의 번호 계획 변경을 따라가지 못한 결함이 나오면 이 결정을 다시 엽니다.
