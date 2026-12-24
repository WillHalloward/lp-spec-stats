/* Served-time enhancements for every report page (injected by reports.report_page).
 * The report files are frozen; this adds, without rebuilding them:
 *   - "Find me": pick your character, every mention is highlighted, tabs get a count,
 *     and a next/previous button walks through them (remembered in localStorage).
 *   - Sortable tables: click a column header.
 *   - Section links: every h2 gets an id and a "#" that copies a link to it; opening
 *     such a link switches to the right tab first.
 *   - Prev/next night links keep the section/tab you are on.
 *   - A contents list beside long pages that have no tabs (wide screens only).
 *   - Copy as image: a button beside every chart's or table's heading puts a PNG
 *     of that section on the clipboard (renderer fetched from /reports/_ux/).
 * Everything is defensive: a page this doesn't understand is left as it was. */
(() => {
  "use strict";
  const $$ = (s, r = document) => [...r.querySelectorAll(s)];
  const KEY = "lp-report-me";
  const UX = "[data-ux]";
  let muting = 0; // >0 while we mutate the DOM ourselves, so the observer ignores it

  const mute = fn => { muting++; try { return fn(); } finally { setTimeout(() => muting--, 0); } };

  /* ---------- tabs: find and open the tab(s) an element lives in ---------- */
  function tabButtonsFor(el) {
    const out = [];
    for (let n = el; n && n !== document.body; n = n.parentElement) {
      if (!n.id) continue;
      let b = null;
      if (n.id.startsWith("grp-")) b = document.querySelector(`#tabs button[data-g="${CSS.escape(n.id.slice(4))}"]`);
      else if (n.id.startsWith("tab-")) {
        const t = CSS.escape(n.id.slice(4));
        b = n.parentElement && n.parentElement.querySelector(`:scope > nav button[data-t="${t}"]`)
          || document.querySelector(`.tabs button[data-t="${t}"]`);
      }
      if (b) out.unshift(b);
    }
    return out;
  }
  function tabOf(el) { const b = tabButtonsFor(el); return b[b.length - 1] || null; }
  function isShown(el) { return !!(el.offsetParent || el.getClientRects().length); }
  function reveal(el) {
    const keep = location.hash;
    for (const b of tabButtonsFor(el)) if (!b.classList.contains("on")) b.click();
    for (let n = el.parentElement; n; n = n.parentElement) if (n.tagName === "DETAILS" && !n.open) n.open = true;
    if (location.hash !== keep) rawReplace(null, "", keep || location.pathname);
  }

  /* ---------- section anchors ---------- */
  const slug = t => t.toLowerCase().normalize("NFKD").replace(/[̀-ͯ]/g, "")
    .replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 60);
  function anchors() {
    const used = new Set($$("[id]").map(e => e.id));
    for (const h of $$("h2")) {
      if (h.closest(UX) || h.closest("header")) continue;
      if (!h.id) {
        const base = "s-" + (slug(h.textContent) || "section");
        let id = base, i = 2;
        while (used.has(id)) id = `${base}-${i++}`;
        used.add(id); h.id = id;
      }
      if (h.querySelector(".ux-anchor")) continue;
      const a = document.createElement("a");
      a.className = "ux-anchor"; a.href = "#" + h.id; a.textContent = "#";
      a.title = "Copy a link to this section"; a.setAttribute("aria-label", "Copy a link to this section");
      a.addEventListener("click", ev => {
        ev.preventDefault(); ev.stopPropagation();
        history.replaceState(null, "", "#" + h.id);
        const url = location.href;
        (navigator.clipboard ? navigator.clipboard.writeText(url) : Promise.reject())
          .then(() => toast("Link copied"), () => toast("Link in the address bar"));
      });
      h.appendChild(a);
    }
  }
  // "#g/t" or "#t": a tab link (ulatek_mythic, coiled_altar_mythic). Click
  // the buttons it names, so Back/Forward land on the right tab.
  function openTabHash(id) {
    const css = v => (window.CSS && CSS.escape ? CSS.escape(v) : v);
    for (const part of id.split("/")) {
      const b = document.querySelector(`#tabs button[data-g="${css(part)}"], .tabs button[data-t="${css(part)}"], #tabs button[data-t="${css(part)}"]`);
      if (b && !b.classList.contains("on")) b.click();
    }
  }
  function openHash() {
    const id = decodeURIComponent(location.hash.slice(1));
    if (!id) { // back to the bare page: its first tab
      const first = document.querySelector("#tabs button, nav.tabs button");
      if (first && !first.classList.contains("on")) first.click();
      return;
    }
    const el = document.getElementById(id);
    if (!el) { openTabHash(id); return; }
    if (el.matches(".panel,.group")) return; // a tab hash: the page handles it
    reveal(el);
    history.replaceState(null, "", "#" + id);
    requestAnimationFrame(() => el.scrollIntoView({ block: "start" }));
  }

  /* ---------- toast ---------- */
  let toastEl;
  function toast(msg) {
    if (!toastEl) { toastEl = document.createElement("div"); toastEl.className = "ux-toast"; toastEl.dataset.ux = ""; document.body.appendChild(toastEl); }
    toastEl.textContent = msg; toastEl.classList.add("on");
    clearTimeout(toast.t); toast.t = setTimeout(() => toastEl.classList.remove("on"), 1400);
  }

  /* ---------- sortable tables ---------- */
  const MISSING = new Set(["", "–", "—", "-", "n/a"]);
  function cellValue(td) {
    const t = td.textContent.replace(/\s+/g, " ").trim();
    if (MISSING.has(t)) return null;
    if (t === "·" || t === "0") return 0;
    let m = t.match(/^[#~≈<>+]?\s*(-?\d+):(\d{2})(?!\d)/); // m:ss
    if (m) return +m[1] * 60 + +m[2];
    m = t.match(/^[#~≈<>+]?\s*(-?[\d,]*\.?\d+)\s*(%|[kKMB](?![a-z]))?/);
    if (m) {
      let v = parseFloat(m[1].replace(/,/g, ""));
      const u = m[2];
      if (u === "k" || u === "K") v *= 1e3; else if (u === "M") v *= 1e6; else if (u === "B") v *= 1e9;
      return v;
    }
    return t.toLocaleLowerCase();
  }
  const pinned = tr => tr.classList.contains("total") || tr.classList.contains("sum")
    || /^(all|total|raid|everyone)\b/i.test((tr.cells[0] && tr.cells[0].textContent || "").trim());
  function headerRow(table) {
    const thead = table.tHead;
    if (thead && thead.rows.length) return thead.rows[thead.rows.length - 1];
    const first = table.rows[0];
    return first && first.querySelector("th") ? first : null;
  }
  function sortable(table) {
    if (table.dataset.uxSort) return;
    const hr = headerRow(table);
    if (!hr) return;
    const body = table.tBodies[0];
    if (!body) return;
    const rows = [...body.rows].filter(r => r !== hr);
    if (rows.length < 3) return;
    // Grouped tables (section rows, merged cells) keep their own order.
    if (rows.some(r => r.classList.contains("sec") || [...r.cells].some(c => c.colSpan > 1 || c.rowSpan > 1))) return;
    const n = hr.cells.length;
    if (rows.some(r => r.cells.length !== n)) return;
    if ([...hr.cells].some(c => c.colSpan > 1)) return;
    table.dataset.uxSort = "1";
    [...hr.cells].forEach((th, i) => {
      th.classList.add("ux-sortable"); th.tabIndex = 0;
      th.setAttribute("aria-sort", "none");
      const go = () => sortBy(table, hr, i, th);
      th.addEventListener("click", go);
      th.addEventListener("keydown", e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); go(); } });
    });
  }
  function sortBy(table, hr, i, th) {
    const body = table.tBodies[0];
    const rows = [...body.rows].filter(r => r !== hr);
    const movable = rows.filter(r => !pinned(r));
    const vals = movable.map(r => cellValue(r.cells[i]));
    const nums = vals.filter(v => typeof v === "number").length;
    const strs = vals.filter(v => typeof v === "string").length;
    const numeric = nums >= strs;
    const prev = th.getAttribute("aria-sort");
    // numbers start high-to-low, names A-Z
    const dir = prev === "none" ? (numeric ? -1 : 1) : prev === "descending" ? 1 : -1;
    $$("th", hr).forEach(h => h.setAttribute("aria-sort", "none"));
    th.setAttribute("aria-sort", dir === 1 ? "ascending" : "descending");
    const idx = new Map(movable.map((r, k) => [r, k]));
    movable.sort((a, b) => {
      let x = vals[idx.get(a)], y = vals[idx.get(b)];
      if (numeric) { x = typeof x === "number" ? x : null; y = typeof y === "number" ? y : null; }
      if (x === null && y === null) return idx.get(a) - idx.get(b);
      if (x === null) return 1;
      if (y === null) return -1;
      const c = numeric ? x - y : String(x).localeCompare(String(y));
      return c ? c * dir : idx.get(a) - idx.get(b);
    });
    mute(() => {
      const top = rows.filter(r => pinned(r) && rows.indexOf(r) === 0);
      const bottom = rows.filter(r => pinned(r) && !top.includes(r));
      for (const r of [...top, ...movable, ...bottom]) body.appendChild(r);
    });
  }

  /* ---------- find me ---------- */
  const NAME = /^[\p{Lu}][\p{L}\p{M}'’\-]{1,15}$/u;
  function roster() {
    const set = new Set();
    for (const e of $$('[style*="--cls-"], .nm, [data-p]')) {
      if (e.closest(UX)) continue;
      // the element's own text, so a role badge inside it ("D") isn't glued on
      const own = [...e.childNodes].filter(n => n.nodeType === 3).map(n => n.nodeValue).join("").trim();
      const t = (e.dataset.p || own || e.textContent).replace(/\s*[(×x]?\d+\)?\s*$/, "").trim();
      if (NAME.test(t)) set.add(t.normalize("NFC"));
    }
    return [...set].sort((a, b) => a.localeCompare(b));
  }
  let me = null, hits = [], at = -1, bar, countEl;
  function clearMarks() {
    for (const s of $$("span.ux-me")) { const p = s.parentNode; p.replaceChild(document.createTextNode(s.textContent), s); p.normalize(); }
    for (const e of $$(".ux-me-svg")) e.classList.remove("ux-me-svg");
    for (const e of $$(".ux-me-row")) e.classList.remove("ux-me-row");
    for (const b of $$(".ux-badge")) b.remove();
  }
  function mark() {
    mute(() => {
      clearMarks(); hits = []; at = -1;
      if (!me) { updateCount(); return; }
      const esc = me.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
      const re = new RegExp(`(^|[^\\p{L}\\p{M}])(${esc})(?![\\p{L}\\p{M}])`, "gu");
      const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT, {
        acceptNode: n => {
          const p = n.parentElement;
          if (!p || p.closest("script,style,select,option,textarea," + UX)) return NodeFilter.FILTER_REJECT;
          re.lastIndex = 0;
          return re.test(n.nodeValue) ? NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_SKIP;
        },
      });
      const nodes = [];
      while (walker.nextNode()) nodes.push(walker.currentNode);
      for (const n of nodes) {
        const p = n.parentElement;
        if (p.closest("svg")) { p.classList.add("ux-me-svg"); hits.push(p); continue; }
        const frag = document.createDocumentFragment();
        let last = 0, m; const s = n.nodeValue; re.lastIndex = 0;
        while ((m = re.exec(s))) {
          const start = m.index + m[1].length;
          frag.appendChild(document.createTextNode(s.slice(last, start)));
          const sp = document.createElement("span"); sp.className = "ux-me"; sp.textContent = m[2];
          frag.appendChild(sp); hits.push(sp);
          last = start + m[2].length;
        }
        frag.appendChild(document.createTextNode(s.slice(last)));
        p.replaceChild(frag, n);
      }
      for (const h of hits) { const tr = h.closest("tr"); if (tr) tr.classList.add("ux-me-row"); }
      // per-tab counts
      const per = new Map();
      for (const h of hits) for (const b of tabButtonsFor(h)) per.set(b, (per.get(b) || 0) + 1);
      for (const [b, k] of per) { const s = document.createElement("span"); s.className = "ux-badge"; s.dataset.ux = ""; s.textContent = k; b.appendChild(s); }
      updateCount();
    });
  }
  function updateCount() {
    if (!countEl) return;
    countEl.textContent = me ? `${hits.length} mention${hits.length === 1 ? "" : "s"}` : "";
    bar.classList.toggle("has", !!me);
  }
  function step(d) {
    if (!hits.length) return;
    at = (at + d + hits.length) % hits.length;
    const h = hits[at];
    reveal(h);
    if (!isShown(h)) return step(d); // hidden by something we can't open (e.g. a filter)
    h.scrollIntoView({ block: "center" });
    h.classList.remove("ux-flash"); void h.getBoundingClientRect(); h.classList.add("ux-flash");
    countEl.textContent = `${at + 1} of ${hits.length}`;
  }
  function findBar(names) {
    bar = document.createElement("div");
    bar.className = "ux-bar"; bar.dataset.ux = ""; bar.setAttribute("role", "search");
    bar.innerHTML = `<label>Find me <select aria-label="Highlight a player"><option value="">nobody</option>${
      names.map(n => `<option>${n.replace(/[&<>"]/g, c => `&#${c.charCodeAt(0)};`)}</option>`).join("")}</select></label>
      <span class="ux-count" aria-live="polite"></span>
      <button type="button" class="ux-prev" aria-label="Previous mention">&uarr;</button>
      <button type="button" class="ux-next" aria-label="Next mention">&darr;</button>`;
    const sel = bar.querySelector("select");
    countEl = bar.querySelector(".ux-count");
    let saved = window.lpFindMe || null;  // a live page: live-page.js knows it
    if (!saved) try { saved = localStorage.getItem(KEY); } catch (e) {}
    if (saved && names.includes(saved)) { sel.value = saved; me = saved; }
    sel.addEventListener("change", () => {
      me = sel.value || null;
      try { me ? localStorage.setItem(KEY, me) : localStorage.removeItem(KEY); } catch (e) {}
      mark(); if (me && hits.length) step(1);
    });
    bar.querySelector(".ux-prev").addEventListener("click", () => step(-1));
    bar.querySelector(".ux-next").addEventListener("click", () => step(1));
    document.body.appendChild(bar);
  }

  /* ---------- contents list for long pages without tabs ---------- */
  function contents() {
    if (document.querySelector("#tabs, nav.tabs")) return;
    const hs = $$("h2[id]").filter(h => !h.closest(UX) && !h.closest("header,details:not([open])"));
    if (hs.length < 5) return;
    const nav = document.createElement("nav");
    nav.className = "ux-toc"; nav.dataset.ux = ""; nav.setAttribute("aria-label", "Contents");
    nav.innerHTML = "<b>Contents</b>" + hs.map(h => {
      const t = h.cloneNode(true); t.querySelectorAll(".ux-anchor").forEach(a => a.remove());
      return `<a href="#${h.id}">${t.textContent.trim()}</a>`;
    }).join("");
    document.body.appendChild(nav);
    const links = new Map($$("a", nav).map(a => [a.getAttribute("href").slice(1), a]));
    const io = new IntersectionObserver(es => {
      for (const e of es) if (e.isIntersecting) {
        links.forEach(a => a.classList.remove("on"));
        const a = links.get(e.target.id); if (a) a.classList.add("on");
      }
    }, { rootMargin: "0px 0px -70% 0px" });
    hs.forEach(h => io.observe(h));
  }

  /* ---------- prev/next night keeps your place ---------- */
  function keepPlace() {
    for (const a of $$(".report-related .pn a")) a.addEventListener("click", () => {
      if (location.hash) a.href = a.getAttribute("href").split("#")[0] + location.hash;
    });
  }

  /* ---------- accessibility: tabs and toggle chips ---------- */
  // The builders mark the open tab / pressed chip with class "on" only. Mirror
  // that into ARIA (role=tab + aria-selected, aria-pressed) and give tab rows
  // arrow-key movement.
  function a11y() {
    for (const nav of $$("#tabs, nav.tabs")) {
      if (nav.dataset.uxA11y) continue;
      nav.dataset.uxA11y = "1";
      nav.setAttribute("role", "tablist");
      for (const b of $$(":scope > button", nav)) {
        b.setAttribute("role", "tab");
        const id = b.dataset.g ? "grp-" + b.dataset.g : b.dataset.t ? "tab-" + b.dataset.t : "";
        const panel = id && document.getElementById(id);
        if (panel) { b.setAttribute("aria-controls", id); panel.setAttribute("role", "tabpanel"); }
      }
      nav.addEventListener("keydown", e => {
        const bs = $$(":scope > button:not([hidden])", nav);
        const i = bs.indexOf(document.activeElement);
        if (i < 0) return;
        const j = e.key === "ArrowRight" ? i + 1 : e.key === "ArrowLeft" ? i - 1 : e.key === "Home" ? 0 : e.key === "End" ? bs.length - 1 : null;
        if (j === null) return;
        e.preventDefault();
        const b = bs[(j + bs.length) % bs.length];
        b.focus(); b.click();
      });
    }
    syncA11y();
  }
  function syncA11y() {
    for (const b of $$('[role="tab"]')) {
      const on = b.classList.contains("on");
      b.setAttribute("aria-selected", on ? "true" : "false");
      b.tabIndex = on ? 0 : -1;
    }
    for (const b of $$(".chips button, button.chip")) b.setAttribute("aria-pressed", b.classList.contains("on") ? "true" : "false");
  }

  /* ---------- role icons ---------- */
  // Builders print a letter badge (<span class="role">T|H|D</span>); swap in a
  // small shield / cross / sword so the role reads at a glance.
  const ROLE_SVG = {
    T: ["tank", '<path d="M8 1.2 2.6 3.2v4.1c0 3.4 2.3 6.1 5.4 7.5 3.1-1.4 5.4-4.1 5.4-7.5V3.2z"/>'],
    H: ["healer", '<path d="M6.2 1.8h3.6v4.4h4.4v3.6H9.8v4.4H6.2V9.8H1.8V6.2h4.4z"/>'],
    D: ["damage", '<path d="M14.5 1.5 13.95 3.75 7.45 10.25 5.75 8.55 12.25 2.05z"/><path d="M4.5 7.5 8.5 11.5 7.5 12.5 3.5 8.5z"/><path d="M6 10.8 3.6 13.2 2.8 12.4 5.2 10z"/><circle cx="2.5" cy="13.5" r="1.4"/>'],
  };
  function roleIcons() {
    for (const el of $$("span.role:not(.ux-ri)")) {
      const k = el.textContent.trim().toUpperCase()[0];
      const r = ROLE_SVG[k];
      if (!r) continue;
      el.classList.add("ux-ri", "ux-ri-" + r[0]);
      el.setAttribute("role", "img");
      el.setAttribute("aria-label", r[0]);
      el.title = r[0][0].toUpperCase() + r[0].slice(1);
      el.innerHTML = `<svg viewBox="0 0 16 16" aria-hidden="true">${r[1]}</svg>`;
    }
  }

  /* ---------- one way of writing numbers ---------- */
  // Every page writes a zero count as a muted "·", "not applicable" as "–",
  // and gives a column of decimals one precision. Only padding: "0%" in a
  // column of "12.5%" becomes "0.0%"; nothing is ever rounded. A cell that
  // holds markup (a name, a chip, a bar) is left alone.
  const NUM = /^(-?[\d,]*\d)(?:\.(\d+))?(%|[kKMB]|s)?$/;
  function numberStyle() {
    for (const t of $$("table")) {
      const hr = headerRow(t), body = t.tBodies[0];
      if (!hr || !body) continue;
      const rows = [...body.rows].filter(r => r !== hr);
      for (let i = 1; i < hr.cells.length; i++) {
        const cells = rows.map(r => r.cells[i]).filter(td => td && !td.children.length);
        const nums = cells.map(td => [td, td.textContent.trim().match(NUM)]).filter(([, m]) => m);
        const units = new Set(nums.map(([, m]) => m[3] || ""));
        const dec = Math.max(0, ...nums.map(([, m]) => (m[2] || "").length));
        if (units.size === 1 && dec > 0 && dec <= 2)
          for (const [td, m] of nums) {
            const d = (m[2] || "").length;
            if (d < dec) td.textContent = m[1] + "." + (m[2] || "").padEnd(dec, "0") + (m[3] || "");
          }
        for (const td of cells) {
          const x = td.textContent.trim();
          if (x === "0" || x === "·") { td.textContent = "·"; td.classList.add("ux-z"); }
          else if (x === "—" || x === "-") td.textContent = "–";
        }
        // a dash beside an empty element (a placeholder span) too
        for (const r of rows) {
          const td = r.cells[i];
          if (!td || !td.children.length || td.textContent.trim() !== "—") continue;
          for (const n of td.childNodes) if (n.nodeType === 3 && n.nodeValue.includes("—")) n.nodeValue = n.nodeValue.replace("—", "–");
        }
      }
    }
  }

  /* ---------- rate bars and the raid median ---------- */
  // A builder marks a rate column with th[data-bar="lower"|"higher"] (which
  // way is better), a median-only column with th[data-med], and the table
  // with data-median. Each number in a data-bar column gets a bar scaled to
  // the column's top value; the table gets a pinned median row over the
  // marked columns. Cells marked td.few (too small a sample to trust) get no
  // bar and stay out of the median. Tanks stay out of it too, since their
  // numbers measure a different job; data-median="dps" keeps damage dealers
  // only, for damage columns where healers would drag it down.
  // a row's role: the role icon, or a "tank" / "healer" chip some builders
  // put after the name (then a row without one is a damage dealer)
  function roleOf(tr) {
    const c = tr.cells[0];
    if (!c) return null;
    const e = c.querySelector(".ux-ri");
    if (e) return e.getAttribute("aria-label");
    const chip = c.querySelector(".chip");
    const k = chip && chip.textContent.trim().toLowerCase();
    if (k === "tank" || k === "healer") return k;
    const t = tr.closest("table");
    return t && t.querySelector("tbody td:first-child .chip") ? "damage" : null;
  }
  function median(xs) {
    const s = xs.slice().sort((a, b) => a - b), n = s.length;
    return n ? (n % 2 ? s[(n - 1) / 2] : (s[n / 2 - 1] + s[n / 2]) / 2) : null;
  }
  function decimals(cells) {
    let d = 0;
    for (const td of cells) { const m = td.textContent.trim().match(/\.(\d+)/); if (m) d = Math.max(d, m[1].length); }
    return d;
  }
  function rateBars() {
    for (const t of $$("table")) {
      const hr = headerRow(t), body = t.tBodies[0];
      if (!hr || !body) continue;
      const cols = [...hr.cells].map((th, i) => [i, th]).filter(([, th]) => th.dataset.bar !== undefined || th.dataset.med !== undefined);
      if (!cols.length) continue;
      const old = body.querySelector("tr.ux-median");
      if (old) body.removeChild(old);
      const rows = [...body.rows].filter(r => r !== hr && !pinned(r));
      const dps = t.dataset.median === "dps";
      const roles = rows.some(r => roleOf(r));
      const counts = r => !roles ? true : dps ? roleOf(r) === "damage" : roleOf(r) !== "tank";
      const meds = [];
      for (const [i, th] of cols) {
        const cells = rows.map(r => r.cells[i]);
        const vals = cells.map(td => !td || td.classList.contains("few") ? null : cellValue(td));
        if (th.dataset.bar !== undefined) {
          const top = Math.max(0, ...vals.filter(v => typeof v === "number"));
          cells.forEach((td, k) => {
            if (!td) return;
            let bar = td.querySelector(":scope > .ux-rbar");
            const v = vals[k];
            if (typeof v !== "number" || !top) { if (bar) bar.style.width = "0"; return; }
            if (!bar) {
              const wrap = document.createElement("span"); wrap.className = "ux-bv";
              while (td.firstChild) wrap.appendChild(td.firstChild);
              bar = document.createElement("span"); bar.className = "ux-rbar"; bar.setAttribute("aria-hidden", "true");
              td.append(bar, wrap); td.classList.add("ux-bc", "ux-rb-" + (th.dataset.bar || "n"));
            }
            bar.style.width = "calc(" + (100 * Math.max(0, v) / top).toFixed(1) + "% - 6px)";
          });
        }
        if (t.dataset.median !== undefined) {
          const m = median(vals.filter((v, k) => typeof v === "number" && counts(rows[k])));
          const sample = cells.find(td => td && typeof cellValue(td) === "number");
          const unit = sample ? (sample.textContent.trim().match(/(%|[kKMB])$/) || [""])[0] : "";
          const scale = { k: 1e3, K: 1e3, M: 1e6, B: 1e9 }[unit] || 1;
          meds.push([i, m == null ? "–" : (m / scale).toFixed(decimals(cells.filter(Boolean))) + unit]);
        }
      }
      if (t.dataset.median === undefined || rows.length < 4) continue;
      const hasRoles = rows.some(r => roleOf(r));
      const tr = document.createElement("tr");
      tr.className = "total ux-median";
      for (let i = 0; i < hr.cells.length; i++) {
        const td = document.createElement("td");
        const hit = meds.find(([j]) => j === i);
        if (i === 0) {
          td.className = "l";
          td.textContent = dps && hasRoles ? "DPS median" : rows.some(r => roleOf(r) === "tank") ? "Raid median, tanks left out" : "Raid median";
        } else if (hit) td.textContent = hit[1];
        tr.appendChild(td);
      }
      body.appendChild(tr);
    }
  }

  /* ---------- blame-free default order ---------- */
  // A per-player table with a lower-is-better rate (th[data-bar="lower"]) is
  // a table of failures. It opens in role order (tanks, healers, damage), then
  // by name, not ranked by who failed most: the bars still make the outliers
  // stand out, and a click on the column header sorts by it.
  const ROLE_ORDER = { tank: 0, healer: 1, damage: 2 };
  function blameFree() {
    for (const t of $$("table")) {
      if (!t.querySelector('th[data-bar="lower"]')) continue;
      const hr = headerRow(t), body = t.tBodies[0];
      if (!hr || !body) continue;
      // once the reader sorts by a header, leave their order alone
      if ([...hr.cells].some(th => (th.getAttribute("aria-sort") || "none") !== "none")) continue;
      const rows = [...body.rows].filter(r => r !== hr);
      const movable = rows.filter(r => !pinned(r));
      // a builder that redraws the rows (a toggle, a filter) gets them re-ordered
      if (!movable.some(r => !r.dataset.uxBf) || !movable.some(r => roleOf(r))) continue;
      movable.forEach(r => { r.dataset.uxBf = "1"; });
      t.dataset.uxBf = "1";
      const key = r => [ROLE_ORDER[roleOf(r)] ?? 3, r.cells[0].textContent.trim()];
      movable.sort((a, b) => { const x = key(a), y = key(b); return x[0] - y[0] || x[1].localeCompare(y[1]); });
      mute(() => {
        const top = rows.filter(r => pinned(r) && rows.indexOf(r) === 0);
        const bottom = rows.filter(r => pinned(r) && !top.includes(r));
        for (const r of [...top, ...movable, ...bottom]) body.appendChild(r);
      });
    }
  }

  /* ---------- sticky headers, zebra rows ---------- */
  // Long tables keep their header row in view while you scroll (desktop
  // only: a .tblwrap must stop clipping sideways for that, so only tables
  // that already fit get it). Tables that aren't heatmaps get faint stripes.
  function opaqueBg(el) {
    for (; el && el !== document.documentElement; el = el.parentElement) {
      const c = getComputedStyle(el).backgroundColor;
      if (c && c !== "transparent" && !/rgba\(.*,\s*0\)$/.test(c)) return c;
    }
    return getComputedStyle(document.body).backgroundColor || "#111";
  }
  function stickyTop() {
    let top = 0;
    for (const t of $$("#tabs, nav.tabs, .tabs")) {
      const cs = getComputedStyle(t);
      if (cs.position === "sticky" && t.offsetParent && !t.closest("[hidden]")) top = Math.max(top, t.getBoundingClientRect().height);
    }
    document.documentElement.style.setProperty("--ux-top", top + "px");
  }
  function tables() {
    const desk = innerWidth >= 1100;
    for (const t of $$("table")) {
      const rows = t.tBodies[0] ? t.tBodies[0].rows.length : 0;
      if (!t.dataset.uxZ && rows >= 6) {
        const cells = $$("tbody td", t);
        const painted = cells.filter(td => td.style.background || td.style.backgroundColor).length;
        if (painted < cells.length * 0.15) t.classList.add("ux-zebra");
        t.dataset.uxZ = "1";
      }
      const wrap = t.parentElement;
      const sticky = desk && t.tHead && rows >= 10 && t.offsetParent && (!wrap || wrap.scrollWidth <= wrap.clientWidth + 1);
      t.classList.toggle("ux-sticky", !!sticky);
      if (wrap && wrap.classList.contains("tblwrap")) wrap.classList.toggle("ux-open", !!sticky);
      if (sticky) t.style.setProperty("--ux-th-bg", opaqueBg(t));
    }
    stickyTop();
  }

  /* ---------- back button walks the tabs ---------- */
  // Builders switch tabs with history.replaceState, so Back leaves the page.
  // A tab change the reader clicked becomes a pushState instead; openHash
  // (on hashchange) reopens the right tab when they go back.
  let userTab = false;
  document.addEventListener("click", e => {
    if (e.isTrusted && e.target.closest && e.target.closest("#tabs button, nav.tabs button, .tabs button")) {
      userTab = true; setTimeout(() => { userTab = false; }, 0);
    }
  }, true);
  const rawReplace = history.replaceState.bind(history);
  history.replaceState = function (st, title, url) {
    if (userTab && url != null && new URL(url, location.href).hash !== location.hash) {
      userTab = false;
      return history.pushState(st, title, url);
    }
    return rawReplace(st, title, url);
  };

  /* ---------- pull numbers link to the fight on Warcraft Logs ---------- */
  // Builders write {report, fights: {pull: fightID}} as #wcl-pulls
  // (report_builders/pull_links.py). The leading number in every cell of a
  // column headed "Pull" becomes a link to that fight.
  let pullMap = null;
  try { pullMap = JSON.parse((document.getElementById("wcl-pulls") || {}).textContent || "null"); } catch (e) { pullMap = null; }
  function pullLinks() {
    if (!pullMap || !pullMap.report || !pullMap.fights) return;
    for (const t of $$("table")) {
      const head = t.tHead && t.tHead.rows[t.tHead.rows.length - 1];
      if (!head) continue;
      let col = -1, x = 0;
      for (const th of head.cells) {
        if (/^pull\b/i.test(th.textContent.trim()) && th.colSpan === 1) { col = x; break; }
        x += th.colSpan || 1;
      }
      if (col < 0) continue;
      for (const tb of t.tBodies) for (const tr of tb.rows) {
        const td = tr.cells[col];
        if (!td || td.dataset.uxPull || td.querySelector("a")) continue;
        td.dataset.uxPull = "1";
        const tn = [...td.childNodes].find(n => n.nodeType === 3 && n.textContent.trim());
        const m = tn && tn.textContent.match(/^(\s*)(\d+)/);
        if (!m || tn !== td.firstChild && td.firstChild.nodeType === 1) continue;
        const fid = pullMap.fights[m[2]];
        if (!fid) continue;
        const a = document.createElement("a");
        a.href = `https://www.warcraftlogs.com/reports/${encodeURIComponent(pullMap.report)}#fight=${fid}`;
        a.target = "_blank"; a.rel = "noopener";
        a.className = "ux-pull";
        a.title = `Pull ${m[2]} on Warcraft Logs`;
        a.textContent = m[2];
        const rest = tn.textContent.slice(m[0].length);
        tn.textContent = m[1];
        tn.after(a);
        if (rest) a.after(document.createTextNode(rest));
      }
    }
  }

  /* ---------- copy a section as an image ---------- */
  // Every section with a chart or a table gets a button beside its heading
  // that puts a PNG of it on the clipboard, ready to paste: the title, the
  // lede and the chart or table, without the column key or "How it's
  // counted". The renderer (html-to-image, vendored in report_ux/vendor) is
  // fetched on the first click, so pages don't carry it.
  const LIB = "/reports/_ux/html-to-image.js";
  let libP = null, fontCSS = null;
  function lib() {
    if (window.htmlToImage) return Promise.resolve(window.htmlToImage);
    return libP || (libP = new Promise((ok, no) => {
      const s = document.createElement("script");
      s.src = LIB; s.dataset.ux = "";
      s.onload = () => (window.htmlToImage ? ok(window.htmlToImage) : no(new Error("renderer missing")));
      s.onerror = () => { libP = null; no(new Error("renderer didn't load")); };
      document.head.appendChild(s);
    }));
  }
  const SHOT_SKIP = "dl.defs, details.how, details:not([open]), .ux-anchor, .ux-copy, script";
  // The renderer drops CSS-set fill and font on SVG text (axis labels come out
  // black and serif), so they are written inline for the shot and put back.
  const SVG_TEXT = ["fill", "font-family", "font-size", "font-weight", "letter-spacing", "text-anchor", "opacity"];
  function inlineSvgText(sec) {
    const saved = [];
    for (const t of $$("svg text, svg tspan", sec)) {
      const cs = getComputedStyle(t);
      saved.push([t, t.getAttribute("style")]);
      for (const k of SVG_TEXT) t.style.setProperty(k, cs.getPropertyValue(k));
    }
    return () => saved.forEach(([t, st]) => (st == null ? t.removeAttribute("style") : t.setAttribute("style", st)));
  }
  async function shoot(sec) {
    const h = await lib();
    if (fontCSS === null) fontCSS = await h.getFontEmbedCSS(sec).catch(() => "");
    const pad = 20, w = sec.offsetWidth, ht = sec.offsetHeight;
    const restore = mute(() => inlineSvgText(sec));
    return h.toBlob(sec, {
      pixelRatio: 2, backgroundColor: opaqueBg(sec), fontEmbedCSS: fontCSS || undefined,
      width: w + 2 * pad, height: ht + 2 * pad,
      style: { margin: "0", padding: pad + "px", width: w + "px", height: ht + "px", boxSizing: "content-box" },
      filter: n => !(n.nodeType === 1 && n.matches && n.matches(SHOT_SKIP)),
    }).finally(() => mute(restore));
  }
  function copyImage(sec, btn) {
    if (!navigator.clipboard || !window.ClipboardItem) { toast("This browser can't copy images"); return; }
    sec.classList.add("ux-shot"); btn.disabled = true; toast("Copying…");
    const png = shoot(sec).finally(() => { sec.classList.remove("ux-shot"); btn.disabled = false; });
    // the ClipboardItem is made inside the click, holding the promise: Safari needs that
    navigator.clipboard.write([new ClipboardItem({ "image/png": png })])
      .then(() => toast("Image copied"),
            () => toast(location.protocol === "file:" ? "Copy as image works on the live site" : "Couldn't copy the image"));
  }
  function copyButtons() {
    for (const h of $$("section h2")) {
      if (h.closest(UX) || h.querySelector(".ux-copy")) continue;
      const sec = h.closest("section");
      if (!sec || !sec.querySelector("table, svg, canvas")) continue;
      const b = document.createElement("button");
      b.type = "button"; b.className = "ux-copy"; b.textContent = "⧉";
      b.title = "Copy this as an image"; b.setAttribute("aria-label", "Copy this as an image");
      b.addEventListener("click", ev => { ev.preventDefault(); ev.stopPropagation(); copyImage(sec, b); });
      h.appendChild(b);
    }
  }

  /* ---------- print ---------- */
  // Collapsed "How it's counted" blocks print open; restored afterwards.
  // Pages print in their light theme (paper is white; most browsers drop
  // backgrounds), then go back to the reader's theme.
  let printed = [], theme = null;
  addEventListener("beforeprint", () => {
    printed = $$("details.how:not([open])");
    printed.forEach(d => { d.open = true; });
    theme = document.documentElement.getAttribute("data-theme");
    document.documentElement.setAttribute("data-theme", "light");
    tables(); // sticky headers re-read their background
  });
  addEventListener("afterprint", () => {
    printed.forEach(d => { d.open = false; }); printed = [];
    if (theme == null) document.documentElement.removeAttribute("data-theme");
    else document.documentElement.setAttribute("data-theme", theme);
    tables();
  });

  /* ---------- boot ---------- */
  function refresh() { roleIcons(); anchors(); copyButtons(); numberStyle(); rateBars(); blameFree(); $$("table").forEach(sortable); tables(); pullLinks(); if (me) mark(); }
  function boot() {
    roleIcons();
    addEventListener("resize", () => tables());
    document.addEventListener("click", () => setTimeout(tables, 0));
    anchors();
    copyButtons();
    numberStyle();
    rateBars();
    blameFree();
    $$("table").forEach(sortable);
    tables();
    pullLinks();
    const names = roster();
    if (names.length >= 3) findBar(names);
    if (me) mark();
    contents();
    keepPlace();
    a11y();
    new MutationObserver(() => syncA11y())
      .observe(document.body, { attributes: true, attributeFilter: ["class"], subtree: true });
    openHash();
    addEventListener("hashchange", openHash);
    let t;
    new MutationObserver(ms => {
      if (muting) return;
      if (ms.every(m => [...m.addedNodes, ...m.removedNodes].every(n => n.nodeType !== 1 || n.closest && n.closest(UX)))) return;
      clearTimeout(t); t = setTimeout(() => mute(refresh), 200);
    }).observe(document.body, { childList: true, subtree: true });
  }
  if (document.readyState === "complete") setTimeout(boot, 0);
  else addEventListener("load", () => setTimeout(boot, 0));
})();
