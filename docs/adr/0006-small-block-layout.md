# 0006. 작은 표준 블록의 파일 구조

- 상태: 보류 (공개 API를 정리할 때 함께 결정)
- 날짜: 2026-12-13

## Problem

표준 블록은 주제마다 `__init__.py`·`block.py`·`service.py`로 나눕니다(CONTRIBUTING.ko.md 1.4절). `template`(41줄), `clarify`(62줄), `ranking`(73줄), `normalize`(88줄)는 세 파일을 합쳐도 100줄이 안 되어, 파일을 나눈 덕을 보지 못합니다.

## Existing Solutions

- 지금 구조를 유지합니다.
- 작은 주제는 `blocks/<주제>.py` 모듈 하나로 둡니다. 큰 주제만 패키지로 둡니다.

## Why Insufficient

모듈 하나로 합치면 공개 import 경로는 그대로(`motif.agent.blocks.template`)지만, 테스트와 사용자가 쓰는 `blocks.template.service`·`blocks.ranking.service` 같은 경로가 사라집니다(`tests/blocks/test_blocks_template.py`, `test_blocks_ranking.py`가 씀). 공개 API 스냅샷(`tests/project/public_surface.json`)도 바뀝니다. 이 경로를 공개로 볼지 먼저 정해야 합니다.

## Decision

지금은 바꾸지 않습니다. 공개 API를 정리할 때 `service` 모듈을 공개 경로로 볼지 함께 정하고, 비공개로 보면 300줄 아래의 주제는 모듈 하나로 합칩니다.

## Complexity Cost

지금 구조는 주제마다 파일 두 개를 더 둡니다. 바꾸면 블록 배치 규칙에 크기에 따른 예외가 하나 늘어납니다.

## Verification

바꿀 때는 `tests/project/public_surface.json`과 `check_boundary`로 공개 경로와 층이 그대로인지 확인합니다.

## Removal Criteria

공개 API 정리 작업에서 이 기록을 결정으로 바꿉니다.
