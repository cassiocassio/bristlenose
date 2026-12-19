/* home-page.js: draws the home page from the JSON block and keeps its ages true.
 * Inlined by scripts/home.py. Needs window.HomeFreshness (home-freshness.js) loaded first.
 * RENDER RULE: strings from the data go in through textContent on created nodes only.
 */
(function () {
  "use strict";
  var DATA;
  try { DATA = JSON.parse(document.getElementById("home-data").textContent); }
  catch (e) { document.getElementById("sum").textContent = "? the page data could not be read"; return; }
  var H = window.HomeFreshness;
  var SVGNS = "http://www.w3.org/2000/svg";
  var panelEls = [];

  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined && text !== null) n.textContent = String(text);
    return n;
  }
  function svg(tag, attrs) {
    var n = document.createElementNS(SVGNS, tag);
    for (var k in attrs) { if (Object.prototype.hasOwnProperty.call(attrs, k)) n.setAttribute(k, String(attrs[k])); }
    return n;
  }
  function svgText(x, y, text, anchor) {
    var t = svg("text", { x: x, y: y });
    if (anchor) t.setAttribute("text-anchor", anchor);
    t.textContent = String(text);
    return t;
  }
  function num(x, d) { return typeof x === "number" && isFinite(x) ? x : (d || 0); }

  /* A link is made only for file: and localhost URLs, and https URLs that start with one of these fixed
     prefixes (the same list as EXTERNAL_PREFIXES in home_lib.py; a test keeps them equal). Anything else
     is shown as plain text. */
  var EXTERNAL_PREFIXES = [
    "https://github.com/cassiocassio/",
    "https://pypi.org/project/bristlenose/",
    "https://snapcraft.io/bristlenose",
    "https://copr.fedorainfracloud.org/coprs/",
    "https://appstoreconnect.apple.com/apps/6790750936",
    "https://developer.apple.com/account",
    "https://bristlenose.app/"
  ];
  function safeHref(u) {
    try {
      var s = String(u), x = new URL(s);
      if (x.protocol === "file:") return x.href;
      if (x.protocol === "http:" && (x.hostname === "localhost" || x.hostname === "127.0.0.1")) return x.href;
      if (x.protocol === "https:" && !x.username && !x.port && EXTERNAL_PREFIXES.some(function (pre) { return s.indexOf(pre) === 0; })) return x.href;
    } catch (e) { /* not a URL */ }
    return null;
  }
  /* A node with this text that is a link when the data gave a safe one. Outside links get noopener. */
  function linked(node, link) {
    var href = link ? safeHref(link) : null;
    if (!href) return node;
    var a = el("a", null, node.textContent); a.href = href;
    if (href.indexOf("https:") === 0) a.rel = "noopener noreferrer";
    node.textContent = ""; node.appendChild(a);
    return node;
  }

  var UTC_DATE = new Intl.DateTimeFormat("en-GB", { timeZone: "UTC", day: "numeric", month: "short", year: "numeric" });   // a date-only expiry is a UTC date: London time would roll 23:59 UTC over to the next day in summer
  var LONDON_TIME = new Intl.DateTimeFormat("en-GB", { timeZone: "Europe/London", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });

  /* ---- body renderers: one per kind the panels use ---- */
  var BODY = {
    kpis: function (b) {
      var d = el("div", "kpis");
      (b.items || []).forEach(function (k) {
        var kp = el("div", "kpi"), n = el("div", "n");
        var href = k.link ? safeHref(k.link) : null;
        if (href) { var a = el("a", null, k.n); a.href = href; n.appendChild(a); } else { n.textContent = String(k.n); }
        if (k.of !== undefined) { var o = el("span", null, " / " + k.of); o.style.cssText = "font-size:12px;color:var(--mute)"; n.appendChild(o); }
        kp.appendChild(n); kp.appendChild(el("div", "l", k.l)); d.appendChild(kp);
      });
      return d;
    },
    split: function (b) {
      var w = el("div");
      w.appendChild(el("div", "cap", b.title));
      var bar = el("div", "bar"); bar.setAttribute("role", "img"); bar.setAttribute("aria-label", b.aria || "");
      var total = (b.parts || []).reduce(function (s, p) { return s + num(p.n); }, 0) || 1;
      (b.parts || []).forEach(function (p) {
        var i = document.createElement("i"); i.style.width = (100 * num(p.n) / total) + "%"; i.style.background = "var(" + (p.color || "--skip") + ")"; bar.appendChild(i);
      });
      w.appendChild(bar);
      w.appendChild(el("div", "m", (b.parts || []).map(function (p) { return p.l + " " + p.n; }).join(" · ") + (b.note ? " " + b.note : "")));
      return w;
    },
    area: function (b) {          /* two stacked series: lower (opted in) under upper (not opted in); the edge is all */
      var W = 400, Hh = 110, L = 26, R = 4, T = 8, B = 20, pts = b.points || [];
      var top = Math.max.apply(null, [1].concat(pts.map(function (p) { return num(p.all); })));
      var x = function (i) { return L + i * (W - L - R) / Math.max(1, pts.length - 1); };
      var y = function (v) { return T + (Hh - T - B) * (1 - v / top); };
      var s = svg("svg", { viewBox: "0 0 " + W + " " + Hh, width: W, height: Hh, role: "img", "aria-label": b.aria || "" });
      [0, 0.5, 1].forEach(function (f) { s.appendChild(svg("line", { "class": "gl", x1: L, x2: W - R, y1: y(top * f), y2: y(top * f) })); });
      function path(vals, base) {
        if (!vals.length) return "";
        var up = vals.map(function (v, i) { return x(i).toFixed(1) + " " + y(v).toFixed(1); });
        var lo = vals.map(function (v, i) { return x(i).toFixed(1) + " " + y(base ? base[i] : 0).toFixed(1); }).reverse();
        return "M" + up.join(" L") + " L" + lo.join(" L") + " Z";
      }
      var all = pts.map(function (p) { return num(p.all); }), opt = pts.map(function (p) { return num(p.opt); });
      s.appendChild(svg("path", { d: path(all, opt), fill: "var(--s-a)", "fill-opacity": ".55" }));
      s.appendChild(svg("path", { d: path(opt, null), fill: "var(--s-b)", "fill-opacity": ".85" }));
      s.appendChild(svg("path", { d: "M" + all.map(function (v, i) { return x(i).toFixed(1) + " " + y(v).toFixed(1); }).join(" L"), fill: "none", stroke: "var(--s-a)", "stroke-width": "1.5" }));
      s.appendChild(svg("path", { d: "M" + opt.map(function (v, i) { return x(i).toFixed(1) + " " + y(v).toFixed(1); }).join(" L"), fill: "none", stroke: "var(--ink)", "stroke-width": "1.5" }));
      s.appendChild(svgText(0, y(top) + 3, Math.round(top))); s.appendChild(svgText(0, y(0) + 3, "0"));
      s.appendChild(svgText(L, Hh - 4, b.first_label || "")); s.appendChild(svgText(W - R, Hh - 4, b.last_label || "", "end"));
      var w = el("div"); w.appendChild(s);
      var leg = el("div", "m");               /* the legend keys the series colours, so it is drawn in them */
      [["--s-b", "opted in (lower)"], ["--s-a", "not opted in (upper)"]].forEach(function (k) {
        var sw = el("span", null, "\u25a0 "); sw.style.color = "var(" + k[0] + ")"; leg.appendChild(sw); leg.appendChild(document.createTextNode(k[1] + "  "));
      });
      leg.appendChild(document.createTextNode("\u00b7 the outline is the opted-in edge"));
      w.appendChild(leg);
      return w;
    },
    line: function (b) {          /* one series, optional straight-line plan */
      var W = 300, Hh = 120, L = 26, R = 6, T = 8, B = 22, pts = b.points || [], top = Math.max(1, num(b.top, 1));
      var x = function (i) { return L + i * (W - L - R) / Math.max(1, pts.length - 1); };
      var y = function (v) { return T + (Hh - T - B) * (1 - v / top); };
      var s = svg("svg", { viewBox: "0 0 " + W + " " + Hh, width: W, height: Hh, role: "img", "aria-label": b.aria || "" });
      [0, 0.5, 1].forEach(function (f) { s.appendChild(svg("line", { "class": "gl", x1: L, x2: W - R, y1: y(top * f), y2: y(top * f) })); });
      if (b.plan && pts.length > 1) s.appendChild(svg("path", { d: "M" + x(0) + " " + y(top) + " L" + x(pts.length - 1) + " " + y(0), stroke: "var(--mute)", "stroke-dasharray": "3 4", fill: "none" }));
      if (pts.length) s.appendChild(svg("path", { d: "M" + pts.map(function (v, i) { return x(i).toFixed(1) + " " + y(num(v)).toFixed(1); }).join(" L"), stroke: "var(--s-open)", "stroke-width": "2", fill: "none" }));
      s.appendChild(svgText(0, y(top) + 3, top)); s.appendChild(svgText(0, y(0) + 3, "0"));
      s.appendChild(svgText(L, Hh - 4, b.first_label || "")); s.appendChild(svgText(W - R, Hh - 4, b.last_label || "", "end"));
      return s;
    },
    bars: function (b) {          /* a histogram with the counts printed on the bars */
      var items = b.items || [], W = 300, Hh = 120, top = Math.max.apply(null, [1].concat(items.map(function (i) { return num(i.n); })));
      var s = svg("svg", { viewBox: "0 0 " + W + " " + Hh, width: W, height: Hh, role: "img", "aria-label": b.aria || "" });
      s.appendChild(svg("line", { "class": "gl", x1: 10, x2: W - 10, y1: 94, y2: 94 }));
      var bw = 40, gap = (W - 20 - items.length * bw) / Math.max(1, items.length - 1);
      items.forEach(function (it, i) {
        var h = 76 * num(it.n) / top, x = 10 + i * (bw + gap);
        s.appendChild(svg("rect", { x: x, y: 94 - h, width: bw, height: h, fill: "var(--s-a)" }));
        s.appendChild(svgText(x + bw / 2, 94 - h - 4, it.n, "middle"));
        s.appendChild(svgText(x + bw / 2, 108, it.l, "middle"));
      });
      return s;
    },
    stations: function (b) {
      var d = el("div", "line"); d.setAttribute("role", "img"); d.setAttribute("aria-label", b.aria || "");
      (b.items || []).forEach(function (st) {
        var s = el("div", "st " + (st.state === "ok" ? "ok" : st.state === "bad" ? "bad" : st.note === "skipped" ? "skip" : st.note === "could not look" ? "unknown" : ""));
        s.appendChild(document.createElement("i")); s.appendChild(linked(el("b", null, st.name), st.link));
        if (st.note) s.appendChild(el("small", null, st.note));
        d.appendChild(s);
      });
      return d;
    },
    pills: function (b) {
      var d = el("div");
      (b.items || []).forEach(function (p) { d.appendChild(linked(el("span", "pill " + (p.tone || ""), p.text), p.link)); d.appendChild(document.createTextNode(" ")); });
      return d;
    },
    progress: function (b) {
      var w = el("div"), bar = el("div", "bar"); bar.setAttribute("role", "img"); bar.setAttribute("aria-label", b.aria || "");
      var i = document.createElement("i"); i.style.width = (100 * num(b.done) / Math.max(1, num(b.total, 1))) + "%"; i.style.background = "var(--ok)"; bar.appendChild(i);
      w.appendChild(bar);
      if (b.items && b.items.length) { var ul = el("ul", "plain"); b.items.forEach(function (t) { ul.appendChild(el("li", null, t)); }); w.appendChild(ul); }
      return w;
    },
    expiries: function (b) {      /* rows carry their own epoch; days left is worked out in the page, from the clock */
      var t = document.createElement("table"), hr = document.createElement("tr");
      ["What", "Date", "Days left"].forEach(function (h) { var th = el("th", null, h); th.scope = "col"; hr.appendChild(th); });
      t.appendChild(hr);
      (b.rows || []).forEach(function (r) {
        var tr = document.createElement("tr"), what = linked(el("td", null, r.what), r.link), date = el("td"), days = el("td", "n");
        if (typeof r.epoch === "number" && isFinite(r.epoch)) {
          date.textContent = UTC_DATE.format(new Date(r.epoch * 1000));
          days.setAttribute("data-epoch", String(r.epoch));
        } else { date.textContent = "unknown"; days.textContent = "? unknown"; }
        tr.appendChild(what); tr.appendChild(date); tr.appendChild(days); t.appendChild(tr);
      });
      return t;
    },
    age: function (b) {           /* "Latest rating: 21 days ago": worked out from the clock, never stored as text */
      var d = el("div", "m");
      d.setAttribute("data-label", String(b.label));
      if (typeof b.epoch === "number" && isFinite(b.epoch)) d.setAttribute("data-ago-epoch", String(b.epoch));
      else d.textContent = b.label + ": none";
      return d;
    },
    text: function (b) { return linked(el("div", null, b.text), b.link); },
    messages: function (b) {      /* the last written feedback messages: a stranger's words, so text only; each opens on click */
      var w = el("div", "msgs");
      w.appendChild(el("div", "cap", "Latest written feedback (click to read)"));
      (b.items || []).slice(0, 8).forEach(function (m) {
        var d = document.createElement("details"), s = document.createElement("summary");
        var r = String(m.rating || "other");
        s.appendChild(el("span", "rt rt-" + (r === "hate" || r === "dislike" ? "neg" : r === "like" || r === "love" ? "pos" : "mid"), (m.problem ? "problem" : r)));
        if (typeof m.epoch === "number" && isFinite(m.epoch)) s.appendChild(el("span", "m", " " + UTC_DATE.format(new Date(m.epoch * 1000)) + " "));
        s.appendChild(document.createTextNode(String(m.short || m.text || "")));
        d.appendChild(s);
        var full = el("div", "mfull", String(m.text || ""));
        d.appendChild(full);
        if (m.version) d.appendChild(el("div", "m", "version " + m.version));
        w.appendChild(d);
      });
      return w;
    },
    need: function (b) {          /* the box that says what to do today; every figure on it is worked out from the clock */
      var w = el("div", "need");
      function section(head, rows) {
        var s = el("section", "nsec"); s.setAttribute("aria-label", head); s.appendChild(el("h3", null, head));
        var ul = el("ul", "nrows"); rows.forEach(function (r) { ul.appendChild(r); }); s.appendChild(ul); w.appendChild(s);
      }
      function marker() {
        var f = document.createDocumentFragment(), m = el("span", "mk", "\u25b2 "); m.setAttribute("aria-hidden", "true"); m.hidden = true;
        var v = el("span", "vh", "Needs action: "); v.hidden = true; f.appendChild(m); f.appendChild(v); return f;
      }
      function textRow(r) {
        var li = el("li", "nr"), t = el("span", "t");
        if (r.hot) { t.className = "t hot"; var m = el("span", "mk", "\u25b2 "); m.setAttribute("aria-hidden", "true"); var v = el("span", "vh", "Needs action: "); t.appendChild(m); t.appendChild(v); }
        t.appendChild(linked(el("span", null, r.text), r.link)); li.appendChild(t);
        if (typeof r.since === "number" && isFinite(r.since)) { var a = el("span", "a"); a.setAttribute("data-since", String(r.since)); li.appendChild(a); }
        return li;
      }
      if ((b.waiting || []).length) section("Waiting on a person", b.waiting.map(textRow));
      if ((b.stuck || []).length) section("Stuck or owed", b.stuck.map(textRow));
      var clocks = (b.clocks || []).filter(function (c) { return typeof c.epoch === "number" && isFinite(c.epoch); });
      if (clocks.length) {
        section("Clocks", clocks.map(function (c) {
          var li = el("li", "nc"), t = el("span", "t");
          t.appendChild(marker()); t.appendChild(linked(el("span", null, c.what), c.link));
          if (c.fix) t.appendChild(el("span", "w", " \u00b7 " + c.fix));
          var bar = el("span", "nbar"); bar.setAttribute("aria-hidden", "true");
          var ld = el("i", "ld"); ld.style.width = Math.min(100, num(c.lead, 14)) + "%"; bar.appendChild(ld);
          bar.appendChild(el("i", "dt"));
          var a = el("span", "a"); li.setAttribute("data-epoch", String(c.epoch)); li.setAttribute("data-lead", String(num(c.lead, 14)));
          li.appendChild(t); li.appendChild(bar); li.appendChild(a); return li;
        }));
        w.appendChild(el("p", "ncap", "Each bar is the next 100 days; the shaded part is the time the fix needs. \u25b2 means inside that time."));
      }
      var foot = el("div", "nfoot");
      (b.quiet || []).forEach(function (q) { var p = el("p"); p.appendChild(el("b", null, "Quiet: ")); p.appendChild(document.createTextNode(q)); foot.appendChild(p); });
      if ((b.not_checked || []).length) { var p2 = el("p"); p2.appendChild(el("b", null, "Not checked: ")); p2.appendChild(document.createTextNode(b.not_checked.join(", "))); foot.appendChild(p2); }
      if (!(b.waiting || []).length && !(b.stuck || []).length) w.insertBefore(el("p", "ncalm", "Nothing is waiting on you."), w.firstChild);
      w.appendChild(foot);
      return w;
    }
  };

  function paintAges(nowMs) {
    document.querySelectorAll("[data-ago-epoch]").forEach(function (d) {
      d.textContent = d.getAttribute("data-label") + ": " + H.ago(nowMs / 1000 - Number(d.getAttribute("data-ago-epoch")));
    });
  }

  function paintExpiries(nowMs) {
    document.querySelectorAll("td[data-epoch]").forEach(function (td) {
      var left = Math.floor((Number(td.getAttribute("data-epoch")) * 1000 - nowMs) / 86400000);
      td.textContent = "";
      if (left < 60) {
        var mark = el("span", null, "▲ "); mark.setAttribute("aria-hidden", "true"); td.appendChild(mark);
        td.appendChild(document.createTextNode(left < 0 ? "expired" : left + " · soon"));
      } else { td.textContent = String(left); }
    });
  }

  function paintNeed(nowMs) {
    document.querySelectorAll("li.nc[data-epoch]").forEach(function (li) {
      var left = Math.floor((Number(li.getAttribute("data-epoch")) * 1000 - nowMs) / 86400000), lead = Number(li.getAttribute("data-lead"));
      var hot = left <= lead;
      li.className = "nc" + (hot ? " hot" : "");
      li.querySelectorAll(".mk, .vh").forEach(function (n) { n.hidden = !hot; });
      li.querySelector(".a").textContent = left < 0 ? "expired" : left + " days";
      var dt = li.querySelector(".dt"); dt.style.left = Math.max(0, Math.min(100, left)) + "%";
    });
    document.querySelectorAll("[data-since]").forEach(function (a) { a.textContent = H.ago(nowMs / 1000 - Number(a.getAttribute("data-since"))); });
  }

  function buildPanel(p) {
    var sec = el("section", "panel" + (p.span === 2 ? " span2" : ""));
    sec.setAttribute("data-id", String(p.id));
    var ph = el("div", "ph"), h = el("h2", "cap");
    var href = p.link ? safeHref(p.link) : null;
    if (href) { var a = el("a", null, p.title); a.href = href; if (p.link_note) a.title = p.link_note; h.appendChild(a); } else { h.textContent = String(p.title); }
    ph.appendChild(h);
    var fr = el("span", "fresh"); ph.appendChild(fr); sec.appendChild(ph);
    var frag = document.createDocumentFragment(), drew = true;
    try {
      (p.body || []).forEach(function (b) { var f = BODY[b.kind]; if (!f) throw new Error("unknown body kind"); frag.appendChild(f(b)); });
    } catch (e) { drew = false; }
    if (drew) sec.appendChild(frag); else sec.appendChild(el("div", "m", "? could not draw this panel"));
    (p.facts || []).forEach(function (t) { sec.appendChild(el("div", "m", t)); });
    var why = el("div", "why"); why.hidden = true; sec.appendChild(why);
    if (p.src) sec.appendChild(el("div", "src", p.src));
    return { p: p, sec: sec, fr: fr, why: why };
  }

  function build() {
    var grid = document.getElementById("grid");
    DATA.panels.forEach(function (p) {
      var e;
      try { e = buildPanel(p); }
      catch (err) {
        var sec = el("section", "panel"), ph = el("div", "ph"), h = el("h2", "cap", "panel"), fr = el("span", "fresh");
        ph.appendChild(h); ph.appendChild(fr); sec.appendChild(ph); sec.appendChild(el("div", "m", "? could not draw this panel"));
        var why = el("div", "why"); why.hidden = true; sec.appendChild(why);
        e = { p: { status: "unknown" }, sec: sec, fr: fr, why: why };
      }
      grid.appendChild(e.sec);
      panelEls.push(e);
    });
  }

  /* Recomputed from the clock on load and whenever the page is looked at again; no ticking interval. */
  function paint() {
    var now = Date.now();
    panelEls.forEach(function (e) {
      var f = H.freshness(e.p, now);
      e.sec.setAttribute("data-state", f.state);
      e.fr.textContent = f.words;
      e.fr.title = typeof e.p.as_of === "number" && isFinite(e.p.as_of) ? LONDON_TIME.format(new Date(e.p.as_of * 1000)) + " London" : "";
      var msg = f.note || (e.p.error ? String(e.p.error) : "");
      if (f.state === "unknown" && e.p.error) msg = String(e.p.error);
      e.why.hidden = !msg; e.why.textContent = msg;
      e.why.className = "why" + (f.state === "unknown" ? " unknown" : "");
    });
    var c = H.summary(DATA.panels, now), parts = [c.fresh + " fresh"];
    if (c.old) parts.push(c.old + " old");
    if (c.unknown) parts.push(c.unknown + " unknown");
    if (c.nodata) parts.push(c.nodata + " no data");
    var s = document.getElementById("sum"), next = parts.join(" · ");
    var cls = "pill " + (c.unknown ? "unknown" : c.old ? "warn" : c.nodata ? "" : "ok");
    if (s.textContent !== next) s.textContent = next;     // a live region: rewriting identical text makes screen readers repeat it
    if (s.className !== cls) s.className = cls;
    document.getElementById("again").hidden = !c.runAgain;
    var pa = H.pageAge(DATA.built_at, now);
    document.getElementById("built").textContent = pa.words;
    document.getElementById("stale24").hidden = !pa.stale;
    paintExpiries(now);
    paintAges(now);
    paintNeed(now);
  }

  build();
  paint();
  document.addEventListener("visibilitychange", function () { if (!document.hidden) paint(); });
  window.addEventListener("focus", paint);
})();
