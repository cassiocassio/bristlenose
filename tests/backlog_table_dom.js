// The Bugs table's own script, run in jsdom against a stub of the home server: the dropdowns, what they send, what they show.
//   node tests/backlog_table_dom.js <built backlog.html>
"use strict";
const fs = require("fs"), path = require("path");
let JSDOM, VirtualConsole;
const roots = [path.join(path.resolve(__dirname, ".."), "frontend", "node_modules", "jsdom")];
if (process.env.JSDOM_DIR) roots.unshift(process.env.JSDOM_DIR);
for (const r of roots) { try { ({ JSDOM, VirtualConsole } = require(r)); break; } catch (e) { /* next */ } }
if (!JSDOM) { console.error("SKIPPED, NOT PASSED: jsdom is absent"); process.exit(3); }
const crypto = require("crypto");
const RAW = fs.readFileSync(process.argv[2], "utf8");
// the page as built, but with the table's own categories and priorities in its data (the test extractor has none)
const mk = (t, cat, mos) => ({ id: t, title: t, excerpt: "- **" + t + "**", status: "open", len: 10, cat, mos, last: "2026-11-01", h: crypto.createHash("sha256").update("- **" + t + "**").digest("hex"), w: null, card: null });
const DATA = { items: [mk("One", "2. Broken", "none"), mk("Two", "2. Broken", "Must"), mk("Three", "1. Missing", "none"), mk("Four", "1. Missing", "Should")], today: "2026-12-01" };
const SRC = RAW.split('id="data">')[0] + 'id="data">' + JSON.stringify(DATA) + "</script>" + RAW.split('id="data">')[1].split("</script>").slice(1).join("</script>");
const posts = []; let fails = 0;
const ok = (n, c, x) => { if (!c) { fails++; console.log("FAIL " + n + (x ? "\n  " + x : "")); } };
const wait = (ms) => new Promise((r) => setTimeout(r, ms || 60));
function run(opts) {
  opts = opts || {};
  const errors = [], vc = new VirtualConsole(); vc.on("jsdomError", (e) => errors.push(String(e.message || e)));
  const html = opts.noKey ? SRC : SRC.replace("<head>", '<head><meta name="bn-wave" content="' + "k".repeat(64) + '">');
  const dom = new JSDOM(html, { url: "http://localhost:8686/d/bugs", runScripts: "dangerously", virtualConsole: vc, pretendToBeVisual: true,
    beforeParse(w) {
      w.fetch = (p, o) => {
        const reply = (obj) => Promise.resolve({ json: () => Promise.resolve(obj) });
        if (o.method === "POST") { posts.push(o.body); return reply(opts.post ? opts.post(JSON.parse(o.body)) : { ok: false, code: "bad_target" }); }
        return reply({ ok: true, board: [] });
      };
    } });
  return { w: dom.window, d: dom.window.document, errors };
}
const row = (d, t) => Array.from(d.querySelectorAll("#body tr")).find((r) => !r.classList.contains("read") && r.textContent.indexOf(t) >= 0);
const sels = (r) => r && Array.from(r.querySelectorAll("select"));
const choose = (s, v) => { s.value = v; s.dispatchEvent(new s.ownerDocument.defaultView.Event("change", { bubbles: true })); };
(async () => {
  let s = run(); await wait();
  ok("no script error", s.errors.length === 0, s.errors.join("|"));
  let r = row(s.d, "One"); let [cat, pri, st] = sels(r) || [];
  ok("category, priority and status are dropdowns", !!cat && !!pri && !!st);
  ok("each is named for a screen reader", /^Category: /.test(cat.getAttribute("aria-label")) && /^Priority: /.test(pri.getAttribute("aria-label")) && /^Status: /.test(st.getAttribute("aria-label")));
  const dis = (sel) => Array.from(sel.options).filter((o) => o.disabled).map((o) => o.value);
  ok("a priority that category has no list for is offered but not choosable", dis(pri).indexOf("Icebox") >= 0 && dis(pri).indexOf("Must") < 0, dis(pri).join());
  ok("the status choices are open and done", Array.from(st.options).map((o) => o.value).join() === "open,done");

  // a priority change sends the field command and the row follows what the server says
  s = run({ post: (b) => ({ ok: true, changed: true, card: null, cat: "2. Broken", mos: b.value, status: "open", h: b.h }) }); await wait();
  [cat, pri, st] = sels(row(s.d, "One")); choose(pri, "Must"); await wait();
  const b = JSON.parse(posts[posts.length - 1]);
  ok("it sent op field, the item's hash, the field and the value", b.op === "field" && b.field === "mos" && b.value === "Must" && /^[0-9a-f]{64}$/.test(b.h), posts[posts.length - 1]);
  ok("the row shows the new priority and keeps its place", sels(row(s.d, "One"))[1].value === "Must");
  ok("focus stays on the control that was used", s.d.activeElement && s.d.activeElement.tagName === "SELECT" && /^Priority/.test(s.d.activeElement.getAttribute("aria-label")), String(s.d.activeElement && s.d.activeElement.outerHTML));
  ok("the change is announced", /Priority changed/.test(s.d.getElementById("ok").textContent));

  // a status change takes the item's new hash
  const nh = "e".repeat(64);
  s = run({ post: () => ({ ok: true, changed: true, card: null, cat: "2. Broken", mos: "none", status: "done", h: nh }) }); await wait();
  [cat, pri, st] = sels(row(s.d, "One")); choose(st, "done"); await wait();
  ok("the row is still there (pinned) and reads done", sels(row(s.d, "One"))[2].value === "done");
  const again = JSON.parse(posts[posts.length - 1]); posts.length = 0;
  [cat, pri, st] = sels(row(s.d, "One")); choose(st, "open"); await wait();
  ok("the next change names the item by its new hash", JSON.parse(posts[0]).h === nh, posts[0]);

  // a refusal puts the dropdown back and says why in words
  s = run({ post: () => ({ ok: false, code: "no_place" }) }); await wait();
  [cat, pri, st] = sels(row(s.d, "One")); choose(pri, "Must"); await wait();
  ok("a refused change is shown as it was", sels(row(s.d, "One"))[1].value === "none");
  ok("and says why in plain words", /no list for that priority/.test(s.d.getElementById("msg").textContent), s.d.getElementById("msg").textContent);
  s = run({ post: () => ({ ok: false, code: "brand_new" }) }); await wait();
  choose(sels(row(s.d, "One"))[1], "Must"); await wait();
  ok("an unknown code never prints undefined", !/undefined|brand_new/.test(s.d.getElementById("msg").textContent) && s.d.getElementById("msg").textContent.length > 10);

  // without the key there are no dropdowns, only words
  s = run({ noKey: true }); await wait();
  ok("no key, no dropdowns", !s.d.querySelector("select#none") && sels(row(s.d, "One")).length === 0);

  for (const p of posts) console.log("POST " + p);
  console.log(fails ? fails + " failed" : "ok");
  process.exit(fails ? 1 : 0);
})().catch((e) => { console.log("FAIL threw " + (e && e.stack || e)); process.exit(1); });
