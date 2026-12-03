// Family Budget — small client helpers: theme, count-up, search palette, tabs.
(function () {
  // Theme: stored choice wins; default dark.
  const saved = localStorage.getItem("fb-theme");
  if (saved) document.documentElement.dataset.theme = saved;
  window.toggleTheme = function () {
    const next = document.documentElement.dataset.theme === "light"
      ? "dark" : "light";
    document.documentElement.dataset.theme = next;
    localStorage.setItem("fb-theme", next);
    if (window.__fbCharts) window.__fbCharts.forEach(c => c.update());
  };

  // Count-up for big numerals: <span data-countup="123456" data-prefix="$">
  function countUp(el) {
    const target = parseFloat(el.dataset.countup);
    const prefix = el.dataset.prefix || "";
    const decimals = el.dataset.decimals ? 2 : 0;
    const dur = 900, t0 = performance.now();
    function frame(t) {
      const p = Math.min(1, (t - t0) / dur);
      const eased = 1 - Math.pow(1 - p, 3);
      const v = target * eased;
      el.textContent = prefix + v.toLocaleString("en-US", {
        minimumFractionDigits: decimals, maximumFractionDigits: decimals });
      if (p < 1) requestAnimationFrame(frame);
    }
    requestAnimationFrame(frame);
  }
  document.querySelectorAll("[data-countup]").forEach(countUp);

  // Tabs (Insights).
  document.querySelectorAll(".tabs button").forEach(btn => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".tabs button").forEach(b =>
        b.classList.toggle("active", b === btn));
      document.querySelectorAll(".tab-panel").forEach(p =>
        p.classList.toggle("active", p.id === "tab-" + btn.dataset.tab));
    });
  });

  // Search palette: Ctrl/Cmd+K.
  const backdrop = document.getElementById("palette");
  if (!backdrop) return;
  const input = backdrop.querySelector("input");
  const results = backdrop.querySelector(".palette-results");
  let items = [], sel = 0;

  function open() {
    backdrop.classList.add("open");
    input.value = ""; results.innerHTML = ""; items = [];
    setTimeout(() => input.focus(), 30);
  }
  function close() { backdrop.classList.remove("open"); }
  function render() {
    results.innerHTML = items.map((r, i) =>
      `<div class="palette-item ${i === sel ? "sel" : ""}" data-url="${r.url}">
         <span>${r.title}</span><span class="sub">${r.sub}</span></div>`).join("");
    results.querySelectorAll(".palette-item").forEach(el =>
      el.addEventListener("click", () => { location.href = el.dataset.url; }));
  }
  document.addEventListener("keydown", e => {
    if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
      e.preventDefault(); open();
    }
    if (e.key === "Escape") close();
    if (!backdrop.classList.contains("open")) return;
    if (e.key === "ArrowDown") { sel = Math.min(sel + 1, items.length - 1); render(); }
    if (e.key === "ArrowUp") { sel = Math.max(sel - 1, 0); render(); }
    if (e.key === "Enter" && items[sel]) location.href = items[sel].url;
  });
  backdrop.addEventListener("click", e => { if (e.target === backdrop) close(); });
  document.querySelectorAll("[data-open-palette]").forEach(el =>
    el.addEventListener("click", open));
  let timer;
  input.addEventListener("input", () => {
    clearTimeout(timer);
    timer = setTimeout(async () => {
      const q = input.value.trim();
      if (!q) { items = []; render(); return; }
      const res = await fetch("/api/search?q=" + encodeURIComponent(q));
      items = await res.json(); sel = 0; render();
    }, 140);
  });
})();
