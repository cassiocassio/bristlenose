// The Wave page's own script, run in jsdom against a stub of the home server: what it sends, what it shows, where focus goes.
//   node tests/wave_board_dom.js <built wave.html>
// Prints "POST <json>" for every command the page sent (the pytest side feeds each to wave_api.parse), then "ok" or the failures.
"use strict";
const fs = require("fs"), path = require("path");
let JSDOM, VirtualConsole;
const roots = [path.join(path.resolve(__dirname, ".."), "frontend", "node_modules", "jsdom")];
if (process.env.JSDOM_DIR) roots.unshift(process.env.JSDOM_DIR);
for (const r of roots) { try { ({ JSDOM, VirtualConsole } = require(r)); break; } catch (e) { /* try the next */ } }
if (!JSDOM) { console.error("SKIPPED, NOT PASSED: jsdom is absent (set JSDOM_DIR or install frontend/node_modules)"); process.exit(3); }

const SRC = fs.readFileSync(process.argv[2], "utf8");
const DATA = JSON.parse(SRC.split('id="data">')[1].split("</script>")[0]);
const posts = [];
let fails = 0;
const ok = (n, c, x) => { if (!c) { fails++; console.log("FAIL " + n + (x ? "\n  " + x : "")); } };
const wait = (ms) => new Promise((r) => setTimeout(r, ms || 60));

// a stub of the server: the "file" is a list of cards; a POST changes it; a GET reads it
function run(opts) {
  opts = opts || {};
  const errors = [], vc = new VirtualConsole(); vc.on("jsdomError", (e) => errors.push(String(e.message || e)));
  const file = (opts.file || DATA.items.filter((i) => i.w).map((i) => ({ card: i.card, h: i.h, state: i.w }))).map((c) => Object.assign({}, c));
  const gets = { n: 0 }, ctl = { holdFirstGet: opts.holdFirstGet || null };
  const html = opts.noKey ? SRC : SRC.replace("<head>", '<head><meta name="bn-wave" content="' + "k".repeat(64) + '">');
  const dom = new JSDOM(opts.html ? opts.html(html) : html, {
    url: "http://localhost:8686/d/wave", runScripts: "dangerously", virtualConsole: vc, pretendToBeVisual: true,
    beforeParse(w) {
      w.fetch = (p, o) => {
        const reply = (obj) => Promise.resolve({ json: () => Promise.resolve(obj) });
        if (o.method === "POST") {
          const b = JSON.parse(o.body); posts.push(o.body);
          if (opts.post) { const r = opts.post(b, file); if (r) return reply(r); }
          const c = file.find((x) => x.card === b.card);
          if (!c) return reply({ ok: false, code: "no_such_card" });
          if (b.op === "unsend") file.splice(file.indexOf(c), 1); else c.state = b.state;
          return reply({ ok: true, changed: true, card: b.card });
        }
        if (p === "/api/wave") {
          gets.n++;
          const snap = { ok: true, board: file.map((c) => Object.assign({}, c)) };
          if (ctl.holdFirstGet && gets.n === 1) return new Promise((res) => { ctl.release = () => res({ json: () => Promise.resolve(snap) }); });
          return reply(snap);
        }
        return reply({ ok: true, text: "- **Late** card\n  more", truncated: false });
      };
    },
  });
  return { w: dom.window, d: dom.window.document, errors, file, gets, ctl };
}
const titles = (d, col) => Array.from(d.querySelectorAll('section[aria-label="' + col + '"] .t')).map((e) => e.textContent);
const click = (e) => e.dispatchEvent(new e.ownerDocument.defaultView.MouseEvent("click", { bubbles: true }));
const open = (d, title) => { const t = Array.from(d.querySelectorAll(".card .t")).find((e) => e.textContent === title); click(t); return t; };
const button = (d, text, title) => {      // the button in the open card with that title (several cards can be open at once)
  const card = Array.from(d.querySelectorAll(".card")).find((c) => !title || c.querySelector(".t").textContent === title);
  return card && Array.from(card.querySelectorAll(".acts button")).find((b) => b.textContent === text);
};

(async () => {
  const todo = DATA.items.find((i) => i.w === "todo"), doing = DATA.items.find((i) => i.w === "doing");

  // 1. a move sends exactly the command the server expects, shows the card in its new column, keeps keyboard focus
  let s = run(); await wait();
  ok("no script error", s.errors.length === 0, s.errors.join(" | "));
  ok("columns drawn from the file", titles(s.d, "To do").includes(todo.title) && titles(s.d, "In progress").includes(doing.title));
  open(s.d, todo.title); click(button(s.d, "Move to In progress")); await wait();
  ok("the move was sent as a state command with the card and its hash", posts.some((p) => { const b = JSON.parse(p); return b.op === "state" && b.card === todo.card && b.h === todo.h && b.state === "doing"; }), posts.join("|"));
  ok("the card is in In progress now", titles(s.d, "In progress").includes(todo.title) && !titles(s.d, "To do").includes(todo.title));
  ok("focus is on the card's title, not lost to the page", s.d.activeElement && s.d.activeElement.classList.contains("t"), String(s.d.activeElement && s.d.activeElement.outerHTML));
  ok("the move is announced for a screen reader", /Moved to In progress/.test(s.d.getElementById("ok").textContent));

  // 2. taking a card out sends unsend, the card goes, focus lands somewhere real
  open(s.d, doing.title); click(button(s.d, "Take out of the wave", doing.title)); await wait();
  ok("unsend sent", posts.some((p) => { const b = JSON.parse(p); return b.op === "unsend" && b.card === doing.card && b.h === doing.h; }));
  ok("the card is gone", !titles(s.d, "In progress").concat(titles(s.d, "To do")).includes(doing.title));
  ok("focus is not on the body", s.d.activeElement && s.d.activeElement !== s.d.body, String(s.d.activeElement && s.d.activeElement.tagName));

  // 3. a refusal leaves the card where it was and says why in plain words, with a Reload button for a stale page
  s = run({ post: () => ({ ok: false, code: "marker_moved" }) }); await wait();
  open(s.d, todo.title); click(button(s.d, "Move to Done")); await wait();
  ok("a refused move leaves the card in To do", titles(s.d, "To do").includes(todo.title));
  ok("the refusal is in plain words", /isn't at the end of its line/.test(s.d.getElementById("msg").textContent) && /Nothing was written/.test(s.d.getElementById("msg").textContent));
  ok("a stale-page refusal offers Reload", !!s.d.querySelector("#msg button"));

  // 4. an unknown code never prints "undefined" and never claims more than it knows
  s = run({ post: () => ({ ok: false, code: "something_new" }) }); await wait();
  open(s.d, todo.title); click(button(s.d, "Move to Done")); await wait();
  const m4 = s.d.getElementById("msg").textContent;
  ok("an unknown code is said plainly", m4.length > 10 && !/undefined|something_new/.test(m4), m4);

  // 5. a late "write landed, another program's save is kept" answer still shows the move as made
  s = run({ post: (b, file) => { file.find((x) => x.card === b.card).state = b.state; return { ok: false, code: "file_changed_late" }; } }); await wait();
  open(s.d, todo.title); click(button(s.d, "Move to Done")); await wait();
  ok("the late-write message says the move is written", /Your move is written/.test(s.d.getElementById("msg").textContent));
  ok("and the card is shown where the file has it", titles(s.d, "Done").includes(todo.title));

  // 6. the first read was slow and a move happened meanwhile: the old answer is dropped and the file is read again
  s = run({ holdFirstGet: true }); await wait(10);
  open(s.d, todo.title); click(button(s.d, "Move to Done")); await wait();
  s.ctl.release(); await wait(120);
  ok("the board was read again after the stale answer was dropped", s.gets.n >= 2, String(s.gets.n));
  ok("the move is still shown", titles(s.d, "Done").includes(todo.title) && !titles(s.d, "To do").includes(todo.title));

  // 7. two cards with the same first line are two cards: taking one out leaves the other
  s = run({ file: [{ card: 4, h: todo.h, state: "todo" }, { card: 5, h: todo.h, state: "todo" }] }); await wait();
  ok("two cards drawn", titles(s.d, "To do").filter((t) => t === todo.title).length === 2);
  click(s.d.querySelectorAll(".card .t")[0]); click(button(s.d, "Take out of the wave")); await wait();
  ok("one card left in the page", titles(s.d, "To do").filter((t) => t === todo.title).length === 1);

  // 8. without the key nothing can be moved and the page says why, truthfully for a page served over http
  s = run({ noKey: true }); await wait();
  open(s.d, todo.title);
  ok("no move buttons without a key", !button(s.d, "Move to Done"));
  ok("the reason is the server's setting, not 'a saved copy'", /started without a backlog file/.test(s.d.getElementById("msg").textContent), s.d.getElementById("msg").textContent);

  // 9. a card sent after the page was built is titled from the item's text, first line only
  s = run({ file: [{ card: 9, h: "f".repeat(64), state: "todo" }] }); await wait();
  ok("a card added since the build is titled from its text", titles(s.d, "To do").includes("Late"), titles(s.d, "To do").join("|"));

  // 10. Wave 0 cannot take the live board down with it
  const odd = (h) => { const [pre, rest] = h.split('id="data">'); const end = rest.indexOf("</script>"); const o = JSON.parse(rest.slice(0, end));
    o.launch = { items: [{ id: "a", ws: "X", title: "T", status: "doing", deps: "abc" }], workstreams: 5 };
    return pre + 'id="data">' + JSON.stringify(o).replace(/</g, "\\u003c") + rest.slice(end); };
  s = run({ html: odd }); await wait();
  ok("the board still drew", titles(s.d, "To do").length + titles(s.d, "In progress").length > 0);
  ok("no script error from odd launch data", s.errors.length === 0, s.errors.join(" | "));

  for (const p of posts) console.log("POST " + p);
  console.log(fails ? fails + " failed" : "ok");
  process.exit(fails ? 1 : 0);
})().catch((e) => { console.log("FAIL threw " + (e && e.stack || e)); process.exit(1); });
