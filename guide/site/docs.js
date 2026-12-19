(() => {
  const { categories, project } = JSON.parse(document.getElementById("docs-catalog").textContent);
  const pages = new Map();
  const ui = {};
  let currentLang, activeView, scrollFrame, searchEntries, searchLanguage;
  const repo = "https://github.com/motif-agent/motif-agent";
  const related = {
    "getting-started": ["first-policy", "first-verification"],
    "first-policy": ["first-verification", "mediation"], "first-verification": ["integration", "verification"],
    configuration: ["production", "api"], "integration": ["mediation", "production", "blocks"],
    "production": ["architecture", "effects", "audit"], "troubleshooting": ["effects", "verification", "audit"],
    "architecture": ["mediation", "verification", "production"], "mediation": ["integration", "effects"],
    "verification": ["getting-started", "api", "troubleshooting"], "effects": ["production", "troubleshooting"],
    audit: ["troubleshooting", "production"], "connect-model": ["integration", "testing"],
    testing: ["integration", "effects"], packs: ["blocks", "configuration"], glossary: ["architecture", "api"], "api": ["integration", "blocks"], blocks: ["integration", "api"],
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
    try { anchor = decodeURIComponent(raw); } catch {}
    if (id === "home") return { page: id, anchor };
    return window.resolveDocRoute(id, anchor);
  }

  function sectionTargets(view) {
    const intro = view.querySelector(".tut-text");
    if (intro) return [...intro.querySelectorAll("ol.steps > li, .checkpoint, .recap")];
    return [...view.querySelectorAll("h2, h3")].filter((node) => !node.closest("details, .docs-page-end"));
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
    const groups = [...categories, { en: "Project", ko: "프로젝트", links: project }];
    for (const category of groups) {
      const group = element("details", "docs-nav-group");
      group.dataset.category = category.en;
      group.open = category === categories[0];
      group.append(element("summary", "", tr(category.en, category.ko)));
      const list = element("ul");
      for (const item of category.items || category.links) {
        const li = element("li");
        const a = link(tr(item.en, item.ko), item.id ? hash(item.id) : item.href, "nav-link");
        if (item.id) a.dataset.v = item.id;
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
    ui.sidebarTitle.textContent = tr("Documentation", "문서");
    ui.drawerClose.setAttribute("aria-label", tr("Close menu", "메뉴 닫기"));
    ui.drawerClose.title = ui.drawerClose.getAttribute("aria-label");
    ui.globalLinks.setAttribute("aria-label", tr("Project navigation", "프로젝트 탐색"));
    ui.globalLinks.firstElementChild.textContent = tr("Documentation", "문서");
    ui.globalLinks.lastElementChild.textContent = tr("Runtime", "런타임");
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
      const anchor = id.slice(page.length + 3);
      const li = element("li", target.matches("h3") ? "docs-toc-sub" : "");
      li.append(link(sectionLabel(target, index), hash(page, anchor)));
      li.firstChild.dataset.anchor = id;
      if (target.matches("h2, h3") && !target.querySelector(".docs-heading-link")) {
        const permalink = link("", hash(page, anchor), "docs-heading-link");
        permalink.setAttribute("aria-label", tr("Link to ", "섹션 링크 ") + sectionLabel(target, index));
        target.append(permalink);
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
    const ids = related[id] || [];
    if (ids.length) {
      const nav = element("nav", "docs-related");
      const label = tr("Related documents", "관련 문서");
      nav.setAttribute("aria-label", label);
      nav.append(element("strong", "", label), ...ids.map((item) => link(title(item), hash(item))));
      footer.append(nav);
    }
    const order = categories.flatMap((category) => category.items.map((item) => item.id));
    const at = order.indexOf(id);
    if (at >= 0) {
      const pager = element("nav", "docs-pager");
      pager.setAttribute("aria-label", tr("Previous and next page", "이전·다음 문서"));
      const step = (target, label, className) => {
        const a = link("", hash(target), className);
        a.append(element("span", "docs-pager-label", label), element("span", "docs-pager-title", title(target)));
        return a;
      };
      if (at > 0) pager.append(step(order[at - 1], tr("Previous", "이전"), "docs-pager-prev"));
      if (at < order.length - 1) pager.append(step(order[at + 1], tr("Next", "다음"), "docs-pager-next"));
      footer.append(pager);
    }
    footer.append(link(tr("Edit on GitHub ↗", "GitHub에서 편집 ↗"), repo + "/edit/main/" + meta.source.replace("{lang}", tr("en", "ko")), "docs-edit"));
    view.append(footer);
  }

  function onRoute(view) {
    if (!ui.main) {
      activeView = undefined;
      document.title = "Tystio — Runtime for Python agents";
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
    const activeLink = [...ui.nav.querySelectorAll("[data-v]")].find((a) => a.dataset.v === page);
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
      document.title = title(page) + " · tystio-agent";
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
        if (node.closest(".toc, .docs-page-end")) continue;
        if (targets.has(node)) {
          entry = { id, anchor: node.id.slice(id.length + 3), label: sectionLabel(node, targets.get(node)), body: "", meta };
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
    ui.searchButton.innerHTML = '<svg viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><circle cx="10.8" cy="10.8" r="5.8"/><path d="m15 15 4 4"/></svg>';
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
      if (event.key === "Escape") { event.preventDefault(); ui.dialog.close(); return; }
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
    ui.drawerClose.innerHTML = '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><path d="m6 6 12 12M18 6 6 18"/></svg>';
    ui.sidebarTitle = element("strong", "docs-sidebar-title notranslate");
    ui.sidebarTitle.id = "docs-sidebar-title";
    const header = element("div", "docs-sidebar-header");
    header.append(ui.sidebarTitle, ui.drawerClose);
    ui.sidebar.prepend(header);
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
        ui.sidebar.setAttribute("aria-labelledby", ui.sidebarTitle.id);
        if (!wasOpen && !ui.dialog.open) ui.drawerClose.focus();
      } else {
        ui.sidebar.removeAttribute("role");
        ui.sidebar.removeAttribute("aria-modal");
        ui.sidebar.removeAttribute("aria-labelledby");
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
    ui.globalLinks = element("nav", "docs-global-links notranslate");
    ui.globalLinks.append(link("Documentation", "#getting-started"), link("Runtime", "#architecture"));
    ui.bar.querySelector(".crumb").hidden = true;
    ui.bar.firstElementChild.append(brand, ui.globalLinks);
    container.prepend(ui.bar);
    ui.outline = element("div", "docs-outline docs-actions notranslate");
    ui.topButton = element("button", "docs-top-button");
    ui.topButton.type = "button";
    ui.topButton.hidden = true;
    ui.topButton.innerHTML = '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><path d="M12 19V5m-6 6 6-6 6 6"/></svg>';
    ui.topButton.addEventListener("click", () => {
      toggleOutline(false, false);
      const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
      window.scrollTo({ top: 0, behavior: calm ? "auto" : "smooth" });
      activeView?.querySelector("h1")?.focus({ preventScroll: true });
    });
    ui.outlineButton = element("button", "docs-toc-button");
    ui.outlineButton.type = "button";
    ui.outlineButton.setAttribute("aria-expanded", "false");
    ui.outlineButton.setAttribute("aria-controls", "docs-toc-panel");
    ui.outlineButton.innerHTML = '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><path d="M8 6h12M8 12h12M8 18h12M4 6h1m-1 6h1m-1 6h1"/></svg>';
    ui.outlineSummary = element("span");
    ui.outlineButton.append(ui.outlineSummary);
    ui.outlinePanel = element("nav", "docs-toc-panel");
    ui.outlinePanel.id = "docs-toc-panel";
    ui.outlinePanel.hidden = true;
    ui.outlineList = element("ol");
    ui.outlinePanel.append(ui.outlineList);
    ui.outline.append(ui.outlinePanel, ui.topButton, ui.outlineButton);
    ui.main.prepend(ui.crumb, ui.outline);
    setupOutline();
    window.addEventListener("scroll", () => {
      if (!activeView || scrollFrame) return;
      scrollFrame = requestAnimationFrame(() => { scrollFrame = null; scrollspy(); });
    }, { passive: true });

    for (const category of categories) {
      for (const item of category.items) {
        pages.set(item.id, { titles: [item.en, item.ko], category: [category.en, category.ko], source: item.source });
      }
    }
    setupSearch();
    setupDrawer();
  }

  window.tystioDocs = { init, parseRoute, onRoute };
})();
