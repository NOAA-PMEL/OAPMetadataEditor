/* Editor-chrome interactions handled in the browser, with no server round trip:
   - click a left step-card -> smooth-scroll to its content card, mark it active
   - click a card header    -> collapse or expand that card
   - on scroll              -> highlight the step-card whose card is in view

   Dash loads this file automatically because it lives in assets/; there is no
   Python import of it.

   Uses event delegation on `document` so it keeps working after Dash re-renders
   the section content. The page itself never scrolls: the right editor column
   `.editor-scroll` is the only scroll region, so all scrolling and measuring is
   done against that container. */
(function () {
  var OFFSET = 20; // px gap from the scroll container's top edge

  function container() {
    return document.querySelector(".editor-scroll");
  }

  // Elements a step-card can scroll to: the content cards + the Save footer.
  function spyTargets() {
    return document.querySelectorAll(".editor-card, .editor-pane__footer");
  }

  function scrollToCard(id) {
    var el = document.getElementById(id);
    var c = container();
    if (!el || !c) return;
    var top =
      el.getBoundingClientRect().top - c.getBoundingClientRect().top + c.scrollTop - OFFSET;
    c.scrollTo({ top: top, behavior: "smooth" });
  }

  function setActive(target) {
    document.querySelectorAll(".stepcard").forEach(function (s) {
      s.classList.toggle("is-active", s.getAttribute("data-target") === target);
    });
  }

  document.addEventListener("click", function (e) {
    var step = e.target.closest(".stepcard");
    if (step) {
      var target = step.getAttribute("data-target");
      if (target) {
        scrollToCard(target);
        setActive(target);
      }
      return;
    }
    var toggle = e.target.closest(".editor-card__toggle");
    if (toggle) {
      var card = toggle.closest(".editor-card");
      if (card) card.classList.toggle("is-collapsed");
    }
  });

  // Scroll events don't bubble, so listen in the capture phase to catch the
  // .editor-scroll container's scroll (its children re-render, but capture on
  // document still sees it).
  var ticking = false;
  document.addEventListener(
    "scroll",
    function (e) {
      var c = e.target;
      if (!c || !c.classList || !c.classList.contains("editor-scroll")) return;
      if (ticking) return;
      ticking = true;
      window.requestAnimationFrame(function () {
        ticking = false;
        var ctop = c.getBoundingClientRect().top;
        var current = null;
        spyTargets().forEach(function (el) {
          // Skip display:none targets, whether conditional cards or a card in an
          // inactive section, so they cannot hijack the active highlight.
          if (!el.id || el.offsetParent === null) return;
          if (el.getBoundingClientRect().top - ctop - OFFSET <= 1) current = el.id;
        });
        if (current) setActive(current);
      });
    },
    true
  );
})();
