(function () {
  var NS = "http://www.w3.org/2000/svg";
  var layer = null, PFX = "";
  var clamp = function (v, a, b) { a = a === undefined ? 0 : a; b = b === undefined ? 1 : b; return Math.max(a, Math.min(b, v)); };
  var ease = function (p) { return p < .5 ? 2 * p * p : 1 - Math.pow(-2 * p + 2, 2) / 2; };

  function el(tag, attrs, parent) {
    var node = document.createElementNS(NS, tag);
    Object.keys(attrs || {}).forEach(function (k) { node.setAttribute(k, attrs[k]); });
    if (parent) parent.appendChild(node);
    return node;
  }
  function text(parent, x, y, str, cls, anchor) {
    var t = el("text", { x: x, y: y, "class": cls || "", "text-anchor": anchor || "start" }, parent);
    t.textContent = tr(str);
    return t;
  }
  function box(parent, x, y, w, h, title, sub, variant, center) {
    var g = el("g", { "class": "node " + (variant || "") }, parent);
    el("rect", { "class": "box", x: x, y: y, width: w, height: h, rx: 7 }, g);
    var tx = center ? x + w / 2 : x + 16;
    var anchor = center ? "middle" : "start";
    var titleY = sub ? y + h / 2 - 4 : y + h / 2 + 5;
    var titleEl = text(g, tx, titleY, title, "t-title", anchor);
    var subEl = sub ? text(g, tx, y + h / 2 + 16, sub, "t-sub", anchor) : null;
    return { g: g, x: x, y: y, w: w, h: h, cx: x + w / 2, cy: y + h / 2, titleEl: titleEl, subEl: subEl };
  }
  function chip(parent, x, y, str, variant) {
    var g = el("g", { "class": "chip " + (variant || "") }, parent);
    var w = Math.max(40, Array.from(str).reduce(function (a, c) { return a + (c.charCodeAt(0) > 255 ? 12 : 7.1); }, 0) + 20);
    el("rect", { x: x, y: y - 14, width: w, height: 22, rx: 11 }, g);
    text(g, x + w / 2, y + 1, str, "", "middle");
    return g;
  }
  function path(parent, d, cls, marker) {
    var p = el("path", { d: d, "class": cls }, parent);
    if (marker) p.setAttribute("marker-end", "url(#" + PFX + marker + ")");
    return p;
  }

  function Timeline() {
    var tracks = [];
    return {
      tracks: tracks,
      fade: function (node, at, dur) {
        dur = dur === undefined ? .5 : dur;
        var target = node.g || node;
        target.style.opacity = 0;
        tracks.push(function (t) { target.style.opacity = ease(clamp((t - at) / dur)); });
        return node;
      },
      draw: function (p, at, dur) {
        dur = dur === undefined ? .8 : dur;
        var len = p.getTotalLength();
        var dash = p.classList.contains("dash");
        tracks.push(function (t) {
          var k = ease(clamp((t - at) / dur));
          if (dash) { p.style.opacity = k; return; }
          p.style.strokeDasharray = len;
          p.style.strokeDashoffset = len * (1 - k);
          p.style.opacity = k > 0 ? 1 : 0;
        });
        return p;
      },
      packet: function (p, at, dur, cls, opts) {
        opts = opts || {};
        var len = p.getTotalLength();
        var halo = opts.halo ? el("circle", { r: 13, "class": "halo" }, layer) : null;
        var dot = el("circle", { r: opts.r || 6, "class": "pkt " + (cls || "") }, layer);
        var state = { pt: null };
        tracks.push(function (t) {
          var raw = (t - at) / dur;
          var hold = opts.hold || 0;
          if (raw < 0 || t > at + dur + hold) {
            dot.style.opacity = 0; if (halo) halo.style.opacity = 0; state.pt = null; return;
          }
          var k = opts.linear ? clamp(raw) : ease(clamp(raw));
          var pt = p.getPointAtLength(len * k);
          dot.setAttribute("cx", pt.x); dot.setAttribute("cy", pt.y); dot.style.opacity = 1;
          if (halo) { halo.setAttribute("cx", pt.x); halo.setAttribute("cy", pt.y); halo.style.opacity = .18; }
          state.pt = pt;
        });
        return state;
      },
      hot: function (node, from, to, cls) {
        cls = cls || "hot";
        var target = node.g || node;
        tracks.push(function (t) { target.classList.toggle(cls, t >= from && t < to); });
      },
      on: function (fn) { tracks.push(fn); }
    };
  }
  var inside = function (pt, n) { return pt && pt.x >= n.x && pt.x <= n.x + n.w && pt.y >= n.y - 4 && pt.y <= n.y + n.h + 4; };

  var SCENES = [
    {
      title: "계층과 의존 방향",
      lead: "motif.agent.core는 표준 라이브러리만 쓰는 통제 계약입니다. motif.agent.sdk·motif.agent.ext·motif.agent.bridge가 core 위에 서고, 표준 블록은 공개 SDK만, 예제는 SDK·블록·확장만 가져옵니다. 의존은 아래로만 흐르며 tests/conformance가 소스 AST로 이 방향을 고정합니다.",
      refs: ["src/motif/agent/core/", "src/motif/agent/sdk/", "src/motif/agent/ext/ · src/motif/agent/bridge/", "src/motif/agent/blocks/", "motif-viewer/", "tests/conformance/test_architecture_fitness.py"],
      dur: 10,
      build: function (T) {
        var core = box(layer, 60, 410, 640, 84, "motif.agent.core", "중재 커널 · 정책 번들 · Receipt·송출 게이트 · 실행 수명주기", "core");
        var coreChip = chip(layer, 560, 432, "표준 라이브러리만");
        var sdk = box(layer, 60, 280, 300, 74, "motif.agent.sdk", "Runtime · Context · 데코레이터");
        var ext = box(layer, 380, 280, 150, 74, "motif.agent.ext", "서명 · 영속 · 감사 · 분석");
        var bridge = box(layer, 550, 280, 150, 74, "motif.agent.bridge", "전송 · 프록시 · 도구");
        var blocks = box(layer, 60, 160, 640, 70, "motif.agent.blocks", "표준 블록 22종 · block.py / service.py / verifiers.py · 프로바이더는 repository");
        var examples = box(layer, 60, 40, 640, 70, "examples/", "chat · verified_rag · partial_rag · support_router · rate_agent · deploy");
        var viewer = box(layer, 770, 40, 200, 70, "motif.viewer", "독립 패키지 · 매니페스트");
        var outside = box(layer, 770, 280, 200, 74, "공급자 SDK", "Anthropic · OpenAI · LangChain …");
        [core, sdk, ext, bridge, blocks, examples].forEach(function (n, i) { T.fade(n, .1 + (i < 1 ? 0 : i < 4 ? .6 + (i - 1) * .15 : 1.3 + (i - 4) * .3)); });
        T.fade(coreChip, .5);
        T.fade(viewer, 2.0); T.fade(outside, 2.2);
        var deps = [
          path(layer, "M380,110 L380,158", "dep", "ah"),
          path(layer, "M210,230 L210,278", "dep", "ah"),
          path(layer, "M210,354 L210,408", "dep", "ah"),
          path(layer, "M455,354 L455,408", "dep", "ah"),
          path(layer, "M625,354 L625,408", "dep", "ah"),
          path(layer, "M700,64 C740,64 745,64 768,64", "dash", "ah"),
          path(layer, "M770,317 L702,317", "dash", "ah")
        ];
        deps.forEach(function (p, i) { T.draw(p, 2.6 + i * .25, .6); });
        T.fade(text(layer, 735, 128, "한 방향", "t-label", "middle"), 4.2);
        T.fade(text(layer, 736, 336, "이음새", "t-label", "middle"), 4.4);
        var flows = [
          "M380,110 L380,158 L380,200 L210,200 L210,278 L210,408",
          "M210,230 L210,278 L210,408",
          "M455,354 L455,408",
          "M625,354 L625,408",
          "M770,317 L702,317 L625,317 L625,408"
        ].map(function (d) { return path(layer, d, "ghost"); });
        flows.forEach(function (p, i) {
          T.packet(p, 4.6 + i * .45, 1.6);
          T.packet(p, 7.3 + i * .35, 1.6);
        });
        T.hot(core, 5.6, 9.6);
        T.fade(text(layer, 60, 525, "의존은 아래로만 흐릅니다. core와 sdk는 ext를 가져오지 않고, ext·bridge는 sdk를 가져오지 않습니다.", "t-sub"), 5.0);
      }
    },
    {
      title: "모든 길은 커널로",
      lead: "모델 함수, 블록 프로바이더, 공급자 SDK 이음새, LangChain, 우리 도구 중 어느 길로 들어와도 관리 대상 호출은 같은 중재 커널을 지나고, 호출마다 감사 이벤트가 남습니다.",
      refs: ["src/motif/agent/core/kernel.py", "src/motif/agent/sdk/runtime.py", "src/motif/agent/bridge/transport.py · proxy.py · tools.py", "src/motif/agent/ext/langchain.py", "src/motif/agent/sdk/audit.py"],
      dur: 11,
      build: function (T) {
        var entries = [
          ["Runtime.development", "models={이름: 함수}"],
          ["blocks 프로바이더", "모델 · 검색 · 마스터 · SQL"],
          ["motif.agent.bridge", "HTTP 전송 · 프록시 · 도구 이음새"],
          ["ext.langchain", "LangChain · LangGraph"],
          ["@register · ctx.call", "우리 도구"]
        ].map(function (e, i) { return box(layer, 30, 40 + i * 94, 250, 66, e[0], e[1]); });
        var kernel = box(layer, 400, 150, 200, 240, "Kernel", "", "core", true);
        kernel.titleEl.setAttribute("y", 200);
        text(kernel.g, 500, 240, "authorize → Permit", "t-label", "middle");
        text(kernel.g, 500, 266, "execute → adapter", "t-label", "middle");
        text(kernel.g, 500, 310, "기본 거부", "t-sub", "middle");
        text(kernel.g, 500, 330, "Permit 1회 사용", "t-sub", "middle");
        var outs = [
          ["MODEL_CALL", "모델 어댑터"],
          ["TOOL_CALL", "도구 어댑터 + 효과 저널"],
          ["INVOKE", "조회 어댑터"],
          ["RELEASE", "송출 게이트 · Receipt 재확인"]
        ].map(function (e, i) { return box(layer, 720, 50 + i * 112, 250, 70, e[0], e[1]); });
        var audit = box(layer, 400, 450, 200, 60, "AuditSink", "감사 이벤트 · 기록 실패 시 닫힘");
        entries.forEach(function (n, i) { T.fade(n, .1 + i * .15); });
        T.fade(kernel, .5);
        outs.forEach(function (n, i) { T.fade(n, .9 + i * .15); });
        T.fade(audit, 1.3);
        var ins = entries.map(function (n) { return path(layer, "M280," + n.cy + " C340," + n.cy + " 340,270 398,270", "wire", "ah-soft"); });
        var outsW = outs.map(function (n) { return path(layer, "M600,270 C660,270 660," + n.cy + " 718," + n.cy, "wire", "ah-soft"); });
        var auditW = path(layer, "M500,390 L500,448", "wire", "ah-soft");
        ins.forEach(function (p, i) { T.draw(p, .8 + i * .1, .7); });
        outsW.forEach(function (p, i) { T.draw(p, 1.3 + i * .1, .7); });
        T.draw(auditW, 1.6, .5);
        var routeOf = [0, 2, 0, 1, 1];
        var routes = entries.map(function (n, i) { return path(layer, "M280," + n.cy + " C340," + n.cy + " 340,270 400,270 L600,270 C660,270 660," + outs[routeOf[i]].cy + " 720," + outs[routeOf[i]].cy, "ghost"); });
        var releases = entries.map(function (n) { return path(layer, "M280," + n.cy + " C340," + n.cy + " 340,270 400,270 L600,270 C660,270 660," + outs[3].cy + " 720," + outs[3].cy, "ghost"); });
        var auditP = path(layer, "M500,390 L500,450", "ghost");
        var states = [];
        routes.forEach(function (p, i) { states.push(T.packet(p, 2.2 + i * .7, 2.4, "", { halo: true })); });
        releases.forEach(function (p, i) { states.push(T.packet(p, 6.2 + i * .45, 2.4, "pass")); });
        for (var k = 0; k < 9; k++) T.packet(auditP, 3.0 + k * .8, .6, "audit", { r: 4 });
        T.on(function (t) {
          kernel.g.classList.toggle("hot", states.some(function (s) { return inside(s.pt, kernel); }));
          outs.forEach(function (o) { o.g.classList.toggle("hot", states.some(function (s) { return s.pt && Math.abs(s.pt.x - 720) < 6 && Math.abs(s.pt.y - o.cy) < 8; })); });
          audit.g.classList.toggle("hot", t > 3 && t < 10 && ((t - 3) % .8) > .5);
        });
      }
    },
    {
      title: "커널 안: authorize → execute",
      lead: "authorize는 경로 바인딩, 정책 규칙, 열린 실행을 확인한 뒤 1회용 Permit을 발급합니다. execute는 Permit을 소비하고 만료·바인딩·payload 다이제스트를 다시 확인한 다음 실행 가드를 지나야 어댑터를 부릅니다. 하나라도 어긋나면 MediationDenied와 사유 코드로 거부합니다.",
      refs: ["src/motif/agent/core/kernel.py:153 · authorize", "src/motif/agent/core/kernel.py:179 · execute", "src/motif/agent/core/kernel.py:225 · _consume", "src/motif/agent/core/run_identity.py"],
      dur: 14,
      build: function (T) {
        var row1 = [["경로 바인딩", "미등록 → 거부"], ["정책 규칙", "rule(operation)"], ["열린 실행", "run_id 확인"], ["Permit 발급", "token · TTL · 상한"]];
        var row2 = [["Permit 소비", "한 번만"], ["재확인", "만료 · 바인딩 · digest"], ["실행 가드", "execution guard"], ["어댑터 디스패치", "adapter(content, op)"]];
        var main = path(layer, "M10,150 L945,150 C985,150 985,250 945,250 L45,250 C5,250 5,350 45,350 L945,350", "wire");
        T.draw(main, 1.0, 1.2);
        T.fade(text(layer, 55, 88, "kernel.authorize(operation)", "t-label"), .1);
        T.fade(text(layer, 55, 288, "kernel.execute(permit_id, payload)", "t-label"), .3);
        var a = row1.map(function (r, i) { return box(layer, 55 + i * 230, 105, 200, 90, r[0], r[1]); });
        var e = row2.map(function (r, i) { return box(layer, 55 + i * 230, 305, 200, 90, r[0], r[1]); });
        a.forEach(function (n, i) { T.fade(n, .2 + i * .12); });
        e.forEach(function (n, i) { T.fade(n, .6 + i * .12); });
        e[3].g.classList.add("core");
        var band = el("g", { "class": "band" }, layer);
        el("rect", { x: 55, y: 455, width: 890, height: 50, rx: 8 }, band);
        text(band, 75, 485, "AuditSink", "t-title");
        text(band, 175, 485, "SECURE에서는 기록할 수 없으면 디스패치·송출을 막습니다", "t-sub");
        T.fade(band, 1.2);
        var p1 = T.packet(path(layer, "M10,150 L945,150 C985,150 985,250 945,250 L45,250 C5,250 5,350 45,350 L860,350", "ghost"), 2.0, 6.5, "", { linear: true, halo: true });
        var permitChip = chip(layer, 430, 254, "Permit · 1회용", "signal");
        T.on(function (t) { permitChip.style.opacity = t < 4.2 ? 0 : t < 7.6 ? 1 : clamp(1 - (t - 7.6) / .4); });
        var ok = text(layer, 855, 422, "응답 bytes ✓", "t-pass", "middle");
        T.fade(ok, 8.4, .3);
        T.hot(e[3], 8.4, 9.4, "ok");
        T.packet(path(layer, "M10,150 L155,150 L155,222", "ghost"), 9.0, 1.4, "deny");
        T.fade(chip(layer, 175, 228, "MediationDenied(\"unregistered_operation\")", "deny"), 10.4, .3);
        T.hot(a[0], 9.6, 11.0, "bad");
        T.packet(path(layer, "M45,350 L155,350 L155,425", "ghost"), 11.0, 1.4, "deny");
        T.fade(chip(layer, 175, 430, "permit_unknown_or_consumed", "deny"), 12.4, .3);
        T.hot(e[0], 11.6, 13.2, "bad");
        T.fade(text(layer, 230, 302, "같은 Permit 재사용", "t-small"), 11.0, .3);
        for (var k = 0; k < 6; k++) T.packet(path(layer, "M" + (170 + k * 140) + ",400 L" + (170 + k * 140) + ",456", "ghost"), 2.6 + k * 1.0, .5, "audit", { r: 4 });
        T.on(function () { a.concat(e).forEach(function (n) { n.g.classList.toggle("hot", inside(p1.pt, n)); }); });
      }
    },
    {
      title: "검증과 송출",
      lead: "검증기는 차원마다 서명된 Receipt를 발급합니다. ReleaseGate는 정책이 요구하는 차원을 송출 시점의 값으로 다시 확인합니다. 검증 뒤 값이 바뀌면 다시 검증하고, 실패하면 답변 전체를 막습니다(정책이 허용하면 REVISE). 진단 코드는 ReleaseResult.diagnostics로 돌아옵니다. 차원 이름은 예시입니다.",
      refs: ["src/motif/agent/core/release.py:136 · ReleaseGate", "src/motif/agent/core/receipt.py", "src/motif/agent/sdk/runtime.py:285 · combine_verdicts", "examples/verified_rag_agent.py"],
      dur: 16,
      build: function (T) {
        var value = box(layer, 30, 232, 170, 86, "answer", "ctx.verify → ctx.release");
        var dims = [["citation", "인용 일치"], ["pii", "개인정보 노출"], ["contact", "연락처 규칙"]];
        var ver = dims.map(function (d, i) { return box(layer, 270, 95 + i * 125, 190, 66, d[0], d[1]); });
        var rec = dims.map(function (_, i) { return box(layer, 520, 95 + i * 125, 140, 66, "Receipt", "PASS · 서명"); });
        var gate = box(layer, 700, 160, 150, 230, "ReleaseGate", "", "core", true);
        gate.titleEl.setAttribute("y", 196);
        text(gate.g, 775, 232, "정책 요구", "t-sub", "middle");
        text(gate.g, 775, 250, "AllOf · AnyOf", "t-label", "middle");
        text(gate.g, 775, 284, "서명 · 버전 · 자격", "t-sub", "middle");
        text(gate.g, 775, 318, "송출 값 digest", "t-sub", "middle");
        text(gate.g, 775, 336, "재확인", "t-sub", "middle");
        var outs = [["RELEASE", 150], ["REVISE", 247], ["BLOCK", 344]].map(function (o) { return box(layer, 880, o[1], 100, 56, o[0], "", "", true); });
        T.fade(value, .1);
        ver.forEach(function (n, i) { T.fade(n, .3 + i * .12); });
        T.fade(gate, .8);
        outs.forEach(function (n, i) { T.fade(n, 1.0 + i * .1); });
        rec.forEach(function (n) { n.g.style.opacity = 0; });
        var vw = ver.map(function (n) { return path(layer, "M200,275 C235,275 235," + n.cy + " 268," + n.cy, "wire", "ah-soft"); });
        var rw = ver.map(function (n) { return path(layer, "M460," + n.cy + " L518," + n.cy, "wire", "ah-soft"); });
        var gw = rec.map(function (n) { return path(layer, "M660," + n.cy + " C680," + n.cy + " 680,275 698,275", "wire", "ah-soft"); });
        var ow = outs.map(function (n) { return path(layer, "M850,275 C865,275 865," + n.cy + " 878," + n.cy, "wire", "ah-soft"); });
        vw.concat(rw, gw, ow).forEach(function (p, i) { T.draw(p, .6 + i * .04, .6); });
        vw.forEach(function (p) { T.packet(p, 1.4, 1.0); });
        rec.forEach(function (n, i) { T.on(function (t) { n.g.style.opacity = t < 2.4 + i * .15 ? 0 : clamp((t - 2.4 - i * .15) / .4); }); });
        rec.forEach(function (n, i) { T.hot(n, 2.6 + i * .15, 3.6, "ok"); });
        gw.forEach(function (p) { T.packet(p, 3.4, .9, "pass"); });
        T.hot(gate, 4.3, 5.4);
        T.packet(ow[0], 5.2, .7, "pass");
        T.hot(outs[0], 5.9, 7.4, "ok");
        var sent = chip(layer, 760, 128, "released ✓", "");
        T.on(function (t) { sent.style.opacity = t < 6.0 ? 0 : t < 7.4 ? 1 : clamp(1 - (t - 7.4) / .3); });
        T.on(function (t) {
          var changed = t >= 8.0;
          value.subEl.textContent = changed ? "검증 뒤 값이 바뀜" : "ctx.verify → ctx.release";
          value.titleEl.textContent = changed ? "answer′" : "answer";
          var failed = t >= 12.0;
          rec[0].subEl.textContent = failed ? "FAIL · 서명" : "PASS · 서명";
          rec[0].g.classList.toggle("bad", failed);
        });
        T.hot(value, 8.0, 9.2);
        var reP = path(layer, "M115,318 L115,470 L775,470 L775,392", "wire", "ah-soft");
        T.draw(reP, 8.0, .5);
        T.packet(reP, 8.4, 1.6);
        T.hot(gate, 10.0, 11.0);
        T.fade(chip(layer, 600, 505, "digest 불일치 → 다시 검증", "signal"), 10.0, .3);
        T.draw(path(layer, "M720,160 C680,40 420,40 380,93", "dash", "ah"), 10.4, .4);
        T.packet(path(layer, "M720,160 C680,40 420,40 380,93", "ghost"), 10.6, 1.0, "", { halo: true });
        T.hot(ver[0], 11.4, 12.4);
        T.packet(path(layer, "M460," + ver[0].cy + " L520," + ver[0].cy, "ghost"), 11.6, .4, "deny");
        T.packet(gw[0], 12.2, .9, "deny");
        T.hot(gate, 13.1, 13.8, "bad");
        T.packet(ow[2], 13.6, .7, "deny");
        T.hot(outs[2], 14.3, 16.1, "bad");
        T.fade(chip(layer, 30, 515, "diagnostics: quote_mismatch", "deny"), 14.4, .3);
        T.on(function (t) { if (t >= 8.0) vw.forEach(function (p) { p.style.opacity = .35; }); });
      }
    },
    {
      title: "실행 수명주기",
      lead: "실행의 상태 전이는 I/O 없는 순수 함수 apply(snapshot, event)입니다. 리스가 0일 때만 CLOSING에서 끝나고, 종료 기록에 실패하면 SUSPENDED로 내려가 resume과 RECOVERY를 거쳐 다시 ACTIVE가 됩니다. 단계마다 허용되는 연산은 ALLOWED_OPERATIONS가 정합니다.",
      refs: ["src/motif/agent/core/run_lifecycle.py:112 · apply", "src/motif/agent/core/run_lifecycle.py:39 · ALLOWED_OPERATIONS", "src/motif/agent/sdk/_run_lifecycle.py", "tests/memory/"],
      dur: 15.5,
      build: function (T) {
        var pos = { ACTIVE: [140, 180], CLOSING: [385, 180], CLOSED: [600, 180], SUSPENDED: [385, 400], RECOVERY: [140, 400] };
        var nodes = {};
        Object.keys(pos).forEach(function (name) { nodes[name] = box(layer, pos[name][0] - 75, pos[name][1] - 32, 150, 64, name, "", "", true); });
        Object.keys(nodes).forEach(function (name, i) { T.fade(nodes[name], .1 + i * .12); });
        var edges = {
          close: [path(layer, "M215,180 L308,180", "edge", "ah-soft"), 262, 168],
          end_recorded: [path(layer, "M460,180 L523,180", "edge", "ah-soft"), 492, 140],
          end_not_recorded: [path(layer, "M385,212 L385,366", "edge", "ah-soft"), 395, 290],
          resume: [path(layer, "M310,400 L217,400", "edge", "ah-soft"), 263, 390],
          recovered: [path(layer, "M140,368 L140,214", "edge", "ah-soft"), 150, 290],
          abandon: [path(layer, "M460,400 C560,400 600,330 600,214", "edge", "ah-soft"), 565, 360],
          lease: [path(layer, "M112,148 C90,80 190,80 168,146", "edge", "ah-soft"), 140, 84]
        };
        var labels = { close: "close", end_recorded: "end_recorded", end_not_recorded: "end_not_recorded", resume: "resume", recovered: "recovered", abandon: "abandon", lease: "acquire / release" };
        Object.keys(edges).forEach(function (k, i) {
          var ed = edges[k];
          T.draw(ed[0], .7 + i * .1, .5);
          var anchor = k === "end_not_recorded" || k === "recovered" ? "start" : "middle";
          T.fade(text(layer, ed[1], ed[2], labels[k], "t-label", anchor), 1.0 + i * .1);
        });
        T.fade(text(layer, 395, 308, "leases = 0", "t-small"), 1.6);
        T.fade(text(layer, 492, 202, "leases = 0", "t-small", "middle"), 1.6);
        var panel = el("g", {}, layer);
        el("rect", { x: 705, y: 40, width: 275, height: 470, rx: 8, "class": "pnl" }, panel);
        text(panel, 725, 72, "RunSnapshot", "t-title");
        text(panel, 725, 104, "phase", "t-label");
        var phaseT = text(panel, 725, 136, "ACTIVE", "t-big");
        text(panel, 725, 172, "leases", "t-label");
        var leaseT = text(panel, 725, 204, "0", "t-big");
        text(panel, 725, 240, "event", "t-label");
        var eventT = text(panel, 725, 262, "initial()", "mono");
        eventT.style.fontSize = "13px";
        text(panel, 725, 300, "ALLOWED_OPERATIONS", "t-label");
        var ops = ["model_call", "new_effect", "issue_receipt", "complete_in_flight", "resume", "recover"];
        var allowed = { ACTIVE: ops, CLOSING: ["complete_in_flight"], SUSPENDED: ["resume"], RECOVERY: ["recover", "complete_in_flight"], CLOSED: [] };
        var opRows = ops.map(function (op, i) {
          var d = el("circle", { cx: 731, cy: 324 + i * 28, r: 5, "class": "dot" }, panel);
          var t = text(panel, 746, 328 + i * 28, op, "mono op");
          t.style.fontSize = "12.5px";
          return [op, d, t];
        });
        T.fade(panel, .4);
        var seq = [
          [0, "ACTIVE", 0, "initial()", null],
          [1.6, "ACTIVE", 1, "acquire", "lease"],
          [2.8, "ACTIVE", 2, "acquire", "lease"],
          [4.0, "ACTIVE", 1, "release", "lease"],
          [5.0, "ACTIVE", 0, "release", "lease"],
          [6.2, "CLOSING", 0, "close", "close"],
          [7.6, "SUSPENDED", 0, "end_not_recorded · 감사 기록 실패", "end_not_recorded"],
          [9.2, "RECOVERY", 0, "resume", "resume"],
          [10.6, "ACTIVE", 0, "recovered", "recovered"],
          [12.0, "CLOSING", 0, "close", "close"],
          [13.4, "CLOSED", 0, "end_recorded", "end_recorded"]
        ];
        var token = el("circle", { r: 9, "class": "pkt" }, layer);
        var halo = el("circle", { r: 18, "class": "halo" }, layer);
        T.on(function (t) {
          var i = 0;
          while (i + 1 < seq.length && t >= seq[i + 1][0]) i++;
          var s = seq[i], at = s[0], phase = s[1], edge = s[4];
          var prev = seq[Math.max(0, i - 1)];
          var k = ease(clamp((t - at) / .8));
          var x0 = pos[prev[1]][0], y0 = pos[prev[1]][1], x1 = pos[phase][0], y1 = pos[phase][1];
          var x = x0 + (x1 - x0) * k, y = y0 + (y1 - y0) * k;
          if (edge === "lease" && k < 1) { x = x1; y = y1 - 58 * Math.sin(Math.PI * k); }
          var show = t > .9;
          token.setAttribute("cx", x); token.setAttribute("cy", y); token.style.opacity = show ? 1 : 0;
          halo.setAttribute("cx", x); halo.setAttribute("cy", y); halo.style.opacity = show ? .18 : 0;
          phaseT.textContent = phase; leaseT.textContent = s[2]; eventT.textContent = s[3];
          Object.keys(nodes).forEach(function (name) {
            var n = nodes[name];
            n.g.classList.toggle("hot", name === phase && phase !== "CLOSED");
            n.g.classList.toggle("ok", name === phase && phase === "CLOSED");
            n.g.classList.toggle("bad", name === phase && phase === "SUSPENDED");
          });
          Object.keys(edges).forEach(function (name) { edges[name][0].classList.toggle("hot", name === edge && t - at < 1.1); });
          opRows.forEach(function (r) { var on = allowed[phase].indexOf(r[0]) >= 0; r[1].classList.toggle("on", on); r[2].classList.toggle("on", on); });
        });
        T.fade(text(layer, 30, 500, "apply(snapshot, event)는 I/O가 없어 작은 범위의 모든 순서를 전수 탐색 시험으로 확인합니다.", "t-sub"), 2.0);
      }
    }
  ];

  var reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  var players = [];
  var counter = 0;

  function Player(host) {
    var ids = host.getAttribute("data-scenes").split(",").map(Number);
    var prefix = "mo" + (counter++) + "-";
    host.innerHTML =
      '<div class="mo-stage"><div class="mo-head"><span class="mo-eyebrow">모션 · ' + (ids.length > 1 ? ids.length + "개 장면" : "장면 " + (ids[0] + 1) + "/5") + '</span><b class="mo-title"></b>' +
      '<span class="mo-btns"><button type="button" class="ibtn mo-replay" aria-label="처음부터" title="처음부터">' + ico("restart") + '</button><button type="button" class="ibtn mo-play" aria-label="일시정지" title="일시정지">' + ico("pause") + '</button></span></div>' +
      '<div class="mo-screen"><svg viewBox="0 0 1000 540" role="img"><defs>' +
      '<marker id="' + prefix + 'ah" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="arrow-head" d="M0,0 L10,5 L0,10 z"/></marker>' +
      '<marker id="' + prefix + 'ah-soft" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="arrow-head-soft" d="M0,0 L10,5 L0,10 z"/></marker>' +
      '</defs><g class="mo-layer"></g></svg></div><div class="mo-progress"><i></i></div>' +
      (ids.length > 1 ? '<div class="mo-tabs chips" role="group" aria-label="장면 선택"></div>' : "") +
      '</div>';
    var self = { host: host, ids: ids, prefix: prefix, idx: 0, t: 0, playing: !reduced, visible: false, timeline: null, last: null,
      layer: host.querySelector(".mo-layer"), bar: host.querySelector(".mo-progress i"), btn: host.querySelector(".mo-play") };
    var tabs = host.querySelector(".mo-tabs");
    if (tabs) ids.forEach(function (sid, k) {
      var b = document.createElement("button");
      b.type = "button"; b.className = "chip";
      b.innerHTML = "<i>" + (sid + 1) + "</i>";
      b.appendChild(document.createTextNode(" " + SCENES[sid].title));
      b.addEventListener("click", function () { self.load(k); if (!reduced) self.setPlaying(true); });
      tabs.appendChild(b);
    });
    self.scene = function () { return SCENES[ids[self.idx]]; };
    self.load = function (k) {
      self.idx = k; var sc = self.scene();
      self.t = reduced ? sc.dur : 0;
      self.layer.replaceChildren();
      layer = self.layer; PFX = prefix;
      self.timeline = Timeline();
      sc.build(self.timeline);
      host.querySelector(".mo-title").textContent = tr(sc.title);
      host.querySelector("svg").setAttribute("aria-label", sc.title + ": " + sc.lead);
      if (tabs) tabs.querySelectorAll(".chip").forEach(function (b, j) { b.classList.toggle("on", j === k); b.setAttribute("aria-pressed", String(j === k)); });
      self.render();
    };
    self.render = function () {
      var sc = self.scene();
      var at = Math.min(self.t, sc.dur - .001);
      self.timeline.tracks.forEach(function (fn) { fn(at); });
      self.bar.style.width = (100 * clamp(self.t / sc.dur)) + "%";
    };
    self.setPlaying = function (v) { self.playing = v; setIcon(self.btn, v ? "pause" : "play", v ? "일시정지" : "재생"); self.last = null; };
    self.btn.addEventListener("click", function () {
      if (!self.playing && self.t >= self.scene().dur) self.load(self.idx);
      self.setPlaying(!self.playing);
    });
    host.querySelector(".mo-replay").addEventListener("click", function () { self.load(self.idx); if (!reduced) self.setPlaying(true); });
    self.tick = function (now) {
      if (!self.loaded || !self.playing || !self.visible) { self.last = null; return; }
      if (self.last !== null) self.t += Math.min(.05, (now - self.last) / 1000);
      self.last = now;
      if (self.t >= self.scene().dur + 1.2) self.load(ids.length > 1 ? (self.idx + 1) % ids.length : self.idx);
      else self.render();
    };
    self.loaded = false;
    self.ensure = function () { if (!self.loaded) { self.loaded = true; self.load(0); } };
    return self;
  }

  document.querySelectorAll(".motion[data-scenes]").forEach(function (host) { players.push(Player(host)); });
  if (!players.length) return;
  var io = "IntersectionObserver" in window ? new IntersectionObserver(function (entries) {
    entries.forEach(function (en) {
      var p = players.filter(function (x) { return x.host === en.target; })[0];
      if (!p) return;
      var was = p.visible;
      p.visible = en.isIntersecting;
      if (p.visible) p.ensure();
      if (p.visible && was === false && p.loaded && !reduced && p.t >= p.scene().dur) p.load(p.idx);
    });
  }, { threshold: 0.25 }) : null;
  players.forEach(function (p) { if (io) io.observe(p.host); else { p.visible = true; p.ensure(); } });
  function frame(now) { players.forEach(function (p) { p.tick(now); }); requestAnimationFrame(frame); }
  requestAnimationFrame(frame);
  window.moReload = function () { players.forEach(function (p) { if (p.loaded) p.load(p.idx); }); };
  window.addEventListener("hashchange", function () { players.forEach(function (p) { if (p.loaded && p.host.closest(".view.on") && !reduced) { p.load(p.idx); p.setPlaying(true); } }); });
})();
