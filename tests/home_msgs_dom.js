// The written-feedback rows in jsdom: a stranger's words are text, each row opens on click, at most 8.
//   node tests/home_msgs_dom.js <page.html>
"use strict";
const fs = require("fs"), path = require("path");
let JSDOM, VirtualConsole;
try { ({ JSDOM, VirtualConsole } = require(path.join(path.resolve(__dirname, ".."), "frontend", "node_modules", "jsdom"))); }
catch (e) { console.error("SKIPPED, NOT PASSED: frontend/node_modules/jsdom is absent"); process.exit(3); }
const errors = [], vc = new VirtualConsole(); vc.on("jsdomError", e => errors.push(String(e.message || e)));
const d = new JSDOM(fs.readFileSync(process.argv[2], "utf8"), { runScripts: "dangerously", virtualConsole: vc }).window.document;
let fails = 0;
const ok = (n, c, x) => { if (!c) { fails++; console.log("FAIL " + n + (x ? "\n  " + x : "")); } };
ok("no script error", errors.length === 0, errors.join(" | "));
const rows = Array.from(d.querySelectorAll(".msgs details"));
ok("eight rows, no more", rows.length === 8, String(rows.length));
ok("each row opens on click (a details element)", rows.every(r => r.querySelector("summary")));
ok("the summary is the short text, the body the full text", rows[0].querySelector("summary").textContent.includes("…") && rows[0].querySelector(".mfull").textContent.length === 200);
ok("hostile words stay text", !d.querySelector("img") && d.querySelector(".msgs").textContent.includes("<img src=x onerror=alert(1)>"));
ok("a problem report is labelled problem", /problem/.test(rows[0].querySelector(".rt").textContent));
console.log(fails ? fails + " failed" : "ok");
process.exit(fails ? 1 : 0);
