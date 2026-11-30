# 개발자 가이드 사이트

motif-agent 개발자 가이드를 한 파일로 만든 정적 사이트다. `index.html` 하나에 모든 페이지, 그림, 화면 캡처, 한국어·영어 번역이 들어 있어 브라우저로 바로 연다.

```
open guide/index.html
```

## GitHub Pages 미리보기

저장소 루트에서 Pages 배포와 같은 명령으로 홈페이지와 가이드를 조립한다.

```bash
python3 .github/pages/build.py
python3 -m http.server 8000 --directory _site
```

`http://localhost:8000/`에서 홈페이지를 열고, `/#a0`에서 기존 가이드를 확인한다.
홈페이지는 `.github/pages/home.html`, 스타일과 인터랙션은 같은 디렉터리의 `home.css`와 `home.js`에서 수정한다. 첫 예제의 원본은 `guide/generator/start/demo.py`이고 가이드와 홈페이지가 함께 읽는다.

## 구성

| 경로 | 내용 |
|---|---|
| `index.html` | 생성된 사이트. 해시 라우팅(`#a0`, `#quickstart`, `#c1/boundaries` 등)으로 페이지와 섹션을 연다. 구 주소(`#c0`, `#d2`–`#d4`)는 `sitemap.json`의 별칭으로 새 위치를 연다 |
| `generator/build.py` | 사이트를 만드는 진입점. 아래 모듈을 차례로 읽어 `index.html`을 쓴다 |
| `generator/sitemap.json` | 사이드바 구조, 한국어·영어 제목, 편집할 원본 경로, 구 주소 별칭. 생성기와 Pages 빌드가 함께 읽는 단일 소스다 |
| `generator/start_page.py`, `generator/start/demo.py` | 설치하고 첫 에이전트 실행하기. 예제 코드는 홈페이지와 같은 파일이다 |
| `generator/check_sources.py` | 문서가 말하는 이벤트 종류·사유 코드·한도 값을 motif-agent 소스와 대조한다 |
| `generator/template.html` | 레이아웃, 스타일, 라우팅·목차·플레이그라운드·언어 전환 스크립트 |
| `generator/tutorial_parts.py` | 튜토리얼 A0–A8 |
| `generator/extra_pages.py` | 런타임 작동 원리(`c1`), 감사 이벤트(`audit`), 확장 인터페이스(`e1`), PostgreSQL(`e2`), OpenTelemetry(`e3`), 표준 블록 페이지 |
| `generator/playground.py` | 아키텍처 플레이그라운드 |
| `generator/motion.js`, `generator/diagrams.py` | 모션 장면과 SVG 그림 |
| `generator/showcase.py` | 예제 모음(`examples`) |
| `generator/tools_pages.py` | 뷰어(`viewer`)와 평가(`eval`) |
| `generator/quickstart_page.py` | docker compose 퀵스타트(`quickstart`) |
| `generator/i18n_en.json`, `generator/i18n_walk.js` | 영어 번역표와 런타임 치환 규칙 |
| `generator/tut`, `generator/tut2` | 튜토리얼 코드(실행 스크립트판, FastAPI판) |
| `generator/outputs.json`, `generator/outputs2.json`, `generator/errs` | 튜토리얼·문제 해결 페이지에 쓴 실제 실행 출력 |
| `generator/pg`, `generator/otel`, `generator/evaldemo`, `generator/blocks` | 확장·평가·표준 블록 페이지에 쓴 예제와 출력 |
| `generator/*.jpg` | 뷰어 화면 캡처 |

## 다시 만들기

motif-doc 루트에서 실행한다. [motif-agent/examples](https://github.com/motif-agent/examples) 저장소의 `examples/quickstart` 파일을 직접 읽으므로 그 내용이 바뀌면 사이트에도 반영된다. 코드 강조에 `pygments`가 필요하다.

```
git clone https://github.com/motif-agent/examples ../examples
uv run --with pygments python guide/generator/build.py
```

- 예제 위치는 기본으로 motif-doc 옆에 받은 examples 저장소의 `examples/` 디렉터리(`../examples/examples`)다. 다른 곳에 있으면 `MOTIF_EXAMPLES_DIR=<examples 디렉터리>`로 지정한다.
- 문서에 실린 명령 출력은 생성 시점에 다시 실행하지 않는다. 모두 이 사이트를 만들 때 실제로 실행해 저장해 둔 결과(`outputs*.json`, `errs`, `evaldemo` 등)를 그대로 쓴다.
- 영어 번역은 `i18n_en.json`의 한국어 원문 → 영어 표로 화면에서 바꾼다. 한국어 문장을 고치면 그 문장은 번역표에 없어 영어 화면에서도 한국어로 남으므로 표에 같은 키로 추가한다. 키는 요소의 `innerHTML`이다. 페이지 제목과 영역 이름은 `sitemap.json`에서 자동으로 번역표에 들어가며, 페이지의 `<h1>`이 `sitemap.json`의 제목과 다르면 빌드가 실패한다.
- 코드 블록과 명령 출력은 번역하지 않는다.
- 문서와 구현이 어긋나지 않았는지 `python guide/generator/check_sources.py ../motif-agent`로 확인한다. 감사 이벤트 종류, 사유 코드, TTL·한도 값을 소스와 대조한다.

## 현재 내용과 다른 부분

- 설치 안내는 PyPI에 게시된 motif-agent 0.1.0(`pip install motif-agent`, motif-viewer 0.1.0이 함께 설치됨)을 기준으로 한다. 이 배포본을 새 가상환경에 설치해 `start/demo.py` 출력과 `check_sources.py` 결과가 문서와 같음을 확인했다. motif-evaluation은 PyPI에 게시되지 않아 평가 페이지는 저장소 설치를 안내한다.
- 배포 절은 운영 영역의 퀵스타트 하나만 둔다. 운영 구성·컨테이너·Kubernetes·AWS 예제는 [motif-agent/examples](https://github.com/motif-agent/examples)의 `examples/deploy`를 본다.
- 튜토리얼 출력(`outputs.json`, `outputs2.json`)과 문제 해결 출력(`errs`)은 motif-agent 0.1.0으로 다시 실행해 확인했다. `blocks/blocks.json`의 예제는 MediatedHttp `origins` 필수화·`SqlPolicy` 키워드 인자화 이후의 motif-agent로 모두 다시 실행해 출력이 같음을 확인했다(`generate`의 인용과 `resolve_date`의 입력은 새 규칙에 맞게 바꿨다). `evaldemo`, `pg`, `otel`의 출력은 원본 agent-base-code 0.6.0으로 실행해 얻은 것이며, 옮길 때 모듈·패키지·명령 이름(`agent.*`→`motif.agent.*`, `agent_viewer`→`motif.viewer`, `agent-base-code`→`motif-agent`, CLI `agent`→`motif-agent`)만 바꿨다. 평가 페이지의 채점·게이트·회귀 출력은 motif-agent 0.1.0과 motif-evaluation으로 다시 실행해 같은 결과(실행 해시와 지연 시간만 다름)를 확인했다. `blocks/blocks.json`, `pg`, `otel`의 출력은 원본 agent-base-code 0.6.0으로 실행해 얻은 것이며, 옮길 때 모듈·패키지·명령 이름(`agent.*`→`motif.agent.*`, `agent_viewer`→`motif.viewer`, `agent-base-code`→`motif-agent`, CLI `agent`→`motif-agent`)만 바꿨다.
- 뷰어 페이지(`viewer`)와 A8의 마지막 단계는 아직 PyPI에 없는 `motif-agent dev`(motif-viewer 0.2.0 필요)를 설명한다. 뷰어 화면 캡처(`viewer_1.jpg`, `viewer_2.jpg`)와 `outputs2.json`의 `f8_viewer` 출력은 motif-agent·motif-viewer의 `claude/optimistic-clarke-6vm6zw` 브랜치로 A8 앱을 띄워 새로 얻었다. 출력의 `token`은 실행마다 달라 `<token>`으로 적었다.
- 퀵스타트 페이지의 명령 출력은 현재 compose 구성으로 다시 실행하지 못해 싣지 않았다. 이 구성의 평가 서비스는 아직 `agent-evaluation` 포크를 설치한다(examples 저장소 기준). 문서의 평가 페이지는 정식 패키지 `motif-evaluation`을 쓴다.

## Pages 문서 구성

`guide/generator/sitemap.json`에 탐색 순서, 한국어·영어 제목, 편집할 원본 경로, 구 주소 별칭을 둔다. Pages 빌드는 이 파일을 그대로 읽는다. 블록별 레퍼런스는 표준 블록 목록 아래에서 찾을 수 있고 통합 검색에도 포함된다. 섹션 링크는 `#문서/앵커`(예: `#c1/boundaries`)를 쓴다. 이 앵커는 생성기가 제목에 붙인 `v-<문서>-<앵커>` id다. 합쳐서 사라진 문서의 주소(`#c0`, `#d2`, `#d3`, `#d4`)는 `sitemap.json`의 `aliases`가 새 문서와 섹션으로 연결한다.

문서 유형별로 아래 순서를 기본으로 삼고, 콘텐츠가 있는 항목부터 작성한다.

| 문서 유형 | 구성 |
|---|---|
| 튜토리얼 | 만드는 것 → 준비 사항 → 구현 → 예상 출력 → 실패 사례 → 다음 단계 |
| 핵심 개념 | 개요 → 필요한 이유 → 실행 모델 → 예제 → 보장 범위 → 제약 |
| 아키텍처 | 설계 배경 → 시스템 모델 → 불변조건 → 상태 전이 → 실패 시 동작 → 트레이드오프 |
| API 레퍼런스 | 시그니처 → 매개변수 → 반환값 → 예외 → 예제 → 관련 API |

문서 레이아웃과 검색은 `.github/pages/docs.css`와 `.github/pages/docs.js`에 있다. Pages에서 첫 문서를 열 때 기존 본문을 활성화하고, 처음 검색을 열 때 제목과 섹션을 인덱싱한다.
