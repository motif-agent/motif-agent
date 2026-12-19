# 0001. OOXML을 직접 만든 한도 있는 리더로 읽음

- 상태: 채택
- 날짜: 2026-12-13 (0.4.0에서 내린 결정을 소급해 적음)

## Problem

`xlsx`·`docx`·`pptx` 팩은 에이전트가 받은 파일, 곧 신뢰할 수 없는 입력에서 시트의 셀 값, 문단과 표, 슬라이드의 제목·텍스트·메모를 꺼냅니다. 압축 폭탄, 항목 수 폭증, 깊은 중첩, 외부 엔티티 같은 입력에 한도를 지키며 실패해야 하고(CONTRIBUTING.ko.md 7절), 필요한 것은 읽기 기능의 일부입니다.

## Existing Solutions

- openpyxl(MIT): xlsx 읽기·쓰기. 순수 파이썬이며 et_xmlfile을 씁니다.
- python-docx(MIT), python-pptx(MIT): lxml을 쓰고, python-pptx는 Pillow와 XlsxWriter도 끌어옵니다.
- defusedxml(PSF): 표준 라이브러리 XML 파서의 엔티티 공격을 막습니다.

## Why Insufficient

- openpyxl 문서는 defusedxml 없이는 XML 공격을 막지 못한다고 적습니다. 세 라이브러리 모두 ZIP 항목 수, 압축 해제 크기, 요소 수, 깊이에 한도를 두는 설정이 없어, 라이브러리를 써도 그 앞에 한도 검사 코드를 따로 두어야 합니다.
- python-docx·python-pptx는 lxml(C 확장)과 Pillow를 끌어와, 팩 extra가 표준 라이브러리만 쓰는 지금보다 설치 크기와 취약점 표면이 커집니다.
- 쓰기·서식·차트 같은 넓은 기능은 쓰지 않습니다.

## Decision

`packs/_shared/src/tystio/packs/_shared/archive.py`에 ZIP·XML 리더를 한 벌 두고 `hwpx`와 세 OOXML 팩이 함께 씁니다. 한도는 파일 32 MiB, 항목 4,096개, 항목 하나 16 MiB, 압축 해제 합계 64 MiB, 요소 500,000개, 깊이 256, 속성 1,000,000개이고, DOCTYPE은 거부합니다. 팩은 본문과 표를 읽는 데 필요한 부분만 구현합니다.

## Complexity Cost

공용 리더와 세 팩의 소스가 약 2,000줄이고, 팩마다 커버리지 100%의 테스트와 퍼즈 테스트를 유지합니다. Office가 새 요소를 쓰기 시작하면 따라가야 합니다(예: openpyxl이 수식마다 쓰는 빈 `<v></v>`를 값 없음으로 읽도록 고친 일).

## Verification

`packs/format/{xlsx,docx,pptx}/tests/test_*_against_*.py`가 openpyxl·python-docx·python-pptx로 만든 임의 문서를 두 쪽으로 읽어 셀 값, 문단, 제목 수준, 표, 슬라이드 제목·텍스트·메모가 같은지 비교합니다. 의도한 차이(병합된 표 셀의 글자를 한 번만 씀)는 따로 이름 붙인 테스트로 둡니다. 비교 라이브러리는 dev 그룹에만 있습니다.

## Removal Criteria

- 쓰기, 서식, 차트처럼 읽기 밖의 기능이 필요해지면 그 팩은 라이브러리로 옮깁니다(CONTRIBUTING.ko.md 8.1절).
- 한도를 설정으로 지키는 라이브러리가 나오고 그 의존성이 팩 extra 기준(라이선스, wheel, 취약점)을 지키면 옮깁니다.
- 차등 테스트가 같은 종류의 차이를 되풀이해 찾으면, 고치기보다 옮기는 쪽을 먼저 검토합니다.
