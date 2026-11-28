(function () {
  "use strict";
  var csrf = (document.querySelector('meta[name="csrf-token"]') || {}).content || "";

  // ── searchable selects ──
  function initTomSelect(root) {
    if (!window.TomSelect) return;
    (root || document).querySelectorAll("select[data-ts]").forEach(function (el) {
      if (el.tomselect) return;
      new TomSelect(el, {
        allowEmptyOption: true, maxOptions: 500, create: false,
        placeholder: "اختر…", render: { no_results: function () { return '<div class="no-results">لا توجد نتائج</div>'; } },
      });
    });
  }

  // ── POST buttons + confirms ──
  document.addEventListener("click", function (e) {
    var b = e.target.closest("[data-post]");
    if (b) {
      e.preventDefault();
      if (b.dataset.confirm && !window.confirm(b.dataset.confirm)) return;
      var f = document.createElement("form");
      f.method = "post"; f.action = b.dataset.post;
      var t = document.createElement("input"); t.type = "hidden"; t.name = "csrfmiddlewaretoken"; t.value = csrf; f.appendChild(t);
      if (b.dataset.next) { var n = document.createElement("input"); n.type = "hidden"; n.name = "next"; n.value = b.dataset.next; f.appendChild(n); }
      document.body.appendChild(f); f.submit(); return;
    }
    var c = e.target.closest("[data-confirm]");
    if (c && !c.hasAttribute("data-post") && !window.confirm(c.dataset.confirm)) e.preventDefault();
    if (e.target.closest("[data-print]")) { e.preventDefault(); window.print(); }
    if (e.target.closest(".menu-toggle")) document.querySelector(".sidebar").classList.toggle("open");
  });

  // ── dependent unit select (property → units) ──
  function setOptions(select, items, keep) {
    var ts = select.tomselect, current = keep || "";
    if (ts) {
      ts.clear(true); ts.clearOptions();
      ts.addOption({ value: "", text: "— بدون وحدة —" });
      items.forEach(function (i) { ts.addOption({ value: String(i.id), text: i.label }); });
      ts.refreshOptions(false); if (current) ts.setValue(current, true);
    } else {
      select.innerHTML = '<option value="">— بدون وحدة —</option>' + items.map(function (i) {
        return '<option value="' + i.id + '">' + i.label + "</option>"; }).join("");
      if (current) select.value = current;
    }
  }
  function chainUnits() {
    document.querySelectorAll("select[data-property-select]").forEach(function (p) {
      var form = p.form, u = form && form.querySelector("select[data-unit-select]");
      if (!u) return;
      var load = function (keep) {
        if (!p.value) { setOptions(u, [], ""); return; }
        fetch("/api/units/?property=" + encodeURIComponent(p.value), { credentials: "same-origin" })
          .then(function (r) { return r.json(); }).then(function (d) { setOptions(u, d, keep); });
      };
      p.addEventListener("change", function () { load(""); });
      load(u.value);
    });
  }

  // ── toasts ──
  function toasts() {
    document.querySelectorAll(".msg").forEach(function (m, i) {
      setTimeout(function () { m.style.transition = "opacity .4s"; m.style.opacity = "0"; setTimeout(function () { m.remove(); }, 400); }, 6000 + i * 800);
    });
  }

  window.ERP = { initTomSelect: initTomSelect, csrf: csrf, fmt: function (n) {
    return Number(n).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 }); } };

  document.addEventListener("DOMContentLoaded", function () { initTomSelect(); chainUnits(); toasts(); });
})();
