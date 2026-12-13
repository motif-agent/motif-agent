# 0005. PII 탐지에 Presidio를 쓸지

- 상태: 보류 (평가만 기록. 도입은 따로 결정)
- 날짜: 2026-12-13

## Problem

표준 블록 `pii.detect`·`pii.mask`(`blocks/pii/`)는 정규식 패턴과 Luhn 검사로 찾습니다. 이름, 주소처럼 패턴으로 잡히지 않는 개인정보는 찾지 못합니다.

## Existing Solutions

- presidio-analyzer 2.2(MIT): 정규식, 체크섬, NER 모델로 찾습니다. 필수 의존성은 spaCy, numpy, pydantic, phonenumbers, regex, pyyaml, click이고, 쓰려면 spaCy 언어 모델(영어 대형 모델은 수백 MB)을 따로 받아야 합니다.

## Why Insufficient

- 코어의 필수 의존성(`motif-viewer` 하나)이나 표준 블록의 기본 동작으로 두기에는 의존성과 모델 크기가 너무 큽니다.
- 기본 인식기는 영어 위주입니다. 한국어 이름·주민등록번호 같은 항목은 인식기를 더 써야 합니다.
- 모델이 내놓는 결과는 실행마다 같다는 보장이 없어, 감사 기록과 재현을 전제로 한 블록 계약에 맞추려면 모델과 버전을 고정해야 합니다.

## Decision

표준 블록은 지금처럼 패턴으로 찾습니다. 모델 기반 탐지가 필요해지면 `pii` 블록에 탐지기를 바꿔 끼우는 자리(Protocol)를 먼저 만들고, Presidio는 선택 extra의 구현 하나로 둡니다. 지금은 그런 자리가 없고, 요구도 없어 만들지 않습니다.

## Complexity Cost

도입하면 extra 하나, 탐지기 Protocol, 모델 버전 고정과 그 테스트가 늘어납니다. 도입하지 않는 지금은 비용이 없습니다.

## Verification

도입한다면 지금 패턴 탐지기가 찾는 항목을 Presidio 구현도 모두 찾는지 같은 입력으로 비교하고, 모델 버전을 바꿀 때마다 같은 비교를 돌립니다.

## Removal Criteria

이름·주소 같은 비정형 개인정보 탐지를 요구하는 사용 사례가 생기면 이 결정을 다시 엽니다.
