# API 안정성

`motif.agent` 아래의 모든 모듈은 한 등급에 속합니다. 등급은 누가 그 모듈에 의존해도 되는지, 바뀔 때 어떻게 내는지를 정합니다. 등급은 `src/motif/agent/_surface.py`가 정하고, `tests/project/test_project_public_surface.py`가 Public·Extension 모듈의 이름과 매개변수를 `tests/project/public_surface.json`에 고정합니다. 팩 API는 `packs/_shared/tests/public_surface.json`에 같은 방식으로 고정합니다.

| 등급 | 무엇인가 | 누가 의존하나 | 0.x에서 바뀌는 방식 |
|---|---|---|---|
| Public | `motif.agent.app`, `motif.agent.sdk`, 표준 블록(`motif.agent.blocks.*`), 계약, 레시피, SDK 브리지, 목록에 있는 `ext`의 저장·감사·신뢰·통합 모듈 | 애플리케이션 | 마이너 릴리스에서만, CHANGELOG.md에 대신 쓸 것과 함께 |
| Extension | 바깥 구현이 맞추는 프로토콜: 효과 저널, 감사 이벤트, principal과 디렉터리, 정책 번들과 홀더, 서명, 시계, 브리지 transport와 규칙 세트 | 이 저장소 밖에서 만든 저널, 감사 싱크, 디렉터리, transport, 검증기 | 마이너 릴리스에서만, CHANGELOG.md에 기록. 필수 메서드를 더하는 것도 호환되지 않는 변경 |
| Experimental | 쓰면 `ExperimentalWarning`을 내는 Public 기능. 지금은 `JournaledBackend` 하나이고, `MOTIF_ENV=production`에서는 `allow_experimental=True` 없이 시작하지 않음 | 변경을 받아들이는 초기 사용자 | 어느 마이너 릴리스에서나 바뀔 수 있음. 경고가 기능 이름을 알림 |
| Internal | 그 밖의 모든 모듈과 `_`로 시작하는 이름이나 인자(예: `Runtime` 생성자의 `_parts`) | 이 저장소 밖에서는 없음 | 패치를 포함해 어느 릴리스에서나 바뀔 수 있음 |
| Deprecated | 아직 동작하면서 대체 이름과 제거될 버전을 담은 `DeprecationWarning`을 내는 Public·Extension 이름 | 옮기기 전의 기존 호출자 | 빨라도 다음 마이너 릴리스에서 제거 |

모듈의 `__all__`에 있는 이름만 그 등급에 속합니다. 패키지 최상위 import(`from motif.agent.sdk import Runtime`)가 안정된 경로이고, 같은 객체의 더 깊은 경로는 옮겨질 수 있습니다.

## 버전

Motif는 [유의적 버전](https://semver.org/lang/ko/)의 0.x 규칙을 따릅니다.

- **패치**(0.4.0 → 0.4.1): 수정만 합니다. 보안 문제를 막는 경우가 아니면 Public·Extension의 이름, 매개변수, 기본값을 바꾸지 않습니다.
- **마이너**(0.4 → 0.5): Public·Extension API를 깨뜨릴 수 있습니다. 깨지는 변경은 모두 [CHANGELOG.md](../CHANGELOG.md)의 "호환되지 않는 변경"에 대신 쓸 것과 함께 적습니다.
- 저장 형식(감사 로그, 효과 저널 레코드, 정책 상태 로그, 녹화)은 다음 마이너 릴리스가 읽거나, 그 릴리스가 옮기는 방법을 알립니다.

## 지원 중단

1. 옛 이름은 계속 동작하면서 대체 이름과 제거될 버전을 담은 `DeprecationWarning`을 냅니다.
2. 지원 중단을 시작한 릴리스의 CHANGELOG.md에 적습니다.
3. 빨라도 다음 마이너 릴리스에서 제거하고, 제거도 다시 적습니다.

보안 수정처럼 옛 동작을 유지할 수 없는 변경은 경고 없이 바꾸고 CHANGELOG.md에 그 이유를 적습니다.

이 절차는 0.5.0부터 적용합니다. 0.4.0은 경고 기간 없이 이름을 옮기거나 없앴고, 옮긴 곳은 CHANGELOG에 적었습니다.

## 1.0 전에

1.0은 Public·Extension 등급을 1.x 내내 고정합니다. 그러려면 다음이 필요합니다.

- Public 등급에 Experimental 기능이 남아 있지 않거나, 그 기능을 등급 밖으로 옮김
- 모든 Extension 프로토콜에 바깥 구현이 돌릴 수 있는 계약 테스트가 있음
- Public 등급을 깨뜨리지 않은 마이너 릴리스가 한 번 이상 있었음
- 저장 형식을 그 릴리스 사이에서 읽을 수 있음
