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
          if (b.op === "field") return reply(opts.field ? opts.field(b) : { ok: true, changed: true, card: null, cat: "2. Broken", mos: b.value, status: "open", h: b.h });
          const c = file.find((x) => x.card === b.card);
          if (!c) return reply({ ok: false, code: "no_such_card" });
          if (b.op === "unsend" || b.op === "delete") file.splice(file.indexOf(c), 1);
          else if (b.op === "size") c.size = b.size === "none" ? null : b.size;
          else c.state = b.state;
          return reply({ ok: true, changed: true, card: b.card });
        }
        if (p === "/api/wave") {
          gets.n++;
          const snap = { ok: true, board: file.map((c) => Object.assign({}, c)) };
          if (ctl.holdFirstGet && gets.n === 1) return new Promise((res) => { ctl.release = () => res({ json: () => Promise.resolve(snap) }); });
          return reply(snap);
        }
        if (opts.holdText) return new Promise((res) => { const prev = ctl.releaseText; ctl.releaseText = () => { if (prev) prev(); res({ json: () => Promise.resolve({ ok: true, text: "- **T** \u2014 Held answer. Second.", truncated: false }) }); }; });
        return reply({ ok: true, text: "- **Late** card\n  more", truncated: false });
      };
    },
  });
  return { w: dom.window, d: dom.window.document, errors, file, gets, ctl };
}
const titles = (d, col) => Array.from(d.querySelectorAll('section[aria-label="' + col + '"] .t')).map((e) => e.textContent);
const click = (e) => e.dispatchEvent(new e.ownerDocument.defaultView.MouseEvent("click", { bubbles: true }));
const open = (d, title) => { const t = Array.from(d.querySelectorAll(".card .t")).find((e) => e.textContent === title); click(t); return t; };
const colName = { todo: "To do", doing: "In progress", done: "Done", ice: "Icebox" };
const fire = (e, type, extra) => { const ev = new e.ownerDocument.defaultView.Event(type, { bubbles: true, cancelable: true });
  ev.dataTransfer = { setData() {}, effectAllowed: "", dropEffect: "" }; Object.assign(ev, extra || {}); e.dispatchEvent(ev); return ev; };
const cardEl = (d, title) => Array.from(d.querySelectorAll(".card")).find((c) => c.querySelector(".t").textContent === title);
const dragTo = (d, title, state) => { fire(cardEl(d, title), "dragstart"); const col = d.querySelector('section[aria-label="' + colName[state] + '"]'); fire(col, "dragover"); fire(col, "drop"); };
const button = (d, text, title) => {      // the x of the open card with that title ("Take out of the wave"); moves are drags now
  const card = Array.from(d.querySelectorAll(".card")).find((c) => !title || c.querySelector(".t").textContent === title);
  return card && text === "Take out of the wave" ? card.querySelector(".x") : null;
};
const button_old = (d, text, title) => {      // the button in the open card with that title (several cards can be open at once)
  const card = Array.from(d.querySelectorAll(".card")).find((c) => !title || c.querySelector(".t").textContent === title);
  return card && Array.from(card.querySelectorAll(".acts button")).find((b) => b.textContent === text);
};

(async () => {
  const todo = DATA.items.find((i) => i.w === "todo"), doing = DATA.items.find((i) => i.w === "doing");

  // 1. a move sends exactly the command the server expects, shows the card in its new column, keeps keyboard focus
  let s = run(); await wait();
  ok("no script error", s.errors.length === 0, s.errors.join(" | "));
  ok("columns drawn from the file", titles(s.d, "To do").includes(todo.title) && titles(s.d, "In progress").includes(doing.title));
  dragTo(s.d, todo.title, "doing"); await wait();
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
  dragTo(s.d, todo.title, "done"); await wait();
  ok("a refused move leaves the card in To do", titles(s.d, "To do").includes(todo.title));
  ok("the refusal is in plain words", /isn't at the end of its line/.test(s.d.getElementById("msg").textContent) && /Nothing was written/.test(s.d.getElementById("msg").textContent));
  ok("a stale-page refusal offers Reload", !!s.d.querySelector("#msg button"));

  // 4. an unknown code never prints "undefined" and never claims more than it knows
  s = run({ post: () => ({ ok: false, code: "something_new" }) }); await wait();
  dragTo(s.d, todo.title, "done"); await wait();
  const m4 = s.d.getElementById("msg").textContent;
  ok("an unknown code is said plainly", m4.length > 10 && !/undefined|something_new/.test(m4), m4);

  // 5. a late "write landed, another program's save is kept" answer still shows the move as made
  s = run({ post: (b, file) => { file.find((x) => x.card === b.card).state = b.state; return { ok: false, code: "file_changed_late" }; } }); await wait();
  dragTo(s.d, todo.title, "done"); await wait();
  ok("the late-write message says the move is written", /Your move is written/.test(s.d.getElementById("msg").textContent));
  ok("and the card is shown where the file has it", titles(s.d, "Done").includes(todo.title));

  // 6. the first read was slow and a move happened meanwhile: the old answer is dropped and the file is read again
  s = run({ holdFirstGet: true }); await wait(10);
  dragTo(s.d, todo.title, "done"); await wait();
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
  ok("no take-out x without a key", !s.d.querySelector(".x"));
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

  // 11. dragging a card to another column is the same move as the button
  const colOf = (d, name) => d.querySelector('section[aria-label="' + name + '"]');
  s = run(); await wait();
  const before = posts.length;
  ok("cards are draggable with a key", cardEl(s.d, todo.title).draggable === true);
  fire(cardEl(s.d, todo.title), "dragstart");
  const over = fire(colOf(s.d, "Done"), "dragover");
  ok("the column accepts the drop (default prevented)", over.defaultPrevented === true);
  ok("the column shows it will take the card", colOf(s.d, "Done").classList.contains("over"));
  fire(colOf(s.d, "Done"), "drop"); await wait();
  ok("a drop sends the same state command as the button", posts.slice(before).some((p) => { const b = JSON.parse(p); return b.op === "state" && b.card === todo.card && b.h === todo.h && b.state === "done"; }), posts.slice(before).join("|"));
  ok("the dropped card is in Done", titles(s.d, "Done").includes(todo.title));
  const n2 = posts.length;
  fire(cardEl(s.d, doing.title), "dragstart");
  const same = fire(colOf(s.d, "In progress"), "dragover");
  ok("dropping on its own column is not accepted", same.defaultPrevented === false);
  fire(colOf(s.d, "In progress"), "drop"); await wait();
  ok("and sends nothing", posts.length === n2);
  s = run({ noKey: true }); await wait();
  ok("no key, no dragging", cardEl(s.d, todo.title).draggable !== true);

  // 12. an open card: an x top right, no move buttons, no Source/Mentioned, the whole item behind a disclosure, in short paragraphs
  s = run(); await wait();
  open(s.d, todo.title);
  const oc = cardEl(s.d, todo.title);
  ok("the open card has an x", !!oc.querySelector(".x") && oc.querySelector(".x").getAttribute("aria-label") === "Take out of the wave");
  ok("no text buttons for moves or take-out", !Array.from(oc.querySelectorAll("button")).some((b) => /Move to|Take out of the wave$/.test(b.textContent)));
  ok("no Source or Mentioned rows", !/Source|Mentioned/.test(oc.textContent));
  ok("no second click: no disclosure, no Read the whole item", !oc.querySelector("details") && !/Read the whole item/.test(oc.textContent));
  await wait();
  const paras = Array.from(cardEl(s.d, todo.title).querySelectorAll(".text p")).map((p) => p.textContent);
  ok("opening it shows the item as paragraphs without markup", paras.length >= 1 && paras.every((t) => !/\*\*/.test(t)), JSON.stringify(paras));
  dragTo(s.d, todo.title, "done"); await wait();
  ok("a done card has no x", !cardEl(s.d, todo.title).querySelector(".x"));
  // sentences each get a paragraph, abbreviations do not split
  s = run({ file: [{ card: 9, h: "f".repeat(64), state: "todo" }] }); await wait();
  s.w.fetch = (p) => Promise.resolve({ json: () => Promise.resolve({ ok: true, text: "- **T** — First sentence. Second one, e.g. this stays. Third!\n  Line two here.", truncated: false }) });
  click(s.d.querySelector(".card .t")); await wait();
  const ps = Array.from(s.d.querySelectorAll(".text p")).map((p) => p.textContent);
  ok("each sentence is its own paragraph, e.g. does not split", JSON.stringify(ps) === JSON.stringify(["First sentence.", "Second one, e.g. this stays.", "Third!", "Line two here."]), JSON.stringify(ps));

  // 13. the item's text arrives after the card was redrawn (another card opened meanwhile): it still shows, once, in the new card
  s = run({ holdText: true }); await wait();
  open(s.d, todo.title);
  await wait();
  open(s.d, doing.title);                                  // redraws every card while the text is still on its way
  await wait(); s.ctl.releaseText(); await wait(120);
  const got = Array.from(cardEl(s.d, todo.title).querySelectorAll(".text p")).map((p) => p.textContent);
  ok("a redraw mid-read does not lose the answer", JSON.stringify(got) === JSON.stringify(["Held answer.", "Second."]), JSON.stringify(got) + " / " + cardEl(s.d, todo.title).querySelector(".text").textContent);

  // 14. T-shirt sizes and priority are hover pulldowns on the card's row: one command each, the file's answer shown
  const pk = (d, title, kind) => cardEl(d, title).querySelector(".pk-" + kind);
  const sel = (d, title, kind) => pk(d, title, kind).querySelector("select");
  const pickV = (d, title, kind, v) => { const x = sel(d, title, kind); x.value = v; x.dispatchEvent(new d.defaultView.Event("change", { bubbles: true })); };
  s = run({ file: [{ card: 7, h: todo.h, state: "todo", size: "M" }, { card: 8, h: doing.h, state: "doing" }] }); await wait();
  ok("a sized card shows its size, an unsized one shows a hidden dash", pk(s.d, todo.title, "sz").querySelector(".v").textContent === "M" && pk(s.d, doing.title, "sz").classList.contains("empty"));
  ok("the size pulldown offers none, XS, S, M, L and is named", Array.from(sel(s.d, doing.title, "sz").options).map((o) => o.value).join() === "none,XS,S,M,L" && /^Size: /.test(sel(s.d, doing.title, "sz").getAttribute("aria-label")));
  const nb = posts.length; pickV(s.d, doing.title, "sz", "L"); await wait();
  const sz1 = JSON.parse(posts[posts.length - 1]);
  ok("choosing L sends exactly the size command", posts.length === nb + 1 && sz1.op === "size" && sz1.size === "L" && sz1.card === 8, posts[posts.length - 1]);
  ok("and the pill follows", pk(s.d, doing.title, "sz").querySelector(".v").textContent === "L" && sel(s.d, doing.title, "sz").value === "L");
  pickV(s.d, doing.title, "sz", "none"); await wait();
  ok("None removes it", JSON.parse(posts[posts.length - 1]).size === "none" && pk(s.d, doing.title, "sz").classList.contains("empty"));
  s = run({ noKey: true, file: [{ card: 7, h: todo.h, state: "todo", size: "S" }] }); await wait();
  ok("no key: the value shows, no pulldown", !s.d.querySelector(".pk select") && !!s.d.querySelector(".pk-sz .v"));
  s = run({ file: [{ card: 8, h: doing.h, state: "doing" }], post: (b) => b.op === "size" ? { ok: false, code: "marker_moved" } : null }); await wait();
  pickV(s.d, doing.title, "sz", "S"); await wait();
  ok("a refusal says so in words and shows no size", /isn't at the end of its line/.test(s.d.getElementById("msg").textContent) && pk(s.d, doing.title, "sz").classList.contains("empty"));
  s = run({ file: [{ card: 7, h: todo.h, state: "todo" }] }); await wait();
  const pop = Array.from(sel(s.d, todo.title, "pri").options).map((o) => o.value).join();
  ok("the priority pulldown offers the six values", pop === "Must,Should,Could,Won't,Icebox,none", pop);
  const np = posts.length; pickV(s.d, todo.title, "pri", "Should"); await wait();
  const pr = JSON.parse(posts[posts.length - 1]);
  ok("choosing a priority sends op field with the item's hash", posts.length === np + 1 && pr.op === "field" && pr.field === "mos" && pr.value === "Should" && pr.h === todo.h, posts[posts.length - 1]);
  ok("and the letter and its colour follow", pk(s.d, todo.title, "pri").querySelector(".v").textContent === "S" && pk(s.d, todo.title, "pri").classList.contains("pri-should"));
  s = run({ file: [{ card: 7, h: todo.h, state: "todo" }], field: () => ({ ok: false, code: "no_place" }) }); await wait();
  const was = pk(s.d, todo.title, "pri").querySelector(".v").textContent; pickV(s.d, todo.title, "pri", "Could"); await wait();
  ok("a refused priority shows as it was, with words", pk(s.d, todo.title, "pri").querySelector(".v").textContent === was && /no list for that priority/.test(s.d.getElementById("msg").textContent));
  ok("no Move to menu and no row of size buttons: dragging and the pulldowns do it", !s.d.querySelector(".movesel, .sizes, .szb"));

  // 15. look: the in-progress mark is a green circle, not a flag; priority is one letter; the size sits last; the title closes the card again
  s = run({ file: [{ card: 7, h: todo.h, state: "todo", size: "M" }, { card: 8, h: doing.h, state: "doing" }] }); await wait();
  ok("in progress is a green circle and no flag", !!s.d.querySelector('section[aria-label="In progress"] h2 .go') && !s.d.querySelector('section[aria-label="In progress"] h2 svg'));
  const rw = cardEl(s.d, todo.title).querySelector(".row"), kids = Array.from(rw.children);
  ok("the size is the last thing on the row, and size sits to the right of the priority", kids[kids.length - 1].classList.contains("pk-sz") && kids[kids.length - 2].classList.contains("pk-pri") && kids[kids.length - 1].textContent.indexOf("M") >= 0);
  ok("priority is one letter", !todo.mos || todo.mos === "none" || rw.querySelector(".pk-pri .v").textContent.length === 1);
  const pcls = { Must: "pri-must", Should: "pri-should", Could: "pri-could" };
  s.d.querySelectorAll(".card").forEach((cd) => { const t = cd.querySelector(".t").textContent, it = DATA.items.find((i) => i.title === t), sp = cd.querySelector(".row .pk-pri");
    if (it && pcls[it.mos]) ok("priority " + it.mos + " has its colour class", !!sp && sp.classList.contains(pcls[it.mos]), sp && sp.className); });
  open(s.d, todo.title); await wait();
  ok("opening shows the words with no further click", cardEl(s.d, todo.title).querySelectorAll(".text p").length >= 1);
  open(s.d, todo.title); await wait();
  ok("the title closes it again", !cardEl(s.d, todo.title).querySelector(".text"));
  ok("cards are separate boxes, no left bar", !/box-shadow:inset 3px/.test(s.d.querySelector("style").textContent));

  // 15b. drag targets are the gaps above, between and below cards, never a card itself
  s = run({ file: [{ card: 1, h: todo.h, state: "todo" }, { card: 2, h: doing.h, state: "doing" }, { card: 3, h: "c".repeat(64), state: "doing" }, { card: 4, h: "d".repeat(64), state: "doing" }] }); await wait();
  const dcol = s.d.querySelector('section[aria-label="In progress"]');
  fire(cardEl(s.d, todo.title), "dragstart");
  fire(dcol, "dragover", { clientY: -1 });
  ok("pointer above the first card: the line is above it", dcol.querySelectorAll(".ins-before").length === 1 && dcol.querySelectorAll(".card")[0].classList.contains("ins-before") && dcol.querySelectorAll(".ins-after").length === 0);
  fire(dcol, "dragover", { clientY: 99999 });
  const dcs = dcol.querySelectorAll(".card");
  ok("pointer below the last card: the line is below it, and only one line shows", dcol.querySelectorAll(".ins-after").length === 1 && dcs[dcs.length - 1].classList.contains("ins-after") && dcol.querySelectorAll(".ins-before").length === 0);
  ok("no card is highlighted as a target", !s.d.querySelector(".card.over") && !s.d.querySelector(".card.drop"));
  fire(cardEl(s.d, todo.title), "dragend");
  ok("letting go clears the line", !s.d.querySelector(".ins-before,.ins-after,.col.over"));
  fire(cardEl(s.d, todo.title), "dragstart"); fire(s.d.querySelector('section[aria-label="To do"]'), "dragover", { clientY: 5 });
  ok("a drag over its own column shows no line", !s.d.querySelector(".ins-before,.ins-after"));
  fire(cardEl(s.d, todo.title), "dragend");

  const todoCard = todo.card;
  // 16. Icebox is a stub on the far right (nothing moves into it); the bin at the bottom right of an open card removes the item for good, after a real confirmation
  s = run(); await wait();
  const names = Array.from(s.d.querySelectorAll("section.col")).map((x) => x.getAttribute("aria-label"));
  ok("four columns, Icebox last", names.join() === "To do,In progress,Done,Icebox", names.join());
  const nIce = posts.length, iceCol = s.d.querySelector('section[aria-label="Icebox"]');
  fire(cardEl(s.d, todo.title), "dragstart"); const ov = fire(iceCol, "dragover"); fire(iceCol, "drop"); await wait();
  ok("dropping on Icebox is accepted and sends the priority change, and only that", ov.defaultPrevented === true && posts.length === nIce + 1 && JSON.parse(posts[posts.length - 1]).op === "field" && JSON.parse(posts[posts.length - 1]).field === "mos" && JSON.parse(posts[posts.length - 1]).value === "Icebox" && JSON.parse(posts[posts.length - 1]).h === todo.h, posts[posts.length - 1]);
  ok("the card is now in the Icebox column and not in To do", titles(s.d, "Icebox").includes(todo.title) && !titles(s.d, "To do").includes(todo.title));
  const nOut = posts.length;
  dragTo(s.d, todo.title, "doing"); await wait();
  const outPosts = posts.slice(nOut).map((x) => JSON.parse(x));
  ok("dragging out sends the priority back to Could, then the state, in that order", outPosts.length === 2 && outPosts[0].op === "field" && outPosts[0].value === "Could" && outPosts[1].op === "state" && outPosts[1].state === "doing", JSON.stringify(outPosts));
  ok("and the card is in In progress", titles(s.d, "In progress").includes(todo.title) && !titles(s.d, "Icebox").includes(todo.title));
  fire(cardEl(s.d, todo.title), "dragstart"); fire(iceCol, "drop"); fire(cardEl(s.d, todo.title), "dragend"); await wait();
  const nSame = posts.length; fire(cardEl(s.d, todo.title), "dragstart"); const ov2 = fire(s.d.querySelector('section[aria-label="Icebox"]'), "dragover"); fire(s.d.querySelector('section[aria-label="Icebox"]'), "drop"); await wait();
  ok("dropping an Icebox card on Icebox does nothing", ov2.defaultPrevented === false && posts.length === nSame);
  s = run({ field: (b) => ({ ok: false, code: "no_place" }) }); await wait();
  dragTo(s.d, todo.title, "ice"); await wait();
  ok("a category with no Icebox list refuses in words and the card stays where it was", titles(s.d, "To do").includes(todo.title) && /no list for that priority/.test(s.d.getElementById("msg").textContent));
  s = run({ field: (b) => b.value === "Could" ? { ok: false, code: "no_place" } : { ok: true, changed: true, card: null, cat: "2. Broken", mos: b.value, status: "open", h: b.h } }); await wait();
  dragTo(s.d, todo.title, "ice"); await wait();
  const nStop = posts.length; dragTo(s.d, todo.title, "doing"); await wait();
  ok("if the priority cannot go back, the state is not changed either, and it says why", posts.length === nStop + 1 && titles(s.d, "Icebox").includes(todo.title) && /no list for that priority/.test(s.d.getElementById("msg").textContent));
  s = run(); await wait();
  const nums = () => /^(\d+) open, (\d+) done(?:, (\d+) in the Icebox)?/.exec(s.d.getElementById("sub").textContent).slice(1).map((x) => +(x || 0));
  const [o0, d0, i0] = nums();
  dragTo(s.d, todo.title, "ice"); await wait();
  const [o1, d1, i1] = nums();
  ok("a card in the Icebox is not counted as open or as done, and is counted on its own", o1 === o0 - 1 && d1 === d0 && i1 === i0 + 1, [o0, d0, i0, o1, d1, i1].join());
  s = run(); await wait(); open(s.d, todo.title);
  const bin = () => cardEl(s.d, todo.title).querySelector(".trash");
  ok("an open card has the bin, a closed one does not", !!bin() && !cardEl(s.d, doing.title).querySelector(".trash"));
  ok("the bin is the last thing in the open card, bottom right", cardEl(s.d, todo.title).lastElementChild.classList.contains("foot") && !!cardEl(s.d, todo.title).querySelector(".text"));
  ok("card titles are semibold", /\.t\{[^}]*font-weight:600/.test(s.d.querySelector("style").textContent));
  const nb2 = posts.length; click(bin()); await wait();
  const cfm = cardEl(s.d, todo.title).querySelector(".confirm");
  ok("the bin asks first, in words that say what happens, and sends nothing yet", !!cfm && /for good/.test(cfm.textContent) && /never written/.test(cfm.textContent) && posts.length === nb2);
  ok("neither button is the default: the question has focus, not a button", s.d.activeElement === cfm);
  ok("Keep it is on the leading side and Remove for good on the trailing side", Array.from(cfm.querySelectorAll("button")).map((b) => b.textContent).join() === "Keep it,Remove for good");
  click(cfm.querySelector("button")); await wait();
  ok("Keep it sends nothing and the card is still there", posts.length === nb2 && !!cardEl(s.d, todo.title) && !!bin());
  click(bin()); await wait(); cfm.ownerDocument.activeElement.dispatchEvent(new s.w.KeyboardEvent("keydown", { key: "Escape", bubbles: true })); await wait();
  ok("Escape also keeps it", posts.length === nb2 && !!bin());
  click(bin()); await wait();
  const goBtn = Array.from(cardEl(s.d, todo.title).querySelectorAll(".confirm button")).find((b) => b.textContent === "Remove for good"); click(goBtn); await wait();
  const dl = JSON.parse(posts[posts.length - 1]);
  ok("Remove for good sends exactly op delete, the card and the hash", Object.keys(dl).sort().join() === "card,h,op" && dl.op === "delete" && dl.card === todoCard && dl.h === todo.h, posts[posts.length - 1]);
  ok("the card is gone from every column and the file stub", !cardEl(s.d, todo.title) && !s.file.some((x) => x.h === todo.h));
  ok("it is announced", /Removed from 100days\.md/.test(s.d.getElementById("ok") ? s.d.getElementById("ok").textContent : ""));
  s = run({ post: (b) => b.op === "delete" ? { ok: false, code: "odd_layout" } : null }); await wait();
  open(s.d, todo.title); click(cardEl(s.d, todo.title).querySelector(".trash")); await wait();
  click(Array.from(cardEl(s.d, todo.title).querySelectorAll(".confirm button")).find((b) => b.textContent === "Remove for good")); await wait();
  ok("a refusal keeps the card and says why in words", !!cardEl(s.d, todo.title) && /Nothing was written/.test(s.d.getElementById("msg").textContent) && !/odd_layout/.test(s.d.getElementById("msg").textContent), s.d.getElementById("msg").textContent);
  s = run({ noKey: true }); await wait();
  ok("no key, no bin", !s.d.querySelector(".trash"));

  for (const p of posts) console.log("POST " + p);
  console.log(fails ? fails + " failed" : "ok");
  process.exit(fails ? 1 : 0);
})().catch((e) => { console.log("FAIL threw " + (e && e.stack || e)); process.exit(1); });
