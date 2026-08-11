/* Drag/shift/reorder for the Investigators (people) AND Variables lists.

   Native HTML5 drag & drop, delegated on `document` (each list is re-rendered by
   Dash, so listeners can't be bound to specific nodes). A drag can only start
   from a card's handle (`.person-card__handle` / `.variable-card__handle`) —
   never the "open" button or the trash icon — so it never steals a click from
   either. While dragging, the card being dragged is physically moved in the DOM
   as the pointer crosses other cards (the standard "live" sortable-list feel);
   on drop, the resulting id order is read straight off the DOM and pushed into
   that list's reorder store via set_props, and a server callback applies it to
   the underlying store (the single source of truth each list re-renders from).

   Both lists share this one script via a small CONFIGS table below — same
   mechanism, different selectors/id-attribute/store per list — rather than two
   near-duplicate copies of the same logic. */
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
  // was dropped on a valid target or cancelled — a single place to commit.
  document.addEventListener("dragend", finishDrag);
  document.addEventListener("drop", function (e) {
    if (dragEl) e.preventDefault();
  });
})();
