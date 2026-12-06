// One test per lab cell fixed from docs/design-notebook-margin-states.md §7 (L1-L3).
const { chromium, webkit } = require('./_pw.cjs');
const F = '.mk-frame:not(.dark) .lab-root';
(async () => {
  for (const [name, bt] of [['chromium', chromium], ['webkit', webkit]]) {
    const b = await bt.launch();
    const p = await b.newPage({ viewport: { width: 1300, height: 1100 } });
    const errs = []; p.on('pageerror', (e) => errs.push(String(e)));
    const order = () => p.evaluate((F) => [...document.querySelector(F).querySelectorAll('.bn-nb-doc > .lab-block')].map((x) => x.querySelector('.lab-body').textContent.trim().slice(0, 8)).join('|'), F);
    const leftovers = () => p.evaluate(() => document.querySelectorAll('.lab-ghost, .lab-drop-line, .lab-slot, .lab-carried, .lab-dragging').length);
    async function lift(i, dy, preset) {
      await p.goto('file://' + require('./_pw.cjs').labPath); await p.waitForTimeout(250);
      await p.click(`.mk-dpresets button[data-p="${preset}"]`);
      const blocks = await p.$$(F + ' .bn-nb-doc > .lab-block');
      await blocks[i].hover(); await p.waitForTimeout(120);
      const g = await (await p.$$(F + ' .lab-grip'))[i].boundingBox();
      await p.mouse.move(g.x + g.width / 2, g.y + 10); await p.mouse.down();
      for (let k = 1; k <= 20; k++) await p.mouse.move(g.x + g.width / 2, g.y + 10 + (dy * k) / 20);
      return g;
    }
    const out = {};
    // L1: the window loses focus mid-drag
    {
      const before = (await p.goto('file://' + require('./_pw.cjs').labPath), await order());
      await lift(2, 260, 'lifted');
      await p.evaluate(() => dispatchEvent(new Event('blur')));
      await p.waitForTimeout(400);
      await p.mouse.up();
      out.L1 = { unchanged: before === (await order()), leftovers: await leftovers(), before, after: await order() };
    }
    // L3: a resize mid-drag
    {
      const before = (await p.goto('file://' + require('./_pw.cjs').labPath), await order());
      await lift(2, 260, 'sortable');
      await p.setViewportSize({ width: 1250, height: 1100 }); await p.waitForTimeout(400);
      await p.mouse.up(); await p.waitForTimeout(400);
      out.L3 = { unchanged: before === (await order()), leftovers: await leftovers() };
      await p.setViewportSize({ width: 1300, height: 1100 });
    }
    // L2: a press on the dropped block's grip while its glide still runs,
    // in the same task as the drop, so the glide has certainly not ended.
    {
      await lift(2, 260, 'lifted');
      out.L2 = await p.evaluate((F) => {
        const r = document.querySelector(F);
        const ev = r.querySelector('.lab-ev');
        const g0 = ev.querySelector('.lab-grip').getBoundingClientRect();
        const opts = (x, y) => ({ bubbles: true, pointerId: 1, isPrimary: true, button: 0, buttons: 1, clientX: x, clientY: y });
        document.dispatchEvent(new PointerEvent('pointerup', opts(0, 0)));
        const running = typeof landing === 'undefined' ? 'n/a' : landing !== null;
        const grip = ev.querySelector('.lab-grip'), g = grip.getBoundingClientRect();
        const x = g.left + g.width / 2, y = g.top + 10;
        grip.dispatchEvent(new PointerEvent('pointerdown', opts(x, y)));
        document.dispatchEvent(new PointerEvent('pointermove', opts(x, y - 30)));
        const all = document.querySelectorAll('.lab-ghost'), gh = all[all.length - 1];
        const res = { glideRunning: running, ghosts: all.length, ghost: !!gh,
          hiddenInGhost: gh ? [...gh.querySelectorAll('.lab-block')].filter((b) => getComputedStyle(b).visibility === 'hidden').length : null };
        document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
        return res;
      }, F);
      await p.mouse.up(); await p.waitForTimeout(400);
      out.L2.leftovers = await leftovers();
    }
    console.log(name, JSON.stringify(out), 'errors:', JSON.stringify(errs));
    await b.close();
  }
})();
