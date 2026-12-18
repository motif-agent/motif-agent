# 0003. 코어와 모든 팩을 배포본 하나로 냄

- 상태: 대체됨(0009)
- 날짜: 2026-12-13 (0.4.0에서 내린 결정을 소급해 적음)

## Problem

0.3까지 팩은 `motif-pack-*` 배포본으로 따로 냈습니다. 팩을 더할 때마다 PyPI 프로젝트와 신뢰할 수 있는 배포 설정이 필요했고, 코어와 팩의 버전 조합을 맞춰야 했습니다.

## Existing Solutions

- 팩마다 배포본: 지금까지의 방식. 팩을 따로 고치고 낼 수 있습니다.
- 팩 묶음 배포본 하나(`motif-packs`)와 코어 배포본: 배포본이 둘입니다.
- 코어 배포본 하나에 모든 팩과 팩별 extra: 0.4의 방식.

## Why Insufficient

- 팩마다 배포본은 21개 팩의 릴리스와 버전 범위를 따로 관리해야 하고, 공용 코드(`packs/_shared`)를 팩마다 복사해 담아야 했습니다.
- 묶음 배포본은 팩 쪽의 배포 검사와 릴리스 절차를 한 벌 더 둡니다. 팩이 저장소 밖으로 나가기 전에는 얻는 것이 적습니다.

## Decision

`motif-agent` wheel 하나에 코어와 모든 팩, `motif.packs._shared`를 담고, 팩은 `motif.packs` entry point로 찾습니다. 팩 이름의 extra는 그 팩이 쓰는 서드파티 의존성만 설치합니다(`pdf`는 `pypdf[crypto]`, 통합 팩은 `httpx2`, 나머지는 없음). 팩 폴더의 `pyproject.toml`은 저장소 도구용 설정만 가집니다.

## Complexity Cost

- 팩이 늘면 wheel이 커집니다(팩 코드는 표준 라이브러리만 쓰는 것이 대부분이라 작음).
- 팩의 결함을 고쳐도 `motif-agent` 전체를 다시 냅니다.
- `scripts/test_pack.py`가 팩마다 그 extra만 설치한 환경에서 테스트, 다른 팩 의존성의 부재, 라이선스를 확인해야 합니다.

## Verification

- `make dist-check`(`scripts/check_dist.py`)가 wheel에 코어와 21개 팩이 있는지 보고, 코어만, `[pdf]`, `[all]`, 모든 extra로 설치해 모든 모듈이 import되는지 확인합니다.
- `scripts/test_pack.py`가 팩마다 격리된 환경에서 커버리지 100%를 확인합니다.
- 코어는 팩을 import하지 않고(`check_boundary`), `packs/`나 `src/`를 떼어 낸 사본에서도 검사와 테스트가 돕니다.

## Removal Criteria

- 팩을 다른 저장소로 옮기거나 코어와 다른 주기로 내야 하면 팩 배포본(`motif-packs` 또는 팩별)으로 나눕니다. 코어는 이미 팩 없이 검사와 테스트가 돌도록 나뉘어 있어, 남은 일은 배포 검사(`check_dist.py`, `test_project_packaging.py`)를 배포본별로 바꾸는 것입니다.
- 한 팩의 의존성이 다른 팩과 충돌해 `[all]`을 설치할 수 없게 되면 그 팩을 따로 냅니다.
