/* OxidePM site behaviour: theme, menus, copy buttons, adapter workflow, adapter search, docs filter. */
(function () {
  "use strict";

  var doc = document;
  var root = doc.documentElement;

  function $(sel, ctx) { return (ctx || doc).querySelector(sel); }
  function $$(sel, ctx) { return Array.prototype.slice.call((ctx || doc).querySelectorAll(sel)); }

  /* ---- theme ---- */
  function systemDark() {
    try { return !!(window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches); } catch (e) { return false; }
  }
  function themeNow() {
    var t = root.getAttribute("data-theme");
    if (t !== "dark" && t !== "light") t = systemDark() ? "dark" : "light";
    return t;
  }
  function syncThemeLabels() {
    var dark = themeNow() === "dark";
    var label = dark ? "Switch to light theme" : "Switch to dark theme";
    $$("[data-theme-toggle]").forEach(function (b) {
      b.setAttribute("aria-label", label);
      b.setAttribute("title", label);
    });
  }
  $$("[data-theme-toggle]").forEach(function (b) {
    b.addEventListener("click", function () {
      var next = themeNow() === "dark" ? "light" : "dark";
      root.setAttribute("data-theme", next);
      try { localStorage.setItem("oxidepm-theme", next); } catch (e) {}
      syncThemeLabels();
    });
  });
  syncThemeLabels();

  /* ---- terminal screens that are wider than their box scroll sideways: say so ---- */
  var flagScroll = function () {
    $$(".screen-scroll, .rec-scroll").forEach(function (el) {
      el.classList.toggle("is-scrollable", el.scrollWidth > el.clientWidth + 1);
    });
  };
  flagScroll();
  window.addEventListener("resize", flagScroll);
  window.addEventListener("load", flagScroll);
  if (window.ResizeObserver) {
    var watcher = new ResizeObserver(flagScroll);
    $$(".screen-scroll, .rec-scroll").forEach(function (el) { watcher.observe(el); });
  }

  /* ---- replay a terminal recording (the SVG animations play once) ---- */
  $$("[data-replay]").forEach(function (b) {
    b.addEventListener("click", function () {
      var fig = document.getElementById(b.getAttribute("data-replay"));
      if (!fig) return;
      var stamp = Date.now();
      $$("img", fig).forEach(function (img) {
        img.src = img.getAttribute("src").split("?")[0] + "?r=" + stamp;
      });
    });
  });

  /* ---- recorded event sequence on the demos page ---- */
  $$("[data-event-replay]").forEach(function (panel) {
    var steps = $$("[data-event-step]", panel);
    var controls = $("[data-event-controls]", panel);
    var status = $("[data-event-status]", panel);
    var buttons = {};
    $$("[data-event-action]", controls).forEach(function (button) {
      buttons[button.dataset.eventAction] = button;
    });
    var rate = Number(panel.dataset.rate);
    var minimum = Number(panel.dataset.minStep);
    var shown = 0;
    var timer = null;
    var deadline = 0;
    var remaining = null;

    function update() {
      var ended = shown === steps.length;
      var playing = timer !== null;
      buttons.play.setAttribute("aria-disabled", String(playing || ended));
      buttons.pause.setAttribute("aria-disabled", String(!playing));
      buttons.step.setAttribute("aria-disabled", String(ended));
      buttons.reset.setAttribute("aria-disabled", String(!shown));
      var current = steps[shown - 1];
      status.textContent = current
        ? (ended ? "Replay complete. " : playing ? "Playing. " : "Paused. ")
          + shown + " of " + steps.length + " · " + $("[data-event-label]", current).textContent
        : "Ready to replay.";
    }

    function advance() {
      if (shown) steps[shown - 1].removeAttribute("aria-current");
      steps[shown].setAttribute("aria-current", "step");
      shown += 1;
    }

    function schedule() {
      if (shown === steps.length) return;
      var offset = Number(steps[shown].dataset.eventStep);
      var before = Number(steps[shown - 1].dataset.eventStep);
      var delay = remaining === null ? Math.max(minimum, (offset - before) / rate) : remaining;
      deadline = performance.now() + delay;
      remaining = null;
      timer = setTimeout(function () {
        timer = null;
        advance();
        schedule();
        update();
      }, delay);
    }

    function pause() {
      if (timer === null) return;
      clearTimeout(timer);
      timer = null;
      remaining = Math.max(0, deadline - performance.now());
    }

    buttons.play.addEventListener("click", function () {
      if (timer !== null || shown === steps.length) return;
      if (!shown) advance();
      schedule();
      update();
    });
    buttons.pause.addEventListener("click", function () {
      pause();
      update();
    });
    buttons.step.addEventListener("click", function () {
      if (shown === steps.length) return;
      pause();
      remaining = null;
      advance();
      update();
    });
    buttons.reset.addEventListener("click", function () {
      pause();
      remaining = null;
      if (shown) steps[shown - 1].removeAttribute("aria-current");
      shown = 0;
      update();
    });

    update();
    controls.hidden = false;
    status.hidden = false;
  });

  /* ---- recordings player on the home page: pick a recording, it loops while visible ---- */
  var player = $("[data-player]");
  if (player) {
    var tabs = $$("[role=tab]", player);
    var imgs = $$("[data-player-img]", player);
    var title = $("[data-player-title]", player);
    var current = tabs[0];
    var timer = null;
    var visible = true;
    var play = function () {
      var name = current.getAttribute("data-rec");
      var stamp = Date.now();
      imgs.forEach(function (img) {
        img.removeAttribute("height");
        img.src = "/assets/rec/" + name + "-" + img.getAttribute("data-player-img") + "-animated.svg?r=" + stamp;
        img.alt = "Recording: " + current.querySelector("b").textContent;
      });
      if (title) title.textContent = current.querySelector("b").textContent;
      clearTimeout(timer);
      var reduce = false;
      try { reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches; } catch (e) {}
      if (!reduce) {
        timer = setTimeout(function () { if (visible) play(); else timer = null; },
          (+current.getAttribute("data-secs") || 6) * 1000 + 2500);
      }
    };
    var select = function (tab) {
      current = tab;
      tabs.forEach(function (t) {
        var on = t === tab;
        t.setAttribute("aria-selected", String(on));
        t.tabIndex = on ? 0 : -1;
      });
      play();
    };
    tabs.forEach(function (t, i) {
      t.tabIndex = i === 0 ? 0 : -1;
      t.addEventListener("click", function () { select(t); });
      t.addEventListener("keydown", function (e) {
        var k = e.key, n = null;
        if (k === "ArrowDown" || k === "ArrowRight") n = tabs[(i + 1) % tabs.length];
        if (k === "ArrowUp" || k === "ArrowLeft") n = tabs[(i - 1 + tabs.length) % tabs.length];
        if (n) { e.preventDefault(); n.focus(); select(n); }
      });
    });
    var replay = $("[data-player-replay]", player);
    if (replay) replay.addEventListener("click", play);
    if ("IntersectionObserver" in window) {
      new IntersectionObserver(function (entries) {
        visible = entries[0].isIntersecting;
        if (visible && timer === null) play();
      }).observe(player);
    }
  }

  /* ---- header menu (below 760px) ---- */
  var menuBtn = $("[data-menu-toggle]");
  var menu = $("#site-menu");
  if (menuBtn && menu) {
    var setMenu = function (open) {
      menu.hidden = !open;
      menuBtn.setAttribute("aria-expanded", String(open));
      menuBtn.textContent = open ? "Close" : "Menu";
    };
    menuBtn.addEventListener("click", function () { setMenu(menu.hidden); });
    if (window.matchMedia) {
      var mqMenu = window.matchMedia("(min-width: 760px)");
      var onMenuMq = function () { if (mqMenu.matches) setMenu(false); };
      if (mqMenu.addEventListener) mqMenu.addEventListener("change", onMenuMq);
    }
  }

  /* ---- copy buttons ---- */
  var copyStatus = $("#copy-status");
  var copyTimers = [];
  function legacyCopy(text) {
    var ta = doc.createElement("textarea");
    ta.value = text;
    ta.setAttribute("readonly", "");
    ta.style.position = "fixed";
    ta.style.opacity = "0";
    doc.body.appendChild(ta);
    var active = doc.activeElement;
    ta.select();
    var ok = false;
    try { ok = !!doc.execCommand("copy"); } catch (e) { ok = false; }
    doc.body.removeChild(ta);
    if (active && active !== doc.body && active.focus) { try { active.focus({ preventScroll: true }); } catch (e) {} }
    return ok;
  }
  $$("[data-copy]").forEach(function (btn, i) {
    var label = btn.querySelector("[data-copy-label]");
    var idle = label ? label.textContent : btn.textContent;
    var done = function (ok) {
      var failed = ok === false;
      var shown = failed ? "Copy failed" : "Copied";
      if (label) label.textContent = shown; else btn.textContent = shown;
      if (copyStatus) copyStatus.textContent = failed ? "Copy failed. Select the text and copy it." : (btn.getAttribute("data-copy-message") || "Copied to clipboard");
      clearTimeout(copyTimers[i]);
      copyTimers[i] = setTimeout(function () {
        if (label) label.textContent = idle; else btn.textContent = idle;
        if (copyStatus) copyStatus.textContent = "";
      }, 1800);
    };
    btn.addEventListener("click", function () {
      var target = doc.getElementById(btn.getAttribute("data-copy"));
      var text = target ? target.textContent.replace(/\n$/, "") : "";
      var fallback = function () { done(legacyCopy(text)); };
      if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(text).then(function () { done(true); }, fallback);
      else fallback();
    });
  });

  /* ---- home: the three-step adapter workflow ---- */
  var flow = $("[data-flow]");
  if (flow) {
    var stepBtns = $$("[data-step]", flow);
    var panels = $$("[data-panel]", flow);
    var stepLabel = $("[data-step-label]", flow);
    var consent = null; // null | "y" | "n"
    var showConsent = function () {
      $$("[data-pending]", flow).forEach(function (e) { e.hidden = consent !== null; });
      $$("[data-yes]", flow).forEach(function (e) { e.hidden = consent !== "y"; });
      $$("[data-no]", flow).forEach(function (e) { e.hidden = consent !== "n"; });
      $$("[data-done]", flow).forEach(function (e) { e.hidden = consent === null; });
    };
    var select = function (n) {
      stepBtns.forEach(function (b) { b.setAttribute("aria-pressed", String(+b.getAttribute("data-step") === n)); });
      panels.forEach(function (p) { p.hidden = +p.getAttribute("data-panel") !== n; });
      if (stepLabel) stepLabel.textContent = (n + 1) + " of 3";
      if (n !== 2) { consent = null; showConsent(); }
    };
    stepBtns.forEach(function (b) { b.addEventListener("click", function () { select(+b.getAttribute("data-step")); }); });
    $("[data-allow]", flow).addEventListener("click", function () { consent = "y"; showConsent(); });
    $("[data-deny]", flow).addEventListener("click", function () { consent = "n"; showConsent(); });
    $("[data-reset]", flow).addEventListener("click", function () { consent = null; showConsent(); });
    select(0);
  }

  /* ---- adapters: search and filter ---- */
  var ad = $("[data-adapters]");
  if (ad) {
    var input = $("[data-search]", ad);
    var radios = $$("input[name=adapter-filter]", ad);
    var cards = $$("[data-card]", ad);
    var grid = $("[data-grid]", ad);
    var empty = $("[data-empty]", ad);
    var resultText = $("[data-result]", ad);
    var queryText = $("[data-query]", ad);
    var filterNow = function () {
      var r = radios.filter(function (x) { return x.checked; })[0];
      return r ? r.value : "all";
    };
    var update = function () {
      var q = input.value.trim().toLowerCase();
      var f = filterNow();
      var counts = { all: 0, available: 0, later: 0 };
      var shown = 0;
      cards.forEach(function (c) {
        var match = !q || c.getAttribute("data-text").indexOf(q) !== -1;
        var status = c.getAttribute("data-status");
        if (match) { counts.all++; counts[status]++; }
        var visible = match && (f === "all" || f === status);
        c.hidden = !visible;
        if (visible) shown++;
      });
      ["all", "available", "later"].forEach(function (k) {
        var el = $("[data-count=" + k + "]", ad);
        if (el) el.textContent = String(counts[k]);
      });
      resultText.textContent = shown === 1 ? "1 adapter" : shown + " adapters";
      grid.hidden = shown === 0;
      empty.hidden = shown !== 0;
      queryText.textContent = input.value.trim();
    };
    input.addEventListener("input", update);
    radios.forEach(function (r) { r.addEventListener("change", update); });
    $("[data-clear]", ad).addEventListener("click", function () {
      input.value = "";
      radios.forEach(function (r) { r.checked = r.value === "all"; });
      update();
      input.focus();
    });
    update();
  }

  /* ---- docs: sidebar filter and mobile menu ---- */
  var filters = $$("[data-docs-filter]");
  if (filters.length) {
    var applyFilter = function (value, source) {
      var q = value.trim().toLowerCase();
      filters.forEach(function (f) { if (f !== source) f.value = value; });
      $$("[data-docs-nav]").forEach(function (nav) {
        var any = false;
        $$("[data-group]", nav).forEach(function (g) {
          var title = g.getAttribute("data-group").toLowerCase();
          var groupHit = false;
          $$("li", g).forEach(function (li) {
            var hit = !q || title.indexOf(q) !== -1 || li.textContent.toLowerCase().indexOf(q) !== -1;
            li.hidden = !hit;
            if (hit) groupHit = true;
          });
          g.hidden = !groupHit;
          if (groupHit) any = true;
        });
        var none = $("[data-docs-none]", nav);
        if (none) { none.hidden = any; $("[data-docs-query]", none).textContent = value.trim(); }
      });
    };
    filters.forEach(function (f) { f.addEventListener("input", function () { applyFilter(f.value, f); }); });
  }
  var docsToggle = $("[data-docs-toggle]");
  if (docsToggle) {
    var docsNav = $("#docs-nav");
    docsToggle.addEventListener("click", function () {
      var open = docsNav.hidden;
      docsNav.hidden = !open;
      docsToggle.setAttribute("aria-expanded", String(open));
      $("[data-docs-toggle-label]", docsToggle).textContent = open ? "Close" : "Menu";
    });
  }

  /* ---- 404: show the address that was asked for ---- */
  $$("[data-path]").forEach(function (el) {
    var p = window.location.pathname;
    if (p && !/404/.test(p)) el.textContent = p;
  });
})();
