// The scattered-selection model: picking, the stack, the flight, gather-in-order, Delete and undo.
const { chromium, webkit } = require('./_pw.cjs');
const F = '.mk-frame:not(.dark) .lab-root';
const OUT = require('./_pw.cjs').outDir;
(async () => {
  for (const [name, bt] of [['chromium', chromium], ['webkit', webkit]]) {
    const b = await bt.launch(); // Tall enough to show the whole pile below the sticky bar: a target under the
    // bar would set off the edge autoscroll, as a real drag there would.
    const p = await b.newPage({ viewport: { width: 1300, height: 1900 }, deviceScaleFactor: 2 });
    const errs = []; p.on('pageerror', (e) => errs.push(String(e)));
    const order = () => p.evaluate((F) => [...document.querySelector(F).querySelectorAll('.bn-nb-doc > .lab-block')].map((x) => (x.querySelector('.quote-text') || x.querySelector('.lab-body')).textContent.trim().slice(0, 10)), F);
    const left = () => p.evaluate(() => document.querySelectorAll('.lab-ghost, .lab-flyer, .lab-drop-line, .lab-slot, .lab-carried, .lab-dragging').length);
    const sel = () => p.evaluate((F) => [...document.querySelector(F).querySelectorAll('.bn-nb-doc > .lab-block')].map((x, i) => x.classList.contains('bn-nb-in-selection') ? i : null).filter((x) => x !== null), F);
    const grip = async (i) => { const bl = (await p.$$(F + ' .bn-nb-doc > .lab-block'))[i]; await bl.evaluate((el) => el.scrollIntoView({ block: 'center' })); await bl.hover(); await p.waitForTimeout(130); return (await p.$$(F + ' .bn-nb-doc > .lab-block .lab-grip'))[i].boundingBox(); };
    const click = async (i, mod) => { const g = await grip(i); if (mod) await p.keyboard.down(mod); await p.mouse.click(g.x + g.width / 2, g.y + 10); if (mod) await p.keyboard.up(mod); };
    const meta = process.platform === 'darwin' ? 'Meta' : 'Control'; // as the lab: ⌘ on the Mac
    async function setup(preset) {
      await p.goto('file://' + require('./_pw.cjs').labPath); await p.waitForTimeout(250);
      await p.click(`.mk-dpresets button[data-p="${preset}"]`);
      await p.selectOption('#dg-page', 'pile'); await p.waitForTimeout(150);
    }
    async function dragTo(fromIdx, toBlockIdx, probe) {
      // The pile's top just below the sticky bar, then no more scrolling: a
      // target under the bar would set off the edge autoscroll, as a real drag
      // there would.
      await p.evaluate((F) => { const top = document.querySelector('.mk-bar').getBoundingClientRect().bottom; const b0 = document.querySelector(F + ' .bn-nb-doc > .lab-block'); scrollBy(0, b0.getBoundingClientRect().top - top - 90); }, F);
      const bl = (await p.$$(F + ' .bn-nb-doc > .lab-block'))[fromIdx]; await bl.hover(); await p.waitForTimeout(130);
      const g = await (await p.$$(F + ' .bn-nb-doc > .lab-block .lab-grip'))[fromIdx].boundingBox();
      const tb = await (await p.$$(F + ' .bn-nb-doc > .lab-block'))[toBlockIdx].boundingBox();
      const x = g.x + g.width / 2, y0 = g.y + 10, y1 = tb.y + tb.height + 4;
      await p.mouse.move(x, y0); await p.mouse.down();
      const mid = {};
      for (let k = 1; k <= 24; k++) {
        await p.mouse.move(x + 20, y0 + ((y1 - y0) * k) / 24);
        if (k === 2) Object.assign(mid, await p.evaluate(() => ({ flyers: document.querySelectorAll('.lab-flyer').length })));
      }
      await p.waitForTimeout(300);
      Object.assign(mid, await p.evaluate(() => {
        const g = document.querySelector('.lab-ghost');
        return { kind: g?.dataset.kind, rows: g ? [...g.querySelectorAll(':scope > .lab-row')].map((r) => +(+r.style.opacity).toFixed(2)) : null, count: g?.querySelector('.lab-count')?.textContent ?? null, flyersAfter: document.querySelectorAll('.lab-flyer').length, ghostVisible: g ? getComputedStyle(g).visibility : null };
      }));
      if (probe) await p.screenshot({ path: `${OUT}/${name}-${probe}.png`, clip: { x: 0, y: 0, width: 1300, height: 1100 } });
      await p.mouse.up(); await p.waitForTimeout(400);
      return mid;
    }
    const res = {};
    // 1. scattered: Ade (5) and Jo (7) and Priya (9), gathered under "Why people stop" (after block 1)
    await setup('sortable');
    const start = await order();
    await click(5); await click(7, meta); await click(9, meta);
    res.picked = await sel();
    res.drag = await dragTo(7, 1, 'stack');
    res.after = (await order()).join(' | ');
    res.selectedAfter = await sel();
    res.left = await left();
    // undo
    await p.keyboard.press(`${meta}+z`); await p.waitForTimeout(100);
    res.undone = JSON.stringify(await order()) === JSON.stringify(start);
    // 2. Delete two scattered, then undo
    await click(4); await click(8, meta);
    await p.keyboard.press('Delete'); await p.waitForTimeout(100);
    res.deleted = (await order()).join(' | ');
    await p.keyboard.press(`${meta}+z`); await p.waitForTimeout(100);
    res.deleteUndone = JSON.stringify(await order()) === JSON.stringify(start);
    // 3. Shift-click run from 3 to 5, a short run: a true picture
    await click(0); await click(1, 'Shift');
    res.run = await sel();
    const run = await dragTo(1, 9);
    res.runKind = run.kind; res.runAfter = (await order()).join(' | ');
    // 4. Finder preset: originals stay, marked, while dragging
    await setup('finder');
    await click(4); await click(8, meta);
    const g = await grip(8); await p.mouse.move(g.x + 8, g.y + 10); await p.mouse.down();
    for (let k = 1; k <= 10; k++) await p.mouse.move(g.x + 8, g.y + 10 - 30 * k);
    await p.waitForTimeout(300);
    res.finder = await p.evaluate((F) => [...document.querySelectorAll(F + ' .lab-carried')].map((b) => ({ display: getComputedStyle(b).display, op: getComputedStyle(b).opacity, sel: b.classList.contains('bn-nb-in-selection') })), F);
    await p.screenshot({ path: `${OUT}/${name}-finder.png`, clip: { x: 0, y: 0, width: 1300, height: 1100 } });
    await p.keyboard.press('Escape'); await p.mouse.up(); await p.waitForTimeout(300);
    res.finderLeft = await left();
    // 5. written page, the old single-block drag still lands
    await p.goto('file://' + require('./_pw.cjs').labPath); await p.waitForTimeout(250);
    const w0 = await order(); await dragTo(2, 5); res.writtenMoved = (await order())[5] === w0[2];
    res.errs = errs;
    console.log(name, JSON.stringify(res, null, 1));
    await b.close();
  }
})();
