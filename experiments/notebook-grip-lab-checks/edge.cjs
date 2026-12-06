// Edge cases for the scattered-selection lab: each case reports what it found.
const { chromium, webkit } = require('./_pw.cjs');
const FILE = 'file://' + require('./_pw.cjs').labPath;
const LIGHT = '.mk-frame:not(.dark) .lab-root', DARK = '.mk-frame.dark .lab-root';
(async () => {
  for (const [name, bt] of [['chromium', chromium], ['webkit', webkit]]) {
    const b = await bt.launch();
    const meta = process.platform === 'darwin' ? 'Meta' : 'Control'; // as the lab: ⌘ on the Mac
    const res = {};
    async function page(opts = {}) {
      const p = await b.newPage({ viewport: { width: 1300, height: 1900 }, reducedMotion: opts.reduce ? 'reduce' : 'no-preference' });
      p._errs = []; p.on('pageerror', (e) => p._errs.push(String(e)));
      await p.goto(FILE); await p.waitForTimeout(250);
      if (opts.preset) await p.click(`.mk-dpresets button[data-p="${opts.preset}"]`);
      await p.selectOption('#dg-page', 'pile'); await p.waitForTimeout(150);
      return p;
    }
    const F = (dark) => (dark ? DARK : LIGHT);
    const order = (p, dark) => p.evaluate((F) => [...document.querySelector(F).querySelectorAll('.bn-nb-doc > .lab-block')].map((x) => (x.querySelector('.quote-text') || x.querySelector('.lab-body')).textContent.trim().slice(0, 6)).join('|'), F(dark));
    const left = (p) => p.evaluate(() => document.querySelectorAll('.lab-ghost, .lab-flyer, .lab-drop-line, .lab-slot, .lab-carried, .lab-dragging').length);
    const sel = (p, dark) => p.evaluate((F) => [...document.querySelector(F).querySelectorAll('.bn-nb-doc > .lab-block')].map((x, i) => (x.classList.contains('bn-nb-in-selection') ? i : null)).filter((x) => x !== null).join(','), F(dark));
    async function grip(p, i, dark) {
      const bl = (await p.$$(F(dark) + ' .bn-nb-doc > .lab-block'))[i];
      await bl.evaluate((el) => el.scrollIntoView({ block: 'center' })); await bl.hover(); await p.waitForTimeout(130);
      return (await p.$$(F(dark) + ' .bn-nb-doc > .lab-block .lab-grip'))[i].boundingBox();
    }
    async function click(p, i, mod, dark) { const g = await grip(p, i, dark); if (mod) await p.keyboard.down(mod); await p.mouse.click(g.x + 8, g.y + 10); if (mod) await p.keyboard.up(mod); }
    async function lift(p, i, dy, dark) { const g = await grip(p, i, dark); await p.mouse.move(g.x + 8, g.y + 10); await p.mouse.down(); await p.mouse.move(g.x + 14, g.y + 10 + dy / 2); await p.mouse.move(g.x + 20, g.y + 10 + dy); return g; }
    async function pick(p, dark) { await click(p, 4, null, dark); await click(p, 6, meta, dark); await click(p, 8, meta, dark); }

    // 1. Drop mid-flight: lift and let go at once.
    { const p = await page(); const s0 = await order(p); await pick(p); await lift(p, 6, -150);
      const flying = await p.evaluate(() => document.querySelectorAll('.lab-flyer').length);
      await p.mouse.up(); await p.waitForTimeout(400);
      res.dropMidFlight = { flyingAtDrop: flying, moved: s0 !== (await order(p)), order: await order(p), left: await left(p), errs: p._errs }; await p.close(); }
    // 2. Escape mid-flight.
    { const p = await page(); const s0 = await order(p); await pick(p); await lift(p, 6, -150);
      await p.keyboard.press('Escape'); await p.mouse.up(); await p.waitForTimeout(400);
      res.escapeMidFlight = { unchanged: s0 === (await order(p)), left: await left(p), sel: await sel(p), errs: p._errs }; await p.close(); }
    // 3. Reduce Motion: no flight, the drop still lands.
    { const p = await page({ reduce: true }); const s0 = await order(p); await pick(p); await lift(p, 6, -150);
      const st = await p.evaluate(() => ({ flyers: document.querySelectorAll('.lab-flyer').length, ghostVisible: getComputedStyle(document.querySelector('.lab-ghost')).visibility }));
      await p.mouse.up(); await p.waitForTimeout(100);
      res.reducedMotion = { ...st, moved: s0 !== (await order(p)), left: await left(p), errs: p._errs }; await p.close(); }
    // 4. Dark frame: the stack's rows read.
    { const p = await page(); await pick(p, true); await lift(p, 6, -150, true); await p.waitForTimeout(350);
      res.dark = await p.evaluate(() => { const r = document.querySelector('.mk-frame.dark .lab-ghost .lab-row'); if (!r) return null; const cs = getComputedStyle(r); return { color: cs.color, bg: cs.backgroundColor, who: getComputedStyle(r.querySelector('.lab-row-who') || r).color }; });
      await p.screenshot({ path: require('./_pw.cjs').outDir + `/${name}-dark-stack.png` });
      await p.mouse.up(); await p.waitForTimeout(400); res.dark.left = await left(p); res.dark.errs = p._errs; await p.close(); }
    // 5. Page switch mid-drag.
    { const p = await page(); await pick(p); await lift(p, 6, -150); await p.waitForTimeout(300);
      await p.evaluate(() => { const s = document.getElementById('dg-page'); s.value = 'written'; s.dispatchEvent(new Event('change')); });
      await p.mouse.up(); await p.waitForTimeout(400);
      res.pageSwitchMidDrag = { left: await left(p), blocks: await p.evaluate(() => document.querySelectorAll('.mk-frame:not(.dark) .bn-nb-doc > .lab-block').length), errs: p._errs }; await p.close(); }
    // 6. Window blur mid-flight.
    { const p = await page(); const s0 = await order(p); await pick(p); await lift(p, 6, -150);
      await p.evaluate(() => dispatchEvent(new Event('blur'))); await p.waitForTimeout(400); await p.mouse.up(); await p.waitForTimeout(200);
      res.blurMidFlight = { unchanged: s0 === (await order(p)), left: await left(p), errs: p._errs }; await p.close(); }
    // 7. Two moves, then undo twice: back to the start; a third undo does nothing.
    { const p = await page(); const s0 = await order(p);
      await pick(p); { const g = await lift(p, 6, -300); const t = (await (await p.$$(LIGHT + ' .bn-nb-doc > .lab-block'))[1].boundingBox()); for (let k = 1; k <= 10; k++) await p.mouse.move(g.x + 20, g.y + 10 - 300 + ((t.y + t.height + 4 - (g.y + 10 - 300)) * k) / 10); await p.waitForTimeout(250); await p.mouse.up(); await p.waitForTimeout(400); }
      const s1 = await order(p);
      await click(p, 9); await p.keyboard.press('Delete'); await p.waitForTimeout(100);
      const s2 = await order(p);
      await p.keyboard.press(`${meta}+z`); const u1 = await order(p);
      await p.keyboard.press(`${meta}+z`); const u2 = await order(p);
      await p.keyboard.press(`${meta}+z`); const u3 = await order(p);
      res.undoTwice = { moved: s1 !== s0, deleted: s2.split('|').length === 9, firstUndo: u1 === s1, secondUndo: u2 === s0, thirdNoop: u3 === s0, errs: p._errs }; await p.close(); }
    // 8. Every block picked: ten rows, fading 1 to 0.1, badge 10; the rows slider at 3 gives 3.
    { const p = await page(); await click(p, 0);
      for (let i = 1; i < 10; i++) await click(p, i, meta);
      await lift(p, 9, -100); await p.waitForTimeout(350);
      const a = await p.evaluate(() => { const g = document.querySelector('.lab-ghost'); return { rows: [...g.querySelectorAll(':scope > .lab-row')].map((r) => +(+r.style.opacity).toFixed(1)).join(','), badge: g.querySelector('.lab-count')?.textContent }; });
      await p.keyboard.press('Escape'); await p.mouse.up(); await p.waitForTimeout(300);
      await p.evaluate(() => { const s = document.getElementById('dg-rows'); s.value = 3; s.dispatchEvent(new Event('input')); });
      await lift(p, 9, -100); await p.waitForTimeout(350);
      const r3 = await p.evaluate(() => document.querySelectorAll('.lab-ghost > .lab-row').length);
      await p.keyboard.press('Escape'); await p.mouse.up(); await p.waitForTimeout(300);
      res.rows = { ...a, rowsAt3: r3, left: await left(p), errs: p._errs }; await p.close(); }
    // 9. Finder preset: a lone unpicked block lifted and cancelled is not left selected; picked ones stay picked.
    { const p = await page({ preset: 'finder' }); await lift(p, 5, -100); await p.waitForTimeout(200);
      const during = await sel(p);
      await p.keyboard.press('Escape'); await p.mouse.up(); await p.waitForTimeout(300);
      const after = await sel(p);
      await pick(p); await lift(p, 6, -100); await p.keyboard.press('Escape'); await p.mouse.up(); await p.waitForTimeout(300);
      res.finderCancel = { loneDuring: during, loneAfter: after, pickedAfter: await sel(p), errs: p._errs }; await p.close(); }
    // 10. Shift-click after Cmd-clicks adds the run from the last block clicked.
    { const p = await page(); await click(p, 3); await click(p, 5, meta); await click(p, 8, 'Shift');
      res.shiftAfterCmd = { sel: await sel(p), errs: p._errs }; await p.close(); }
    console.log(name, JSON.stringify(res));
    await b.close();
  }
})();
