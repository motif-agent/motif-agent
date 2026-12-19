# 0009. 코어 `tystio-agent`와 팩 묶음 `tystio-packs` 두 배포본으로 냄

- 상태: 채택
- 날짜: 2026-12-18

## Problem

0.4.0 초안은 코어와 21개 팩을 `tystio-agent` wheel 하나에 담았습니다. 그래서 코어만 설치할 수 없고, 코어가 팩 없이 동작한다는 사실을 배포본으로는 확인할 수 없었습니다. 0.4.0 재설계는 코어가 팩 없이 설치되고 시험되는 것을 완료 기준으로 둡니다.

## Existing Solutions

- 코어 배포본 하나에 모든 팩(0.4.0 초안): 코어만 설치할 수 없습니다.
- 팩마다 배포본(0.3의 `motif-pack-*`): 팩을 따로 낼 수 있지만, PyPI 프로젝트와 신뢰할 수 있는 배포 설정이 21개 필요하고 공용 코드(`tystio.packs._shared`)를 어디에 둘지 다시 정해야 합니다.
- 코어 배포본과 팩 묶음 배포본 하나(`tystio-packs`).

## Why Insufficient

- 하나로 묶으면 코어와 팩의 경계가 배포 단계에서 보이지 않습니다. 코어만 쓰는 사용자도 팩 코드를 설치합니다.
- 팩마다 배포본은 지금 저장소 하나, 릴리스 주기 하나에서 얻는 것보다 관리 비용이 큽니다.

## Decision

- 루트 `pyproject.toml`은 코어 `tystio-agent`만 빌드합니다. 팩 entry point를 두지 않습니다.
- `packs/pyproject.toml`은 `tystio-packs`를 빌드합니다. 모든 팩과 `tystio.packs._shared`를 담고, 팩마다 `tystio.packs` entry point와 팩 이름의 extra(그 팩의 서드파티 의존성)를 둡니다. `tystio-agent==<버전>`을 요구합니다.
- 코어는 팩마다 `<팩> = ["tystio-packs[<팩>]==<버전>"]` extra와 `all = ["tystio-packs[all]==<버전>"]`을 둡니다. 사용자는 0.4.0 이전과 같이 `pip install 'tystio-agent[ko,pdf]'`로 설치하고, 팩의 설치 안내도 그대로 씁니다.
- 두 배포본은 같은 버전으로 함께 냅니다. `scripts/set_version.py`가 두 버전과 서로를 고정한 요구사항을 함께 바꿉니다.
- 저장소는 uv 작업 공간입니다(`members = ["packs"]`). 개발 환경은 `tystio-packs[all]`을 편집 설치합니다.

## Complexity Cost

- PyPI와 TestPyPI에 `tystio-packs` 프로젝트와 신뢰할 수 있는 배포 설정이 하나 더 필요합니다.
- 배포 검사(`check_dist.py`)와 배포 작업(`publish.yml`)이 네 파일(두 wheel, 두 sdist)을 다룹니다.
- `packs/LICENSE`는 루트 `LICENSE`의 사본입니다(PEP 639는 프로젝트 밖 경로를 허용하지 않음). 시험이 두 파일이 같은지 확인합니다.
- 버전을 정확히 고정하므로 팩만 고쳐도 두 배포본을 함께 냅니다.

## Verification

- `make dist-check`가 코어 wheel에 `tystio/agent/`만, `tystio-packs` wheel에 21개 팩과 공용 코드만 있는지 보고, 코어 wheel만 설치한 환경에 팩이 하나도 없는지, `dist/`에서만 `core[pdf]`·`core[all]`을 설치하면 모든 팩이 `tystio-packs`에서 나오는지 확인합니다(`DST106`–`DST113`).
- CI `core-alone`이 `tystio-packs`를 뺀 환경에서 코어 테스트를 돌립니다.
- `scripts/test_pack.py`가 팩마다 코어 wheel과 `tystio-packs[<팩>]`만 설치한 환경에서 격리와 커버리지 100%를 확인합니다.
- `check_boundary`가 코어가 팩을 import하지 않는지, 팩이 코어의 공개·확장 모듈만 쓰는지 봅니다.

## Removal Criteria

- 팩을 다른 저장소로 옮기거나 팩마다 다른 주기로 내야 하면 팩별 배포본으로 나눕니다. 그때 공용 코드는 별도 배포본이 되거나 표준 블록으로 올라갑니다.
- 한 팩의 의존성이 다른 팩과 충돌해 `tystio-packs[all]`을 설치할 수 없게 되면 그 팩을 따로 냅니다.
