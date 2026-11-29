(() => {
  const catalog = JSON.parse(document.getElementById("docs-catalog").textContent);
  const pages = new Map();
  const ui = {};
  let currentLang, activeView, scrollFrame, searchEntries, searchLanguage;
  const repo = "https://github.com/motif-agent/motif-doc";
  const tutorials = catalog.find(([title]) => title === "Tutorials")[2].map(([id]) => id);
  const related = {
    "getting-started": ["a0", "c1", "d1"], a8: ["viewer", "eval", "e3"],
    c1: ["c2", "c3", "c4", "c5"], c0: ["c1", "c2", "c5"],
    c2: ["d2", "c3", "d5"], c3: ["c2", "e2", "ts"], c4: ["c5", "d3", "a2"],
    c5: ["c4", "d4", "d5"], quickstart: ["c0", "e2", "e3"],
    e2: ["c3", "quickstart"], e3: ["quickstart", "a8"],
    viewer: ["a8", "eval"], eval: ["a7", "a8", "viewer"],
    d1: ["d2", "d3", "getting-started"], d2: ["d1", "d4", "c2"], d3: ["d1", "d2"],
    d4: ["d2", "d5", "c5"], d5: ["d4", "ts"], blocks: ["d2", "e1"], e1: ["d1", "e2", "e3"],
  };
  const language = () => window.LANG === "en" ? 0 : 1;
  const tr = (en, ko) => language() === 0 ? en : ko;
  const hash = (id, anchor) => "#" + id + (anchor ? "/" + encodeURIComponent(anchor) : "");
  const title = (id) => pages.get(id).titles[language()];

  function element(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text) node.textContent = text;
    return node;
  }

  function link(label, href, className) {
    const node = element("a", className, label);
    node.href = href;
    return node;
  }

  function parseRoute() {
    const [id, raw = ""] = location.hash.slice(1).split("/", 2);
    if (!id) return { page: "home" };
    let anchor = raw;
    try { anchor = decodeURIComponent(raw); } catch { /* Keep malformed anchors inert. */ }
    if (pages.has(id) || id === "home") return { page: id, anchor };
    const legacy = id.match(/^v-(.+?)-(?:s\d+|cp|rc|h\d+)$/);
    if (legacy && pages.has(legacy[1])) return { page: legacy[1], anchor: id };
    return { page: "getting-started" };
  }

  function sectionTargets(view) {
    const intro = view.querySelector(".tut-text");
    if (intro) return [...intro.querySelectorAll("ol.steps > li, .checkpoint, .recap")];
    return [...view.querySelectorAll("h2, h3")].filter((node) => !node.closest("details, .docs-page-end"));
  }

  function assignAnchors(view) {
    const id = view.id;
    const tutorial = view.querySelector(".tut-text");
    const targets = sectionTargets(view);
    if (tutorial) {
      let step = 0;
      for (const target of targets) {
        const suffix = target.matches("li") ? "-s" + step++ : target.matches(".checkpoint") ? "-cp" : "-rc";
        if (!target.id) target.id = id + suffix;
      }
      return;
    }
    const h2 = targets.filter((node) => node.matches("h2"));
    const legacy = h2.length >= 2 ? h2 : targets.filter((node) => node.matches("h3"));
    legacy.forEach((node, index) => { if (!node.id) node.id = id + "-s" + index; });
    targets.forEach((node, index) => { if (!node.id) node.id = id + "-h" + index; });
  }

  function sectionLabel(node, index) {
    if (node.matches("li")) return (index + 1) + ". " + (node.dataset.toc || node.textContent.trim().slice(0, 48));
    if (node.matches(".checkpoint")) return tr("Expected output", "실행 결과 확인");
    if (node.matches(".recap")) return tr("Next steps", "다음 단계");
    return node.textContent.trim();
  }

  function renderSidebar() {
    ui.nav.replaceChildren();
    ui.nav.setAttribute("aria-label", tr("Documentation navigation", "문서 탐색"));
    for (const [en, ko, items] of catalog) {
      const group = element("details", "docs-nav-group");
      group.dataset.category = en;
      group.open = en === "Getting Started";
      group.append(element("summary", "", tr(en, ko)));
      const list = element("ul");
      for (const [id, english, korean, source] of items) {
        const li = element("li");
        const a = link(tr(english, korean), source ? hash(id) : id, "nav-link");
        if (source) a.dataset.v = id;
        li.append(a);
        list.append(li);
      }
      group.append(list);
      ui.nav.append(group);
    }
  }

  function localize() {
    const before = new Map([...ui.nav.querySelectorAll("details")].map((group) => [group.dataset.category, group.open]));
    renderSidebar();
    for (const group of ui.nav.querySelectorAll("details")) {
      if (before.has(group.dataset.category)) group.open = before.get(group.dataset.category);
    }
    ui.topButton.setAttribute("aria-label", tr("Back to top", "맨 위로"));
    ui.topButton.title = tr("Back to top", "맨 위로");
    ui.searchButton.querySelector("span").textContent = tr("Search docs", "문서 검색");
    ui.searchButton.setAttribute("aria-label", tr("Search documentation", "문서 검색"));
    ui.searchHeading.textContent = tr("Search documentation", "문서 검색");
    ui.closeSearch.textContent = tr("Close", "닫기");
    ui.searchInput.placeholder = tr("Search titles, APIs, and sections…", "제목, API, 문서 섹션 검색…");
    ui.searchInput.setAttribute("aria-label", ui.searchHeading.textContent);
    ui.results.setAttribute("aria-label", tr("Search results", "검색 결과"));
    ui.crumb.setAttribute("aria-label", tr("Breadcrumb", "문서 경로"));
    for (const node of ui.container.querySelectorAll("[data-doc-ko]")) {
      node.dataset.docEn ??= node.textContent;
      node.textContent = tr(node.dataset.docEn, node.dataset.docKo);
    }
    const firstRun = ui.container.querySelector("#v-getting-started");
    firstRun.lang = tr("en", "ko");
    ui.drawerClose.textContent = tr("Close menu", "메뉴 닫기");
  }

  function updateOutline(view, page) {
    const targets = sectionTargets(view);
    ui.outlineButton.hidden = !targets.length;
    ui.outlineSummary.textContent = tr("On this page", "이 페이지 목차");
    ui.outlinePanel.setAttribute("aria-label", ui.outlineSummary.textContent);
    toggleOutline(false, false);
    ui.outlineList.replaceChildren();
    targets.forEach((target, index) => {
      const id = target.id;
      const li = element("li", target.matches("h3") ? "docs-toc-sub" : "");
      li.append(link(sectionLabel(target, index), hash(page, id)));
      li.firstChild.dataset.anchor = id;
      if (target.matches("h2, h3") && !target.previousElementSibling?.matches(".docs-heading-link")) {
        const permalink = link("#", hash(page, id), "docs-heading-link");
        target.before(permalink);
      }
      if (target.previousElementSibling?.matches(".docs-heading-link")) {
        target.previousElementSibling.setAttribute("aria-label", tr("Link to ", "섹션 링크 ") + sectionLabel(target, index));
      }
      ui.outlineList.append(li);
    });
    scrollspy();
  }

  function toggleOutline(open, restoreFocus) {
    ui.outlinePanel.hidden = !open;
    ui.outlineButton.setAttribute("aria-expanded", String(open));
    if (open) {
      scrollspy();
      (ui.outlinePanel.querySelector("[aria-current]") || ui.outlinePanel.querySelector("a"))?.focus();
    } else if (restoreFocus) {
      ui.outlineButton.focus();
    }
  }

  function setupOutline() {
    ui.outlineButton.addEventListener("click", () => toggleOutline(ui.outlinePanel.hidden, false));
    ui.outlinePanel.addEventListener("click", (event) => {
      if (event.target.closest("a")) toggleOutline(false, false);
    });
    ui.outline.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && !ui.outlinePanel.hidden) {
        event.stopPropagation();
        toggleOutline(false, true);
      }
    });
    document.addEventListener("pointerdown", (event) => {
      if (!ui.outlinePanel.hidden && !ui.outline.contains(event.target)) toggleOutline(false, false);
    });
  }

  function scrollspy() {
    ui.topButton.hidden = window.scrollY < 480;
    const links = [...ui.outlineList.querySelectorAll("a")];
    let reading = links[0];
    const threshold = ui.bar.getBoundingClientRect().bottom + 48;
    for (const a of links) {
      const target = document.getElementById(a.dataset.anchor);
      if (target && target.getClientRects().length && target.getBoundingClientRect().top <= threshold) reading = a;
    }
    for (const a of links) {
      if (a === reading) a.setAttribute("aria-current", "location");
      else a.removeAttribute("aria-current");
    }
    if (reading && !ui.outlinePanel.hidden) {
      const list = ui.outlinePanel;
      if (reading.offsetTop < list.scrollTop) list.scrollTop = reading.offsetTop;
      if (reading.offsetTop + reading.offsetHeight > list.scrollTop + list.clientHeight) {
        list.scrollTop = reading.offsetTop + reading.offsetHeight - list.clientHeight;
      }
    }
  }

  function updateFooter(view, id) {
    view.querySelector(".docs-page-end")?.remove();
    const meta = pages.get(id);
    const footer = element("footer", "docs-page-end");
    const neighbors = element("nav", "docs-neighbors");
    neighbors.setAttribute("aria-label", tr("Tutorial sequence", "튜토리얼 순서"));
    const sequence = tutorials.indexOf(id);
    if (sequence >= 0) {
      for (const [neighbor, en, ko] of [[tutorials[sequence - 1], "Previous", "이전"], [tutorials[sequence + 1], "Next", "다음"]]) {
        if (!neighbor) continue;
        const a = link("", hash(neighbor));
        a.append(element("span", "", tr(en, ko)), element("strong", "", title(neighbor)));
        neighbors.append(a);
      }
      footer.append(neighbors);
    }
    const ids = related[id] || (id.startsWith("b-") ? ["blocks", "d2"] : sequence >= 0 ? ["c1", "d2"] : []);
    if (ids.length) {
      const nav = element("nav", "docs-related");
      const label = tr("Related documents", "관련 문서");
      nav.setAttribute("aria-label", label);
      nav.append(element("strong", "", label), ...ids.map((item) => link(title(item), hash(item))));
      footer.append(nav);
    }
    footer.append(link(tr("Edit on GitHub ↗", "GitHub에서 편집 ↗"), repo + "/edit/main/" + meta.source, "docs-edit"));
    view.append(footer);
  }

  function onRoute(view) {
    if (!ui.main || view.id === "v-home") {
      activeView = undefined;
      document.title = "motif-agent — The Governed Agent Runtime";
      return;
    }
    const { page, anchor } = parseRoute();
    const meta = pages.get(page);
    if (!meta) return;
    const lang = language();
    if (currentLang !== lang) {
      currentLang = lang;
      localize();
    }
    const pageChanged = activeView !== view || ui.main.dataset.lang !== String(lang);
    const activeLink = [...ui.nav.querySelectorAll("[data-v]")].find((a) => a.dataset.v === (page.startsWith("b-") ? "blocks" : page));
    for (const a of ui.nav.querySelectorAll("[aria-current]")) a.removeAttribute("aria-current");
    if (activeLink) {
      activeLink.setAttribute("aria-current", "page");
      activeLink.closest("details").open = true;
      if (pageChanged) {
        const area = ui.nav.getBoundingClientRect();
        const position = activeLink.getBoundingClientRect();
        if (position.bottom > area.bottom) ui.nav.scrollTop += position.bottom - area.bottom + 12;
        if (position.top < area.top) ui.nav.scrollTop -= area.top - position.top + 12;
      }
    }
    const moveFocus = activeView && activeView !== view;
    if (pageChanged) {
      const heading = view.querySelector("h1");
      heading.textContent = title(page);
      heading.tabIndex = -1;
      ui.crumb.replaceChildren(element("span", "", meta.category[lang]), element("span", "docs-divider", "/"), element("strong", "", title(page)));
      document.title = title(page) + " · motif-agent";
      ui.main.dataset.lang = String(lang);
      updateOutline(view, page);
      updateFooter(view, page);
    }
    activeView = view;
    requestAnimationFrame(() => {
      if (activeView !== view) return;
      const target = anchor && [...view.querySelectorAll("[id]")].find((node) => node.id === anchor || node.id === view.id + "-" + anchor);
      if (target) {
        const details = target.closest("details");
        if (details) details.open = true;
        if (target.tabIndex < 0) target.tabIndex = -1;
        target.focus({ preventScroll: true });
        target.scrollIntoView({ block: "start" });
      } else if (pageChanged) {
        if (moveFocus) view.querySelector("h1").focus({ preventScroll: true });
        window.scrollTo(0, 0);
      }
      scrollspy();
    });
  }

  function indexSearch() {
    if (searchEntries && searchLanguage === language()) return;
    searchLanguage = language();
    searchEntries = [];
    for (const [id, meta] of pages) {
      const view = document.getElementById("v-" + id);
      const targets = new Map(sectionTargets(view).map((node, index) => [node, index]));
      let entry = { id, anchor: "", label: title(id), body: "", meta };
      searchEntries.push(entry);
      for (const node of view.querySelectorAll("h2, h3, p, pre, li, dt, dd, td, th, .checkpoint, .recap, .callout")) {
        if (node.closest(".toc, .docs-page-end, .exnav")) continue;
        if (targets.has(node)) {
          entry = { id, anchor: node.id, label: sectionLabel(node, targets.get(node)), body: "", meta };
          searchEntries.push(entry);
        }
        if (!node.matches("li") || !node.querySelector(":scope > ul, :scope > ol")) {
          entry.body += " " + node.textContent.trim();
        }
      }
    }
    for (const entry of searchEntries) {
      entry.body = entry.body.replace(/\s+/g, " ").trim();
      entry.titleText = (entry.label + " " + entry.meta.titles.join(" ") + " " + entry.meta.category.join(" ")).toLocaleLowerCase();
      entry.bodyText = entry.body.toLocaleLowerCase();
    }
  }

  function highlight(text, terms) {
    const fragment = document.createDocumentFragment();
    const lower = text.toLocaleLowerCase();
    let cursor = 0;
    while (cursor < text.length) {
      const matches = terms.map((word) => [lower.indexOf(word, cursor), word.length]).filter(([index]) => index >= 0);
      matches.sort((a, b) => a[0] - b[0] || b[1] - a[1]);
      if (!matches.length) {
        fragment.append(text.slice(cursor));
        break;
      }
      const [index, length] = matches[0];
      fragment.append(text.slice(cursor, index), element("mark", "", text.slice(index, index + length)));
      cursor = index + length;
    }
    return fragment;
  }

  function renderSearch() {
    const terms = ui.searchInput.value.trim().toLocaleLowerCase().split(/\s+/).filter(Boolean);
    ui.results.replaceChildren();
    if (!terms.length) {
      ui.searchStatus.textContent = tr("Search by page title, section, or API name.", "문서 제목, 섹션 또는 API 이름을 입력하세요.");
      return;
    }
    const matches = [];
    for (const entry of searchEntries) {
      let score = 0;
      const label = entry.label.toLocaleLowerCase();
      for (const term of terms) {
        const weight = label.includes(term) ? 12 : entry.titleText.includes(term) ? 4 : entry.bodyText.includes(term) ? 1 : 0;
        if (!weight) { score = 0; break; }
        score += weight;
      }
      if (score) matches.push({ entry, score: score + (entry.anchor ? 0 : 2) });
    }
    matches.sort((a, b) => b.score - a.score);
    ui.searchStatus.textContent = matches.length
      ? tr(matches.length + " matches · ↑ ↓ to navigate", matches.length + "개 결과 · ↑ ↓로 이동")
      : tr("No matching sections.", "일치하는 섹션이 없습니다.");
    for (const { entry } of matches.slice(0, 20)) {
      const a = link("", hash(entry.id, entry.anchor));
      const label = element("strong");
      label.append(highlight(entry.label, terms));
      a.append(element("small", "", entry.meta.category[language()] + (entry.anchor ? " / " + title(entry.id) : "")), label);
      const snippet = element("span", "docs-search-snippet");
      const hits = terms.map((term) => entry.bodyText.indexOf(term)).filter((position) => position >= 0);
      const start = hits.length ? Math.max(0, Math.min(...hits) - 48) : 0;
      const excerpt = entry.body.slice(start, start + 150);
      if (excerpt) {
        snippet.append(highlight((start ? "…" : "") + excerpt + (start + 150 < entry.body.length ? "…" : ""), terms));
        a.append(snippet);
      }
      ui.results.append(a);
    }
  }

  function setupSearch() {
    ui.searchButton = element("button", "docs-search-button");
    ui.searchButton.type = "button";
    const modifier = /Mac|iPhone|iPad/.test(navigator.platform) ? "⌘" : "Ctrl";
    ui.searchButton.append(element("span"), element("kbd", "", modifier + " K"));
    ui.bar.lastElementChild.prepend(ui.searchButton);
    ui.dialog = element("dialog", "docs-search-dialog notranslate");
    ui.dialog.setAttribute("aria-labelledby", "docs-search-title");
    ui.searchHeading = element("h2");
    ui.searchHeading.id = "docs-search-title";
    ui.closeSearch = element("button");
    ui.closeSearch.type = "button";
    ui.closeSearch.addEventListener("click", () => ui.dialog.close());
    const header = element("div", "docs-search-head");
    header.append(ui.searchHeading, ui.closeSearch);
    ui.searchInput = element("input");
    ui.searchInput.type = "search";
    ui.searchStatus = element("p", "docs-search-status");
    ui.searchStatus.setAttribute("role", "status");
    ui.results = element("nav", "docs-search-results");
    ui.results.setAttribute("aria-label", "Search results");
    ui.dialog.append(header, ui.searchInput, ui.searchStatus, ui.results);
    ui.container.append(ui.dialog);
    const open = () => {
      if (ui.dialog.open) return;
      if (ui.sidebar.classList.contains("open")) window.setMenu(false);
      indexSearch();
      ui.dialog.showModal();
      ui.searchInput.focus();
      ui.searchInput.select();
      renderSearch();
    };
    ui.searchButton.addEventListener("click", open);
    ui.searchInput.addEventListener("input", renderSearch);
    document.addEventListener("keydown", (event) => {
      if (document.documentElement.dataset.page === "docs" && (event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        open();
      }
    });
    ui.dialog.addEventListener("keydown", (event) => {
      const results = [...ui.results.querySelectorAll("a")];
      if (!results.length) return;
      const current = results.indexOf(document.activeElement);
      if (event.key === "ArrowDown" || event.key === "ArrowUp") {
        event.preventDefault();
        const next = event.key === "ArrowDown" ? current + 1 : current - 1;
        (current < 0 && event.key === "ArrowUp" ? results.at(-1) : results[next] || ui.searchInput).focus();
      }
      if (event.key === "Enter" && document.activeElement === ui.searchInput) results[0].click();
    });
    ui.results.addEventListener("click", (event) => {
      const a = event.target.closest("a");
      if (!a || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
      ui.dialog.close();
      if (a.hash === location.hash && activeView) {
        event.preventDefault();
        onRoute(activeView);
      }
    });
    window.addEventListener("hashchange", () => { if (ui.dialog.open) ui.dialog.close(); });
  }

  function setupDrawer() {
    const narrow = matchMedia("(max-width: 900px)");
    const menu = ui.bar.querySelector("#menubtn");
    menu.setAttribute("aria-controls", "sidebar");
    ui.drawerClose = element("button", "docs-drawer-close notranslate");
    ui.drawerClose.type = "button";
    ui.drawerClose.addEventListener("click", () => window.setMenu(false));
    ui.sidebar.prepend(ui.drawerClose);
    let wasOpen = false;
    function sync() {
      const open = narrow.matches && ui.sidebar.classList.contains("open");
      ui.sidebar.inert = narrow.matches && !open;
      ui.bar.inert = open;
      ui.surface.inert = open;
      ui.outline.inert = open;
      if (open) {
        ui.sidebar.setAttribute("role", "dialog");
        ui.sidebar.setAttribute("aria-modal", "true");
        if (!wasOpen && !ui.dialog.open) ui.drawerClose.focus();
      } else {
        ui.sidebar.removeAttribute("role");
        ui.sidebar.removeAttribute("aria-modal");
        if (wasOpen && document.documentElement.dataset.page === "docs" && !ui.dialog.open) menu.focus();
      }
      wasOpen = open;
    }
    new MutationObserver(sync).observe(ui.sidebar, { attributes: true, attributeFilter: ["class"] });
    narrow.addEventListener("change", () => { if (!narrow.matches) window.setMenu(false); sync(); });
    ui.sidebar.addEventListener("keydown", (event) => {
      if (event.key !== "Tab" || !wasOpen) return;
      const focusable = [...ui.sidebar.querySelectorAll("a, button, summary")].filter((node) => node.getClientRects().length);
      const first = focusable[0], last = focusable.at(-1);
      if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus(); }
      else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
    });
    sync();
  }

  function init(container) {
    document.documentElement.dataset.theme ||= "dark";
    ui.container = container;
    ui.main = container.querySelector("#main");
    ui.sidebar = container.querySelector("#sidebar");
    ui.nav = ui.sidebar.querySelector(".navigation");
    ui.nav.classList.add("notranslate");
    ui.bar = container.querySelector(".bar");
    ui.surface = container.querySelector(".surface");
    ui.crumb = element("nav", "docs-breadcrumb notranslate");
    ui.crumb.setAttribute("aria-label", "Breadcrumb");
    const brand = document.querySelector("#project-home .home-brand").cloneNode(true);
    brand.classList.add("docs-brand");
    const links = element("nav", "docs-global-links notranslate");
    links.setAttribute("aria-label", "Project");
    links.append(link("Documentation", "#getting-started"), link("Architecture", "#c0"));
    for (const a of links.children) a.lang = "en";
    ui.bar.querySelector(".crumb").hidden = true;
    ui.bar.firstElementChild.append(brand, links);
    container.prepend(ui.bar);
    // The page outline is a fixed button that opens a panel, not a column.
    ui.outline = element("div", "docs-outline docs-actions notranslate");
    ui.topButton = element("button", "docs-top-button");
    ui.topButton.type = "button";
    ui.topButton.hidden = true;
    const topIcon = element("span", "docs-toc-icon", "↑");
    topIcon.setAttribute("aria-hidden", "true");
    ui.topButton.append(topIcon);
    ui.topButton.addEventListener("click", () => {
      const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
      window.scrollTo({ top: 0, behavior: calm ? "auto" : "smooth" });
      activeView?.querySelector("h1")?.focus({ preventScroll: true });
    });
    ui.outlineButton = element("button", "docs-toc-button");
    ui.outlineButton.type = "button";
    ui.outlineButton.setAttribute("aria-expanded", "false");
    ui.outlineButton.setAttribute("aria-controls", "docs-toc-panel");
    const tocIcon = element("span", "docs-toc-icon", "≡");
    tocIcon.setAttribute("aria-hidden", "true");
    ui.outlineSummary = element("span");
    ui.outlineButton.append(tocIcon, ui.outlineSummary);
    ui.outlinePanel = element("nav", "docs-toc-panel");
    ui.outlinePanel.id = "docs-toc-panel";
    ui.outlinePanel.hidden = true;
    ui.outlineList = element("ol");
    ui.outlinePanel.append(ui.outlineList);
    ui.outline.append(ui.outlinePanel, ui.topButton, ui.outlineButton);
    container.append(ui.outline);
    ui.main.prepend(ui.crumb);
    setupOutline();
    window.addEventListener("scroll", () => {
      if (!activeView || scrollFrame) return;
      scrollFrame = requestAnimationFrame(() => { scrollFrame = null; scrollspy(); });
    }, { passive: true });

    for (const [en, ko, items] of catalog) {
      for (const [id, english, korean, source] of items) {
        if (source) pages.set(id, { titles: [english, korean], category: [en, ko], source });
      }
    }
    for (const view of ui.main.querySelectorAll(".view")) {
      const id = view.id.slice(2);
      if (id.startsWith("b-")) {
        pages.set(id, { ...pages.get("blocks"), titles: [id.slice(2), id.slice(2)] });
      }
      assignAnchors(view);
    }
    setupSearch();
    setupDrawer();
    ui.container.addEventListener("click", async (event) => {
      const button = event.target.closest("[data-doc-copy]");
      if (!button) return;
      const code = button.closest(".docs-example").querySelector("code");
      try {
        await navigator.clipboard.writeText(code.textContent);
        button.textContent = "Copied";
      } catch {
        const range = document.createRange();
        range.selectNodeContents(code);
        window.getSelection().removeAllRanges();
        window.getSelection().addRange(range);
        button.textContent = "Selected";
      }
      setTimeout(() => { button.textContent = "Copy"; }, 1800);
    });
  }

  function ready() {
    labelCode();
  }

  function labelCode() {
    const languages = { py: "Python", python: "Python", sh: "Shell", bash: "Shell",
      yml: "YAML", yaml: "YAML", sql: "SQL", json: "JSON", jsonl: "JSONL",
      toml: "TOML", txt: "Text" };
    const languageLabel = (name, code) => {
      if (code?.dataset.language) return languages[code.dataset.language] || code.dataset.language;
      const extension = name.match(/\.([a-z]+)(?:\b|$)/i)?.[1];
      if (extension && languages[extension.toLowerCase()]) return languages[extension.toLowerCase()];
      if (/json|응답 JSON/i.test(name)) return "JSON";
      if (/python|\.py|검색 경로가 빠진 선언/i.test(name)) return "Python";
      return "Text";
    };
    for (const head of ui.container.querySelectorAll(".snip-head")) {
      const pre = head.nextElementSibling;
      if (!pre) continue;
      pre.tabIndex = 0;
      const name = head.querySelector("span").textContent.trim();
      const label = languageLabel(name, pre);
      if (label.toLowerCase() !== name.toLowerCase()) {
        head.querySelector("button").before(element("span", "docs-code-lang notranslate", label));
      }
    }
    for (const panel of ui.container.querySelectorAll(".codepanel")) {
      for (const pane of panel.querySelectorAll("pre[data-pane]")) pane.tabIndex = 0;
      const tools = panel.querySelector(".tabs-row");
      if (!tools) continue;
      const badge = element("span", "docs-panel-lang notranslate");
      tools.append(badge);
      const update = () => {
        const pane = panel.querySelector("pre[data-pane].on");
        badge.textContent = pane ? languageLabel(pane.dataset.pane, pane) : "";
      };
      update();
      for (const pane of panel.querySelectorAll("pre[data-pane]")) {
        new MutationObserver(update).observe(pane, { attributes: true, attributeFilter: ["class"] });
      }
    }
  }

  window.motifDocs = { init, ready, parseRoute, onRoute };
})();
