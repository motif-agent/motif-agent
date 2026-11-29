(() => {
  const root = document.documentElement;
  const home = document.getElementById("project-home");
  const docs = document.getElementById("documentation");
  const source = document.getElementById("documentation-source");

  function openRoute(event) {
    const hash = location.hash;
    const isHome = root.isProjectHome();
    const changedPage = root.dataset.page !== (isHome ? "home" : "docs");
    root.dataset.page = isHome ? "home" : "docs";

    if (!isHome && source.isConnected) {
      const fragment = source.content.cloneNode(true);
      const scripts = [...fragment.querySelectorAll("script")];
      docs.append(fragment);
      window.motifDocs.init(docs);
      for (const original of scripts) {
        if (original.type && original.type !== "text/javascript") continue;
        const script = document.createElement("script");
        script.textContent = original.textContent;
        original.replaceWith(script);
      }
      source.remove();
      window.motifDocs.ready();
      const skip = docs.querySelector('.skip[href="#main"]');
      skip.addEventListener("click", (event) => {
        event.preventDefault();
        docs.querySelector("#main").focus();
      });
    }

    if (isHome) root.lang = "en";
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
      caption: "A permitted call can run. The gate releases the output after the required verification passes.",
    },
    deny: {
      call: "Denied", receipt: "Receipt / PASS", result: "Released",
      event: "operation.denied / verification.completed / release.decided",
      caption: "The denied call receives no Permit and its adapter never runs. If the application handles the denial and proposes a fallback, the gate evaluates that output separately. Here the fallback passes.",
    },
    block: {
      call: "Authorized", receipt: "Receipt / FAIL", result: "Blocked",
      event: "operation.authorized / verification.completed / release.decided",
      caption: "The authorized call can run, but the proposed output fails required verification. The gate withholds that output. The release decision does not undo a tool effect.",
    },
  };

  const diagram = home.querySelector(".home-runtime");
  const options = diagram.querySelectorAll("button[data-scenario]");
  for (const option of options) {
    option.addEventListener("click", () => {
      const key = option.dataset.scenario;
      const state = scenarios[key];
      diagram.dataset.scenario = key;
      for (const button of options) {
        button.setAttribute("aria-pressed", String(button === option));
      }
      for (const field of ["call", "receipt", "result", "event"]) {
        for (const label of diagram.querySelectorAll(`[data-runtime-${field}]`)) {
          label.textContent = state[field];
        }
      }
      diagram.querySelector("figcaption").textContent = state.caption;
    });
  }

  const copy = document.getElementById("home-copy");
  const code = document.getElementById("home-demo-code");
  const status = document.getElementById("home-copy-status");
  let reset;
  copy.addEventListener("click", async () => {
    clearTimeout(reset);
    try {
      await navigator.clipboard.writeText(code.textContent);
      copy.textContent = "Copied";
      status.textContent = "Python example copied to clipboard.";
    } catch {
      const selection = window.getSelection();
      const range = document.createRange();
      range.selectNodeContents(code);
      selection.removeAllRanges();
      selection.addRange(range);
      copy.textContent = "Selected";
      status.textContent = "Python example selected. Use your keyboard to copy it.";
    }
    reset = setTimeout(() => {
      copy.textContent = "Copy";
      status.textContent = "";
    }, 2200);
  });

  window.addEventListener("hashchange", openRoute);
  openRoute();
})();
