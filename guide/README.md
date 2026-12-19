# Contribute to the Tystio documentation

The guide builds from English and Korean page fragments and a shared navigation catalog. Use the runtime’s public API, type definitions and tests when changing the documented behavior.

| Path | Purpose |
|---|---|
| `content/en`, `content/ko` | Paired pages. Keep section IDs, examples, behavior and constraints aligned across languages. |
| `generator/sitemap.json` | Page titles, navigation order, content paths and old route aliases. |
| `generator/start/demo.py`, `generator/snippets` | Python source included in both languages. The landing page also uses `demo.py`. |
| `generator/testing`, `generator/models` | The testing page’s pytest example, run in CI, and the hosted-model examples, which need an API key and are not run in CI. |
| `generator/dg` | Technical diagrams drawn as custom SVG: design tokens (`tokens.py`), drawing kit (`kit.py`) and one hand-laid function per diagram (`specs.py`). Pages reference them as `%%DIAGRAM:name%%`. |
| `generator/template.html`, `generator/i18n_en.json` | Standalone guide layout and interface translations. |
| `index.html` | Generated standalone guide. Regenerate it when changing the sources above. |
| `site` | GitHub Pages landing page, documentation shell, search and assembly. |

Run these commands from the repository root using Python 3.12 or later.

```bash
python3 guide/generator/build.py
python3 guide/generator/build.py --check
python3 guide/site/build.py
python3 -m http.server 8000 --directory _site
```

Open `http://localhost:8000/#getting-started`. For an offline view, open `guide/index.html` directly. The guide uses `#page/section` links such as `#architecture/boundaries`. Choose section IDs in both language files and add a catalog alias when moving a linked page.

Diagrams inherit the site theme and keep their node sizes on small screens by scrolling inside the figure. To write the standalone light and dark SVGs used by the README into `.github/assets`, run this from `guide/generator`. `--check` reports when they differ.

```bash
python3 -m dg.assets
python3 -m dg.assets --check
```

Compare the documented audit event names and runtime limits with the source, check that every documented `from tystio.agent... import` names a Public or Extension module (`src/tystio/agent/_surface.py`), and run the guide examples against this checkout. `tests/project/test_project_guide_examples.py` (part of `make test-docs`) also checks that each snippet prints the output shown under its `python <file>` command in both languages.

```bash
python3 guide/generator/check_sources.py
(cd guide/generator/snippets && for f in *.py ../start/demo.py; do uv run python "$f" > /dev/null; done)
```

The `guide` workflow runs these checks on pull requests and deploys the site to GitHub Pages when a `v*` tag is pushed, so the published guide describes the released version.

## 문서 수정 방법

`content/en`과 `content/ko`에서 같은 페이지를 함께 수정합니다. 문장의 순서는 달라도 되지만 섹션 ID, 예제, 동작과 제약은 두 언어에서 일치해야 합니다. 양쪽에 들어가는 Python 코드는 `generator/start/demo.py`나 `generator/snippets`에서 관리합니다.

기술 다이어그램은 `generator/dg`에서 직접 그리는 SVG입니다. 페이지에는 `%%DIAGRAM:이름%%`으로 넣고, 영어와 한국어 라벨은 `specs.py`의 한 함수에서 함께 관리합니다. README용 라이트·다크 SVG는 `guide/generator`에서 `python3 -m dg.assets`로 `.github/assets`에 만들고, `--check`로 차이를 확인합니다.

문서 제목과 탐색 순서, 이전 URL의 별칭은 `generator/sitemap.json`에서 관리합니다. 변경한 뒤 위 명령으로 독립 가이드와 Pages 미리보기를 만드세요. `guide` 워크플로가 PR마다 위 검사를 실행하고, `v*` 태그를 push하면 사이트를 배포하므로 공개 문서는 릴리스된 버전을 설명합니다. `make test-docs`의 `tests/project/test_project_guide_examples.py`는 `generator/snippets`의 예제가 두 언어 본문에서 `python <파일>` 아래 적힌 출력을 그대로 내는지 확인합니다. `check_sources.py`는 본문과 예제의 `from tystio.agent... import`가 Public이나 Extension 모듈(`src/tystio/agent/_surface.py`)을 가리키는지도 확인합니다. `guide/index.html`은 생성 결과이므로 본문을 고치려면 해당 원본을 수정합니다.
