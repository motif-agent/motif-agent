# 개발자 가이드 사이트

motif-agent 개발자 가이드를 한 파일로 만든 정적 사이트다. `index.html` 하나에 모든 페이지, 그림, 화면 캡처, 한국어·영어 번역이 들어 있어 브라우저로 바로 연다.

```
open guide/index.html
```

## 구성

| 경로 | 내용 |
|---|---|
| `index.html` | 생성된 사이트. 해시 라우팅(`#a0`, `#quickstart` 등)으로 페이지를 바꾼다 |
| `generator/build.py` | 사이트를 만드는 진입점. 아래 모듈을 차례로 읽어 `index.html`을 쓴다 |
| `generator/template.html` | 레이아웃, 스타일, 라우팅·목차·플레이그라운드·언어 전환 스크립트 |
| `generator/tutorial_parts.py` | 튜토리얼 A0–A8 |
| `generator/extra_pages.py` | 아키텍처(C0), 확장(E1–E3), 표준 블록 페이지 |
| `generator/playground.py` | 아키텍처 플레이그라운드 |
| `generator/motion.js`, `generator/diagrams.py` | 모션 장면과 SVG 그림 |
| `generator/showcase.py` | 메인 페이지 |
| `generator/tools_pages.py` | 뷰어(V1)와 평가(V2) |
| `generator/quickstart_page.py` | docker compose 퀵스타트(Q) |
| `generator/readme_pages.py` | motif-doc `README.md`를 절 단위 페이지로 바꾼다. 절마다 요약(`SUMMARIES`)이 순서대로 하나씩 있어야 한다 |
| `generator/i18n_en.json`, `generator/i18n_walk.js` | 영어 번역표와 런타임 치환 규칙 |
| `generator/tut`, `generator/tut2` | 튜토리얼 코드(실행 스크립트판, FastAPI판) |
| `generator/outputs.json`, `generator/outputs2.json`, `generator/errs` | 튜토리얼·문제 해결 페이지에 쓴 실제 실행 출력 |
| `generator/pg`, `generator/otel`, `generator/evaldemo`, `generator/blocks` | 확장·평가·표준 블록 페이지에 쓴 예제와 출력 |
| `generator/*.jpg` | 뷰어 화면 캡처 |

## 다시 만들기

motif-doc 루트에서 실행한다. motif-doc의 `README.md`와 [motif-agent/examples](https://github.com/motif-agent/examples) 저장소의 `examples/quickstart` 파일을 직접 읽으므로 그 내용이 바뀌면 사이트에도 반영된다. 코드 강조에 `pygments`가 필요하다.

```
git clone https://github.com/motif-agent/examples ../examples
uv run --with pygments python guide/generator/build.py
```

- 예제 위치는 기본으로 motif-doc 옆에 받은 examples 저장소의 `examples/` 디렉터리(`../examples/examples`)다. 다른 곳에 있으면 `MOTIF_EXAMPLES_DIR=<examples 디렉터리>`로 지정한다.
- README에 `## ` 절을 더하거나 빼면 `generator/readme_pages.py`의 `SUMMARIES`에도 같은 자리에 항목을 더하거나 빼야 한다. 수가 다르면 `IndexError`로 멈춘다.
- 문서에 실린 명령 출력은 생성 시점에 다시 실행하지 않는다. 모두 이 사이트를 만들 때 실제로 실행해 저장해 둔 결과(`outputs*.json`, `errs`, `evaldemo` 등)를 그대로 쓴다.
- 영어 번역은 `i18n_en.json`의 한국어 원문 → 영어 표로 화면에서 바꾼다. 한국어 문장을 고치면 그 문장은 번역표에 없어 영어 화면에서도 한국어로 남으므로 표에 같은 키로 추가한다.
- 코드 블록과 명령 출력, 저장소 README 원문은 번역하지 않는다.

## 현재 내용과 다른 부분

- 배포 절은 `Q. 퀵스타트` 하나만 둔다. 운영 구성·컨테이너·Kubernetes·AWS 예제는 [motif-agent/examples](https://github.com/motif-agent/examples)의 `examples/deploy`를 본다.
- 튜토리얼 출력(`outputs.json`, `outputs2.json`)과 문제 해결 출력(`errs`)은 motif-agent 0.1.0으로 다시 실행해 확인했다. `evaldemo`, `blocks/blocks.json`, `pg`, `otel`의 출력과 뷰어 화면 캡처는 원본 agent-base-code 0.6.0으로 실행해 얻은 것이며, 옮길 때 모듈·패키지·명령 이름(`agent.*`→`motif.agent.*`, `agent_viewer`→`motif.viewer`, `agent-base-code`→`motif-agent`, CLI `agent`→`motif-agent`)만 바꿨다.
- `Q. 퀵스타트` 페이지의 명령 출력은 현재 compose 구성으로 다시 실행하지 못해 싣지 않았다.
