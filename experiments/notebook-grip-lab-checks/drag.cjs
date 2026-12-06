const { chromium, webkit } = require('./_pw.cjs');
const FILE = 'file://' + require('./_pw.cjs').labPath, OUT = require('./_pw.cjs').outDir;
const F = '.mk-frame:not(.dark) .lab-root';
(async () => {
  for (const [name, bt] of [['chromium', chromium], ['webkit', webkit]]) {
    const b = await bt.launch();
    const p = await b.newPage({ viewport: { width: 1300, height: 1100 }, deviceScaleFactor: 2 });
    const errs = []; p.on('pageerror', (e) => errs.push(String(e)));
    const res = {};
    const order = () => p.evaluate((F) => [...document.querySelector(F).querySelectorAll('.bn-nb-doc > .lab-block')].map((b) => b.className.match(/lab-(h2|p|ev)/)[1] + ':' + b.querySelector('.lab-body').textContent.trim().slice(0, 10)), F);
    const blockBox = async (i) => (await (await p.$$(F + ' .bn-nb-doc > .lab-block'))[i].boundingBox());
    async function drag(fromIdx, toY, opts = {}) {
      const grips = await p.$$(F + ' .bn-nb-doc > .lab-block .lab-grip');
      await (await p.$$(F + ' .bn-nb-doc > .lab-block'))[fromIdx].hover();
      await p.waitForTimeout(150);
      const gb = await grips[fromIdx].boundingBox();
      const x = gb.x + gb.width / 2, y0 = gb.y + Math.min(20, gb.height / 2);
      await p.mouse.move(x, y0); await p.mouse.down();
      const before = await p.evaluate((F) => [...document.querySelector(F).querySelectorAll('.bn-nb-doc > .lab-block')].map((b) => b.getBoundingClientRect().top), F);
      let maxLag = 0, frames = 0, shot = false;
      const step = opts.step || 4, dir = toY > y0 ? 1 : -1;
      for (let y = y0; dir > 0 ? y <= toY : y >= toY; y += dir * step) {
        const mx = x + (y - y0) * 0.05;
        await p.mouse.move(mx, y); frames++;
        const lag = await p.evaluate(([mx, my]) => {
          if (!drag?.ghost) return 0;
          const a = drag.r.getBoundingClientRect(), g = drag.ghost.getBoundingClientRect();
          return Math.hypot(g.left - (mx - drag.off.x), g.top - (my - drag.off.y));
        }, [mx, y]);
        maxLag = Math.max(maxLag, lag);
        if (opts.shot && !shot && Math.abs(y - y0) > Math.abs(toY - y0) * 0.6) {
          await p.waitForTimeout(200);
          const fb = await (await p.$(F)).boundingBox();
          await p.screenshot({ path: `${OUT}/${name}-${opts.shot}.png`, clip: { x: fb.x, y: fb.y, width: Math.min(fb.width, 900), height: fb.height } });
          shot = true;
        }
      }
      const during = await p.evaluate((F) => {
        const r = document.querySelector(F);
        return { tops: [...r.querySelectorAll('.bn-nb-doc > .lab-block')].map((b) => b.getBoundingClientRect().top), log: r._gapLog, at: r._gapAt, count: r.querySelector('.lab-count')?.textContent ?? null };
      }, F);
      if (opts.escape) await p.keyboard.press('Escape');
      await p.mouse.up();
      await p.waitForTimeout(350);
      const leftovers = await p.evaluate(() => document.querySelectorAll('.lab-ghost, .lab-drop-line, .lab-slot, .lab-band, .lab-carried, .lab-dragging').length);
      return { frames, maxLag: +maxLag.toFixed(2), before, during, leftovers };
    }
    for (const preset of ['built', 'lifted', 'sortable', 'slot', 'chip']) {
      await p.goto(FILE); await p.waitForTimeout(300);
      await p.click(`.mk-dpresets button[data-p="${preset}"]`);
      const start = await order();
      const last = await blockBox(5);
      const r = await drag(2, last.y + last.height - 5, { shot: preset });
      const end = await order();
      const shifted = r.during.tops.some((t, i) => Math.abs(t - r.before[i]) > 0.5);
      res[preset] = { maxLag: r.maxLag, frames: r.frames, log: (r.during.log || []).join(','), layoutMovedDuringDrag: shifted, leftovers: r.leftovers, moved: start[2] !== end[2], end: end.join(' | ') };
    }
    await p.goto(FILE); await p.waitForTimeout(300); await p.click('.mk-dpresets button[data-p="sortable"]');
    const s0 = await order(); const lb = await blockBox(5);
    const esc = await drag(2, lb.y + lb.height - 5, { escape: true });
    res.escape = { unchanged: JSON.stringify(s0) === JSON.stringify(await order()), leftovers: esc.leftovers };
    await p.goto(FILE); await p.waitForTimeout(300); await p.click('.mk-dpresets button[data-p="lifted"]');
    for (const [i, mod] of [[1, null], [2, 'Shift']]) {
      await (await p.$$(F + ' .bn-nb-doc > .lab-block'))[i].hover(); await p.waitForTimeout(150);
      const g = await (await p.$$(F + ' .bn-nb-doc > .lab-block .lab-grip'))[i].boundingBox();
      if (mod) await p.keyboard.down(mod);
      await p.mouse.click(g.x + g.width / 2, g.y + 10);
      if (mod) await p.keyboard.up(mod);
    }
    const sel = await p.evaluate((F) => document.querySelectorAll(F + ' .bn-nb-in-selection').length, F);
    const lb2 = await blockBox(5);
    const two = await drag(2, lb2.y + lb2.height - 5, { shot: 'two' });
    res.two = { selected: sel, badge: two.during.count, end: (await order()).join(' | '), leftovers: two.leftovers };
    for (const live of [false, true]) {
      await p.goto(FILE); await p.waitForTimeout(300); await p.click('.mk-dpresets button[data-p="sortable"]');
      if (live) await p.check('#dg-live');
      const q = await blockBox(3);
      const o = await drag(1, q.y + q.height + 30, { step: 1 });
      const log = o.during.log || [];
      let reversals = 0; for (let i = 2; i < log.length; i++) if (log[i] === log[i - 2] && log[i] !== log[i - 1]) reversals++;
      res[live ? 'oscillationLive' : 'oscillationFrozen'] = { changes: log.length, reversals, at: (o.during.at || []).map(([k, y]) => `${k}@${y}`).join(' ') };
    }
    console.log(name, JSON.stringify(res, null, 1), 'errors:', errs);
    await b.close();
  }
})();
