/* Capture picked-file METADATA only (name/size/type), never raw bytes, EXCEPT
   the Import modal's dropzone, which also reads small XML files as TEXT so the
   server can parse and autofill the record.

   Data files can be very large, so dcc.Upload must not read them into base64.
   Instead the File API supplies each file's metadata, and set_props pushes a
   small list into `upload-incoming-store`; a Python callback moves it into
   `import-store`. A zone opts into text-reading with `data-read-text="1"`, set
   only on the Import modal's dropzone and button in sections/upload/upload.py,
   and the reader still guards on a size cap and the `.xml` extension, since
   .xlsx and .csv are not useful as text and can be large.

   Dash loads this file automatically because it lives in assets/; there is no
   Python import of it. Listeners are delegated on `document` because the modal's
   DOM is added and removed dynamically as it opens and closes. */
(function () {
  "use strict";

  var INCOMING_STORE = "upload-incoming-store";
  var ZONE_SELECTOR = ".upload-dropzone";
  var CHOOSE_SELECTOR = ".upload-choose";
  var TEXT_READ_MAX_BYTES = 5 * 1024 * 1024; // 5 MB, ample for a metadata XML

  function metaFrom(fileList) {
    var out = [];
    for (var i = 0; i < fileList.length; i++) {
      var f = fileList[i];
      out.push({ name: f.name, size: f.size, type: f.type || "" });
    }
    return out;
  }

  function push(fileList) {
    if (!fileList || !fileList.length) return;
    var cs = window.dash_clientside;
    if (!cs || typeof cs.set_props !== "function") return;
    // nonce makes each drop a distinct value so re-picking the same file re-fires.
    cs.set_props(INCOMING_STORE, {
      data: { files: metaFrom(fileList), nonce: Date.now() },
    });
  }

  function shouldReadText(fileList) {
    if (!fileList || !fileList.length) return false;
    var f = fileList[0];
    if (f.size > TEXT_READ_MAX_BYTES) return false;
    return /\.xml$/i.test(f.name || "");
  }

  // Same as push(), but also attaches the first file's text content (XML only,
  // size-capped) so the server can parse it. Falls back to metadata-only when
  // the file is not readable as text or reading fails.
  function pushWithText(fileList) {
    if (!fileList || !fileList.length) return;
    if (!shouldReadText(fileList)) {
      push(fileList);
      return;
    }
    var meta = metaFrom(fileList);
    var reader = new FileReader();
    reader.onload = function () {
      var cs = window.dash_clientside;
      if (!cs || typeof cs.set_props !== "function") return;
      cs.set_props(INCOMING_STORE, {
        data: { files: meta, text: String(reader.result || ""), nonce: Date.now() },
      });
    };
    reader.onerror = function () {
      push(fileList); // fall back to metadata-only on a read failure
    };
    reader.readAsText(fileList[0]);
  }

  function zoneOf(e) {
    return e.target && e.target.closest ? e.target.closest(ZONE_SELECTOR) : null;
  }

  // "Choose files" opens a throwaway file picker, reads metadata (plus text for
  // the Import modal's data-read-text="1" zone), then discards the <input>.
  document.addEventListener("click", function (e) {
    var btn = e.target && e.target.closest ? e.target.closest(CHOOSE_SELECTOR) : null;
    if (!btn) return;
    e.preventDefault();
    var readText = btn.getAttribute("data-read-text") === "1";
    var input = document.createElement("input");
    input.type = "file";
    // Import is single-file (data-single="1"); other zones allow multiple.
    input.multiple = btn.getAttribute("data-single") !== "1";
    var accept = btn.getAttribute("data-accept");
    if (accept) input.accept = accept;
    input.style.display = "none";
    input.addEventListener("change", function () {
      if (readText) {
        pushWithText(input.files);
      } else {
        push(input.files);
      }
      input.remove();
    });
    document.body.appendChild(input);
    input.click();
  });

  // Drag & drop onto the zone.
  document.addEventListener("dragover", function (e) {
    var z = zoneOf(e);
    if (z) {
      e.preventDefault();
      z.classList.add("upload-dropzone--drag");
    }
  });
  document.addEventListener("dragleave", function (e) {
    var z = zoneOf(e);
    if (z && !z.contains(e.relatedTarget)) {
      z.classList.remove("upload-dropzone--drag");
    }
  });
  document.addEventListener("drop", function (e) {
    var z = zoneOf(e);
    if (z) {
      e.preventDefault();
      z.classList.remove("upload-dropzone--drag");
      if (e.dataTransfer && e.dataTransfer.files) {
        if (z.getAttribute("data-read-text") === "1") {
          pushWithText(e.dataTransfer.files);
        } else {
          push(e.dataTransfer.files);
        }
      }
    }
  });
})();
