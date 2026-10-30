(function () {
  "use strict";
  try {
    var script = document.currentScript;
    var id = script && script.getAttribute("data-assistant");
    if (!id || !/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(id)) return;
    id = id.toLowerCase();
    var origin = new URL(script.src).origin;
    if (!/^https?:\/\//.test(origin)) return;
    // One small marker also covers duplicate scripts before DOMContentLoaded.
    var initialized = document.__clarusWidgets || (document.__clarusWidgets = new Set());
    if (initialized.has(id)) return;
    initialized.add(id);
    function mount() {
      try {
        var frame = document.createElement("iframe");
        frame.src = origin + "/widget/" + id + "/";
        frame.title = "Assistente Clarus";
        frame.setAttribute("sandbox", "allow-scripts allow-same-origin allow-forms");
        frame.referrerPolicy = "no-referrer";
        var state = "closed";
        // Inline important positioning resists ordinary aggressive host styles.
        function style(name, value) { frame.style.setProperty(name, value, "important"); }
        function size() {
          style("width", (state === "open" ? Math.min(400, window.innerWidth - 24) : 72) + "px");
          style("height", (state === "open" ? Math.min(600, window.innerHeight - 24) : 72) + "px");
        }
        style("position", "fixed"); style("right", "12px"); style("bottom", "12px");
        style("border", "0"); style("display", "block"); style("margin", "0");
        style("padding", "0"); style("max-width", "calc(100vw - 24px)");
        style("max-height", "calc(100dvh - 24px)"); style("z-index", "2147483000");
        style("background", "transparent"); style("color-scheme", "normal");
        size();
        window.addEventListener("message", function (event) {
          var data = event.data;
          if (event.origin !== origin || event.source !== frame.contentWindow || !data || typeof data !== "object" || Array.isArray(data)) return;
          if (Object.keys(data).sort().join(",") !== "source,state,type" || data.source !== "clarus-widget" || data.type !== "resize" || !["open", "closed"].includes(data.state)) return;
          state = data.state; size();
        });
        window.addEventListener("resize", size);
        document.body.appendChild(frame);
      } catch (_) { initialized.delete(id); }
    }
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", mount, { once: true });
    else mount();
  } catch (_) { /* An unavailable Widget must not interrupt its host. */ }
}());
