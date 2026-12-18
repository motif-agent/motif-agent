# 설계 결정 기록 (ADR)

널리 쓰이는 라이브러리나 표준 구현을 두고 직접 만든 이유, 그리고 되돌리기 어려운 구조 결정을 적습니다. 언제 ADR을 쓰는지는 CONTRIBUTING.ko.md 8.2절에 있습니다.

새 기록은 `0000-template.md`를 복사해 다음 번호로 만들고, 결정을 바꾸면 기존 기록을 지우지 않고 상태를 `대체됨(NNNN)`으로 고친 뒤 새 기록을 씁니다.

| 번호 | 결정 | 상태 |
|---|---|---|
| [0001](0001-own-ooxml-reader.md) | OOXML(xlsx·docx·pptx)을 직접 만든 한도 있는 리더로 읽음 | 채택 |
| [0002](0002-own-tool-schema.md) | 도구 인자 스키마와 변환을 `sdk/schema.py`로 직접 만듦 | 채택 |
| [0003](0003-single-distribution.md) | 코어와 모든 팩을 `motif-agent` 배포본 하나로 냄 | 대체됨(0009) |
| [0004](0004-phone-numbers.md) | 국가 팩 전화번호를 phonenumbers로 옮길지 | 보류 |
| [0005](0005-presidio.md) | PII 탐지에 Presidio를 쓸지 | 보류 |
| [0006](0006-small-block-layout.md) | 작은 표준 블록의 파일 구조 | 보류 |
| [0007](0007-target-structure.md) | 0.4.0 목표 구조: kernel, ports, adapters, 단일 조립 | 채택 |
| [0008](0008-resource-ownership-and-sync-api.md) | 자원 소유권과 동기 API(`asyncio.Runner` 소유) | 채택 |
| [0009](0009-core-and-packs-distributions.md) | 코어 `motif-agent`와 팩 묶음 `motif-packs` 두 배포본으로 냄 | 채택 |
