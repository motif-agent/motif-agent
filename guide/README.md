# Contribute to the Motif documentation

The guide builds from English and Korean page fragments and a shared navigation catalog. Use the runtime’s public API, type definitions and tests when changing the documented behavior.

| Path | Purpose |
|---|---|
| `content/en`, `content/ko` | Paired pages. Keep section IDs, examples, behavior and constraints aligned across languages. |
| `generator/sitemap.json` | Page titles, navigation order, content paths and old route aliases. |
| `generator/start/demo.py`, `generator/snippets` | Python source included in both languages. The landing page also uses `demo.py`. |
| `generator/dg` | Technical diagrams drawn as custom SVG: design tokens (`tokens.py`), drawing kit (`kit.py`) and one hand-laid function per diagram (`specs.py`). Pages reference them as `%%DIAGRAM:name%%`. |
| `generator/template.html`, `generator/i18n_en.json` | Standalone guide layout and interface translations. |
| `index.html` | Generated standalone guide. Regenerate it when changing the sources above. |
| `../.github/pages` | GitHub Pages landing page, documentation shell, search and assembly. |

Run these commands from the repository root using Python 3.12 or later.

```bash
python3 guide/generator/build.py
python3 guide/generator/build.py --check
python3 .github/pages/build.py
python3 -m http.server 8000 --directory _site
```

Open `http://localhost:8000/#getting-started`. For an offline view, open `guide/index.html` directly. The guide uses `#page/section` links such as `#c1/boundaries`. Choose section IDs in both language files and add a catalog alias when moving a linked page.

Diagrams inherit the site theme and keep their node sizes on small screens by scrolling inside the figure. To write the standalone light and dark SVGs used by the `motif-agent` README, run this from `guide/generator`.

```bash
python3 -m dg.assets ../../../motif-agent/.github/assets
```

With `motif-agent` checked out alongside this repository, compare the documented audit event names and runtime limits with the source.

```bash
python3 guide/generator/check_sources.py ../motif-agent
```

## 문서 수정 방법

`content/en`과 `content/ko`에서 같은 페이지를 함께 수정합니다. 문장의 순서는 달라도 되지만 섹션 ID, 예제, 동작과 제약은 두 언어에서 일치해야 합니다. 양쪽에 들어가는 Python 코드는 `generator/start/demo.py`나 `generator/snippets`에서 관리합니다.

기술 다이어그램은 `generator/dg`에서 직접 그리는 SVG입니다. 페이지에는 `%%DIAGRAM:이름%%`으로 넣고, 영어와 한국어 라벨은 `specs.py`의 한 함수에서 함께 관리합니다. `motif-agent` README용 라이트·다크 SVG는 `guide/generator`에서 `python3 -m dg.assets <출력 디렉터리>`로 만듭니다.

문서 제목과 탐색 순서, 이전 URL의 별칭은 `generator/sitemap.json`에서 관리합니다. 변경한 뒤 위 명령으로 독립 가이드와 Pages 미리보기를 만드세요. `guide/index.html`은 생성 결과이므로 본문을 고치려면 해당 원본을 수정합니다.
