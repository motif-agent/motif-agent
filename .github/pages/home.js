(() => {
  const root = document.documentElement;
  const home = document.getElementById("project-home");
  const docs = document.getElementById("documentation");
  const source = document.getElementById("documentation-source");
  const languageButton = home.querySelector("#home-language");
  const themeButton = home.querySelector("#home-theme");
  const header = home.querySelector(".home-header");
  const menuButton = header.querySelector(".home-menu-toggle");
  const navigation = header.querySelector(".home-nav");
  const narrow = matchMedia("(max-width: 760px)");

  function closeNavigation(restoreFocus = false) {
    menuButton.setAttribute("aria-expanded", "false");
    if (restoreFocus) menuButton.focus();
  }

  menuButton.addEventListener("click", () => {
    const open = menuButton.getAttribute("aria-expanded") === "true";
    menuButton.setAttribute("aria-expanded", String(!open));
  });
  navigation.addEventListener("click", (event) => {
    const link = event.target.closest("a");
    if (link) closeNavigation(narrow.matches && link.hash === location.hash);
  });
  header.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && menuButton.getAttribute("aria-expanded") === "true") {
      closeNavigation(true);
    }
  });
  narrow.addEventListener("change", () => {
    closeNavigation(narrow.matches && navigation.contains(document.activeElement));
  });
  const translations = [...home.querySelectorAll("[data-ko]")].map((node) => [node, node.textContent]);
  const labels = [...home.querySelectorAll("[data-ko-label]")].map((node) => [node, node.getAttribute("aria-label")]);
  let language = "en";
  try {
    if (localStorage.getItem("guide-lang") === "ko") language = "ko";
  } catch {}

  const tr = (en, ko) => language === "ko" ? ko : en;

  function openRoute(event) {
    const hash = location.hash;
    const isHome = root.isProjectHome();
    closeNavigation();
    const changedPage = root.dataset.page !== (isHome ? "home" : "docs");
    root.dataset.page = isHome ? "home" : "docs";

    if (!isHome && source.isConnected) {
      const fragment = source.content.cloneNode(true);
      // Cloned template scripts run as soon as they are inserted. Hold them back
      // so each runs exactly once, after the docs shell is initialized.
      const pending = [];
      for (const original of fragment.querySelectorAll("script")) {
        if (original.type && original.type !== "text/javascript") continue;
        const marker = document.createComment("");
        original.replaceWith(marker);
        pending.push([marker, original.textContent]);
      }
      docs.append(fragment);
      window.motifDocs.init(docs);
      for (const [marker, text] of pending) {
        const script = document.createElement("script");
        script.textContent = text;
        marker.replaceWith(script);
      }
      source.remove();
      const skip = docs.querySelector('.skip[href="#main"]');
      skip.addEventListener("click", (event) => {
        event.preventDefault();
        docs.querySelector("#main").focus();
      });
    }

    if (isHome) {
      language = window.LANG || language;
      renderPreferences();
    }
    else if (window.LANG) root.lang = window.LANG;

    if (!isHome && event && changedPage) docs.querySelector("#main").focus({ preventScroll: true });

    // The guide's hash handler scrolls to the top. Restore a landing anchor
    // after both route handlers have run.
    if (isHome) {
      requestAnimationFrame(() => {
        if (location.hash !== hash) return;
        const target = home.querySelector(hash === "#home-start" ? "#home-start" :
          hash === "#home-main" ? "#home-main" : "main");
        if (hash === "#home-start" || hash === "#home-main") {
          target.focus({ preventScroll: true });
          target.scrollIntoView();
        } else if (hash === "#home" || changedPage) {
          if (event && changedPage) target.focus({ preventScroll: true });
          window.scrollTo(0, 0);
        }
      });
    }
  }

  const scenarios = {
    release: {
      call: "Authorized", receipt: "Receipt / PASS", result: "Released",
      event: "operation.authorized / verification.completed / release.decided",
      ko: {
        call: "승인됨", result: "송출됨",
        caption: "승인된 호출을 실행합니다. 필수 검증을 통과하면 게이트에서 결과 송출을 허용합니다.",
      },
      caption: "A permitted call can run. The gate releases the output after the required verification passes.",
    },
    deny: {
      call: "Denied", receipt: "Receipt / PASS", result: "Released",
      event: "operation.denied / verification.completed / release.decided",
      ko: {
        call: "거부됨", result: "송출됨",
        caption: "거부된 호출에는 Permit이 발급되지 않아 어댑터가 실행되지 않습니다. 애플리케이션이 대체 결과를 제출하면 게이트가 별도로 평가합니다. 이 경우 대체 결과가 검증을 통과했습니다.",
      },
      caption: "The denied call receives no Permit and its adapter never runs. If the application handles the denial and proposes a fallback, the gate evaluates that output separately. Here the fallback passes.",
    },
    block: {
      call: "Authorized", receipt: "Receipt / FAIL", result: "Blocked",
      event: "operation.authorized / verification.completed / release.decided",
      ko: {
        call: "승인됨", result: "차단됨",
        caption: "승인된 호출은 실행되지만 후보 결과가 필수 검증에 실패해 송출이 차단됩니다. 이미 발생한 도구 효과는 그대로 남습니다.",
      },
      caption: "The authorized call can run, but the proposed output fails required verification. The gate withholds that output. The release decision does not undo a tool effect.",
    },
  };

  const diagram = home.querySelector(".home-runtime");
  const options = diagram.querySelectorAll("button[data-scenario]");
  const reduceMotion = matchMedia("(prefers-reduced-motion: reduce)");
  const eventLabels = diagram.querySelectorAll("[data-runtime-event]");
  let traceTimer;

  // Reveal the audit events one at a time so the order of decisions is visible.
  // With reduced motion the complete trace is shown at once.
  function showTrace(text) {
    clearInterval(traceTimer);
    const steps = text.split(" / ");
    const render = (count) => {
      for (const label of eventLabels) label.textContent = steps.slice(0, count).join(" / ");
    };
    if (reduceMotion.matches) return render(steps.length);
    let count = 0;
    render(count = 1);
    traceTimer = setInterval(() => {
      render(++count);
      if (count >= steps.length) clearInterval(traceTimer);
    }, 280);
  }

  function setScenario(key, animate = true) {
    const scenario = scenarios[key];
    const state = language === "ko" ? { ...scenario, ...scenario.ko } : scenario;
    diagram.dataset.scenario = key;
    for (const button of options) {
      button.setAttribute("aria-pressed", String(button.dataset.scenario === key));
    }
    for (const field of ["call", "receipt", "result"]) {
      for (const label of diagram.querySelectorAll(`[data-runtime-${field}]`)) {
        label.textContent = state[field];
      }
    }
    if (animate) showTrace(state.event);
    diagram.querySelector("figcaption").textContent = state.caption;
  }

  for (const option of options) {
    option.addEventListener("click", () => setScenario(option.dataset.scenario));
  }

  // Play the trace once when the diagram first scrolls into view.
  if ("IntersectionObserver" in window) {
    const seen = new IntersectionObserver((entries) => {
      if (!entries.some((entry) => entry.isIntersecting)) return;
      seen.disconnect();
      showTrace(scenarios[diagram.dataset.scenario].event);
    }, { threshold: 0.6 });
    seen.observe(diagram);
  }

  const copy = document.getElementById("home-copy");
  const code = document.getElementById("home-demo-code");
  const status = document.getElementById("home-copy-status");
  let reset;
  copy.addEventListener("click", async () => {
    clearTimeout(reset);
    try {
      await navigator.clipboard.writeText(code.textContent);
      copy.textContent = tr("Copied", "복사됨");
      status.textContent = tr("Python example copied to clipboard.", "Python 예제를 클립보드에 복사했습니다.");
    } catch {
      const selection = window.getSelection();
      const range = document.createRange();
      range.selectNodeContents(code);
      selection.removeAllRanges();
      selection.addRange(range);
      copy.textContent = tr("Selected", "선택됨");
      status.textContent = tr("Python example selected. Use your keyboard to copy it.", "Python 예제를 선택했습니다. 키보드 단축키로 복사하세요.");
    }
    reset = setTimeout(() => {
      copy.textContent = tr("Copy", "복사");
      status.textContent = "";
    }, 2200);
  });

  function renderTheme() {
    themeButton.setAttribute("aria-pressed", String(root.dataset.theme === "dark"));
    const label = tr("Dark mode", "다크 모드");
    themeButton.setAttribute("aria-label", label);
    themeButton.title = label;
  }

  function renderPreferences() {
    root.lang = home.lang = language;
    document.title = tr("Motif — Runtime for Python agents", "Motif — Python 에이전트 런타임");
    for (const [node, en] of translations) node.textContent = tr(en, node.dataset.ko);
    for (const [node, en] of labels) node.setAttribute("aria-label", tr(en, node.dataset.koLabel));
    const label = tr("한국어로 전환", "Switch to English");
    languageButton.textContent = tr("한국어", "English");
    languageButton.lang = tr("ko", "en");
    languageButton.setAttribute("aria-label", label);
    languageButton.title = label;
    renderTheme();
    setScenario(diagram.dataset.scenario, false);
  }

  languageButton.addEventListener("click", () => {
    language = tr("ko", "en");
    if (window.setLang) window.setLang(language);
    else {
      try { localStorage.setItem("guide-lang", language); } catch {}
    }
    renderPreferences();
  });
  themeButton.addEventListener("click", () => {
    root.dataset.theme = root.dataset.theme === "dark" ? "light" : "dark";
    try { localStorage.setItem("guide-theme", root.dataset.theme); } catch {}
    renderTheme();
  });

  window.addEventListener("hashchange", openRoute);
  openRoute();
})();
