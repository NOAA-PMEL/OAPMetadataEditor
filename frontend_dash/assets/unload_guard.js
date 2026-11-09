/* Best-effort leave-page warning.

   Every dataset lives only in this tab's session storage, so closing or reloading
   the tab can lose work. app.py's `arm_unload_guard` keeps the `is-armed` class on
   the empty #unload-guard element current from ONE definition of unsaved work
   (the working metadata against the last database-confirmed baseline, plus any
   parked dataset at risk); this registers ONE `beforeunload` listener that reads
   it at unload time. Nothing is polled, nothing is saved during unload, and the
   browser decides whether, and with what wording, its own prompt appears. In-app
   navigation and the XML download never unload the page, so neither is affected.

   Typing the server has not seen yet. Most text inputs reach Dash only at an
   editing boundary, so a user can type and reload before any capture. A
   browser-local signal covers that gap: a TRUSTED `input`/`change` event on an
   editable control inside the routed editor (#section-content), outside any
   modal, records a pending edit for the ACTIVE dataset. Programmatic renders fire
   no trusted events, and navigation controls are not form controls, so neither
   arms it. No server callback runs per keystroke.

   The guard's `title` carries {"d": active dataset id, "g": generation,
   "p": pending transition phase}, written by the SAME server recompute that sets
   the armed class. A pending edit is retired only in two steps:

     1. it is NOTICED as captured: its control left the DOM (every unmount of an
        editor captures first, or is a Discard that replaces those edits), or a
        transition reached "committing" after it (its capture was accepted). The
        generation current at that moment is recorded;
     2. a STRICTLY NEWER generation arrives, i.e. a recompute that ran after the
        capture landed, so the computed warning has caught up.

   A delayed recompute from before the capture cannot retire it (it is not newer
   than the noticed generation), a failed capture never reaches "committing" and
   leaves the control mounted, so it stays armed, and an edit is scoped to the
   dataset that was active when it was typed. Clearing can therefore only lag the
   computed warning, never precede it: the residual cost is a warning that lasts
   until the next recompute when a capture changed no store. */
(function () {
  if (window.__sdisUnloadGuardInstalled) return;
  window.__sdisUnloadGuardInstalled = true;

  var GUARD_ID = "unload-guard";
  var EDITOR_ROOT_ID = "section-content";
  var MODAL_SELECTOR = '[role="dialog"], .mantine-Modal-root, .mantine-Modal-inner';
  // [{el, datasetId, noticedGen: number|null}]
  var pending = [];

  function marker() {
    var guard = document.getElementById(GUARD_ID);
    try {
      return JSON.parse((guard && guard.getAttribute("title")) || "{}") || {};
    } catch (e) {
      return {};
    }
  }

  function isEditorControl(target) {
    if (!target || typeof target.closest !== "function") return false;
    var root = document.getElementById(EDITOR_ROOT_ID);
    if (!root || !root.contains(target)) return false;
    if (target.closest(MODAL_SELECTOR)) return false;
    var tag = target.tagName;
    return tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || !!target.isContentEditable;
  }

  function onEdit(event) {
    if (!event.isTrusted || !isEditorControl(event.target)) return;
    var m = marker();
    if (!m.d) return;
    for (var i = 0; i < pending.length; i++) {
      if (pending[i].el === event.target && pending[i].datasetId === m.d) {
        pending[i].noticedGen = null; // newer typing: not captured yet
        return;
      }
    }
    pending.push({ el: event.target, datasetId: m.d, noticedGen: null });
  }

  // Step 1 only: record when an edit's capture is first observable.
  function notice(m) {
    for (var i = 0; i < pending.length; i++) {
      var entry = pending[i];
      if (entry.noticedGen !== null) continue;
      if (!entry.el.isConnected || m.p === "committing") entry.noticedGen = m.g || 0;
    }
  }

  // On every guard recompute: retire what was noticed at an OLDER generation,
  // drop edits of a dataset that is no longer active (a switch only applies after
  // its capture of this editor was accepted), then notice anew.
  function onGuardUpdate() {
    var m = marker();
    var generation = m.g || 0;
    pending = pending.filter(function (entry) {
      if (entry.datasetId !== m.d) return false;
      return !(entry.noticedGen !== null && generation > entry.noticedGen);
    });
    notice(m);
  }

  document.addEventListener("input", onEdit, true);
  document.addEventListener("change", onEdit, true);

  var guardObserver = new MutationObserver(onGuardUpdate);
  var domObserver = new MutationObserver(function () {
    if (pending.length) notice(marker());
  });
  function attach() {
    var guard = document.getElementById(GUARD_ID);
    if (!guard) return false;
    guardObserver.observe(guard, { attributes: true, attributeFilter: ["title", "class"] });
    domObserver.observe(document.body, { childList: true, subtree: true });
    return true;
  }
  if (!attach()) {
    var waiting = new MutationObserver(function () {
      if (attach()) waiting.disconnect();
    });
    waiting.observe(document.documentElement, { childList: true, subtree: true });
  }

  window.addEventListener("beforeunload", function (event) {
    var guard = document.getElementById(GUARD_ID);
    var m = marker();
    var armed = !!guard && guard.classList.contains("is-armed");
    var typed = pending.some(function (entry) {
      return entry.datasetId === m.d;
    });
    if (!armed && !typed) return;
    event.preventDefault();
    event.returnValue = "";
  });
})();
