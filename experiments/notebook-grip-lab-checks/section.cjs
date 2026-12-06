const { chromium, webkit } = require('./_pw.cjs');
const F = '.mk-frame:not(.dark) .lab-root';
(async () => {
  for (const [name, bt] of [['chromium', chromium], ['webkit', webkit]]) {
    const b = await bt.launch(); const p = await b.newPage({ viewport: { width: 1300, height: 1100 } });
    const errs = []; p.on('pageerror', (e) => errs.push(String(e)));
    await p.goto('file://' + require('./_pw.cjs').labPath); await p.waitForTimeout(300);
    const order = () => p.evaluate((F) => [...document.querySelector(F).querySelectorAll('.bn-nb-doc > .lab-block')].map((x) => x.querySelector('.lab-body').textContent.trim().slice(0, 8)).join('|'), F);
    const checked = await p.isChecked('#dg-section');
    const before = await order();
    const blocks = await p.$$(F + ' .bn-nb-doc > .lab-block');
    await blocks[4].hover(); await p.waitForTimeout(150);
    const g = await (await p.$$(F + ' .lab-grip'))[4].boundingBox();
    const top = await blocks[0].boundingBox();
    await p.mouse.move(g.x + g.width / 2, g.y + 10); await p.mouse.down();
    const y0 = g.y + 10, y1 = top.y + 4;
    for (let k = 1; k <= 30; k++) await p.mouse.move(g.x + g.width / 2, y0 + ((y1 - y0) * k) / 30);
    await p.waitForTimeout(150); await p.mouse.up(); await p.waitForTimeout(400);
    const left = await p.evaluate(() => document.querySelectorAll('.lab-ghost, .lab-drop-line, .lab-slot, .lab-carried, .lab-dragging').length);
    console.log(name, JSON.stringify({ checked, before, after: await order(), left, errs }));
    await b.close();
  }
})();
