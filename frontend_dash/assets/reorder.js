/* Drag-to-reorder for the Investigators (people), Variables and Cited Authors
   lists.

   Dash loads this file automatically because it lives in assets/; there is no
   Python import of it.

   Native HTML5 drag and drop, delegated on `document` because Dash re-renders
   each list, so listeners cannot be bound to specific nodes. A drag can only
   start from a card's handle (`.person-card__handle` or
   `.variable-card__handle`), never the "open" button or the trash icon, so it
   never steals a click from either. While dragging, the dragged card is moved in
   the DOM as the pointer crosses other cards, giving the standard live
   sortable-list feel. On drop the resulting id order is read straight off the
   DOM and pushed into that list's reorder store via set_props, and a Python
   callback applies it to the underlying store, which is the single source of
   truth each list re-renders from.

   All three lists share this one script through the CONFIGS table below: same
   mechanism, different selectors, id attribute and store per list. Delegation on
   `document` is also what makes the Cited Authors list work while it lives in a
   modal that Dash mounts and unmounts: nothing is ever bound to its nodes, so
   there is no listener to re-attach when the modal reopens.

   Each list is independent. Dragging a person card reports only the people
   order, and dragging a cited author reports only the citation order; neither
   can re-rank the other. */
(function () {
  "use strict";

  var CONFIGS = [
    {
      listSelector: ".people-pane__scroll",
      cardSelector: ".person-card",
      handleSelector: ".person-card__handle",
      idAttr: "data-object-id",
      draggingClass: "person-card--dragging",
      store: "people-reorder-store",
    },
    {
      listSelector: ".people-pane__scroll",
      cardSelector: ".variable-card",
      handleSelector: ".variable-card__handle",
      idAttr: "data-instance-id",
      draggingClass: "variable-card--dragging",
      store: "variables-reorder-store",
    },
    {
      // The Cited Authors modal. Rows carry the canonical person object_id, so
      // the reported order is always a list of ids the people registry knows;
      // the Python side applies it to the citation DRAFT only.
      listSelector: ".cited-authors-list",
      cardSelector: ".cited-author-row",
      handleSelector: ".cited-author-row__handle",
      idAttr: "data-object-id",
      draggingClass: "cited-author-row--dragging",
      store: "cited-authors-reorder-store",
    },
  ];

  var dragEl = null;
  var activeConfig = null;

  document.addEventListener("dragstart", function (e) {
    var config = null;
    var handle = null;
    for (var i = 0; i < CONFIGS.length; i++) {
      handle = e.target.closest ? e.target.closest(CONFIGS[i].handleSelector) : null;
      if (handle) {
        config = CONFIGS[i];
        break;
      }
    }
    if (!config) return;
    var card = handle.closest(config.cardSelector);
    if (!card) return;
    dragEl = card;
    activeConfig = config;
    card.classList.add(config.draggingClass);
    e.dataTransfer.effectAllowed = "move";
    // Firefox won't start a drag without data actually being set.
    e.dataTransfer.setData("text/plain", card.getAttribute(config.idAttr) || "");
  });

  document.addEventListener("dragover", function (e) {
    if (!dragEl || !activeConfig) return;
    var list = e.target.closest ? e.target.closest(activeConfig.listSelector) : null;
    if (!list) return;
    e.preventDefault();
    var over = e.target.closest ? e.target.closest(activeConfig.cardSelector) : null;
    if (!over || over === dragEl) return;
    var rect = over.getBoundingClientRect();
    var before = e.clientY - rect.top < rect.height / 2;
    list.insertBefore(dragEl, before ? over : over.nextSibling);
  });

  function finishDrag() {
    if (!dragEl || !activeConfig) return;
    var config = activeConfig;
    var list = dragEl.closest(config.listSelector);
    dragEl.classList.remove(config.draggingClass);
    dragEl = null;
    activeConfig = null;
    if (!list) return;
    var order = Array.prototype.map.call(
      list.querySelectorAll(config.cardSelector),
      function (c) { return c.getAttribute(config.idAttr); }
    );
    var cs = window.dash_clientside;
    if (cs && typeof cs.set_props === "function") {
      cs.set_props(config.store, { data: { order: order, nonce: Date.now() } });
    }
  }

  // dragend always fires on the source element once the drag ends, whether it
  // was dropped on a valid target or cancelled, so it is the one place to commit.
  document.addEventListener("dragend", finishDrag);
  document.addEventListener("drop", function (e) {
    if (dragEl) e.preventDefault();
  });
})();
