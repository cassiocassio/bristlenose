// The need-to-know box in jsdom: what a person would see, with the clock pinned.
//   node tests/home_need_dom.js <page.html>   (env HOME_NOW_S = the pinned clock, epoch seconds)
"use strict";
const fs = require("fs"), path = require("path");
const ROOT = path.resolve(__dirname, "..");
let JSDOM, VirtualConsole;
try { ({ JSDOM, VirtualConsole } = require(path.join(ROOT, "frontend", "node_modules", "jsdom"))); }
catch (e) { console.error("SKIPPED, NOT PASSED: frontend/node_modules/jsdom is absent"); process.exit(3); }
const NOW = Number(process.env.HOME_NOW_S) * 1000, errors = [];
const vc = new VirtualConsole(); vc.on("jsdomError", e => errors.push(String(e.message || e)));
const dom = new JSDOM(fs.readFileSync(process.argv[2], "utf8"), { runScripts: "dangerously", pretendToBeVisual: true, virtualConsole: vc,
  beforeParse(w) { const RD = w.Date; class FD extends RD { constructor(...a) { if (a.length === 0) super(NOW); else super(...a); } static now() { return NOW; } } w.Date = FD; } });
const d = dom.window.document;
let fails = 0;
const ok = (n, c, x) => { if (!c) { fails++; console.log("FAIL " + n + (x ? "\n  " + x : "")); } };
ok("no script error", errors.length === 0, errors.join(" | "));
const clocks = Array.from(d.querySelectorAll("li.nc"));
ok("three clocks", clocks.length === 3, String(clocks.length));
const [inside, outside, past] = clocks;
ok("inside its lead time: marked", inside.classList.contains("hot") && !inside.querySelector(".mk").hidden && !inside.querySelector(".vh").hidden);
ok("inside: days worked out from the clock", inside.querySelector(".a").textContent === "29 days", inside.querySelector(".a").textContent);
ok("outside its lead time: not marked, marker hidden", !outside.classList.contains("hot") && outside.querySelector(".mk").hidden);
ok("past: says expired", past.querySelector(".a").textContent === "expired" && past.classList.contains("hot"));
ok("the shaded span is the lead time", inside.querySelector(".ld").style.width === "30%" && outside.querySelector(".ld").style.width === "14%");
ok("the dot sits at the days left", inside.querySelector(".dt").style.left === "29%" && outside.querySelector(".dt").style.left === "39%");
const since = d.querySelector("[data-since]");
ok("a waiting row's age comes from the clock", !!since && /24 h ago|1 day/.test(since.textContent), since && since.textContent);
const a = d.querySelector(".nc a");
ok("a safe outside link is a link with noopener", !!a && a.href.startsWith("https://github.com/cassiocassio/") && /noopener/.test(a.rel), a && a.outerHTML);
ok("an unsafe link is plain text", Array.from(d.querySelectorAll(".need a")).every(x => !/evil\.example/.test(x.href)));
ok("hostile text stays text", d.querySelector(".need").textContent.includes("<img src=x onerror=alert(1)>") && !d.querySelector("img"));
ok("the not-checked line is shown", /Not checked: DreamHost mail/.test(d.querySelector(".nfoot").textContent));
ok("no calm line when something is hot", !d.querySelector(".ncalm"));
console.log(fails ? fails + " failed" : "ok");
process.exit(fails ? 1 : 0);
