// The block frame (theme/molecules/block-frame.css, placed by
// frontend/src/utils/blockFrames.ts): one frame per picked block, a run's
// frames meeting with no gap and square corners, a scattered pick as separate
// runs, and the lifted card wearing the same frame. Screenshots of each.
const { chromium, webkit } = require('./_pw.cjs');
const OUT = require('./_pw.cjs').outDir;
(async () => {
  for (const [name, bt] of [['chromium', chromium], ['webkit', webkit]]) {
    const b = await bt.launch();
    const p = await b.newPage({ viewport: { width: 1300, height: 1900 }, deviceScaleFactor: 2 });
    const errs = []; p.on('pageerror', (e) => errs.push(String(e)));
    const meta = process.platform === 'darwin' ? 'Meta' : 'Control';
    const frames = (F) => p.evaluate((F) => [...document.querySelectorAll(F + ' .bn-block-frame-layer > .bn-block-frame')].map((f) => {
      const r = f.getBoundingClientRect(); const cs = getComputedStyle(f);
      return { top: +r.top.toFixed(1), bottom: +r.bottom.toFixed(1), joined: (f.hasAttribute('data-joined-start') ? '=' : '(') + (f.hasAttribute('data-joined-end') ? '=' : ')'),
        radii: [cs.borderTopLeftRadius, cs.borderTopRightRadius, cs.borderBottomRightRadius, cs.borderBottomLeftRadius].join(' '), keyline: cs.borderTopWidth + ' ' + cs.borderTopColor };
    }), F);
    const pick = async (F, i, mod) => {
      const bl = (await p.$$(F + ' .bn-nb-doc > .lab-block'))[i];
      await bl.evaluate((el) => el.scrollIntoView({ block: 'center' })); await bl.hover(); await p.waitForTimeout(130);
      const g = await (await p.$$(F + ' .bn-nb-doc > .lab-block .lab-grip'))[i].boundingBox();
      if (mod) await p.keyboard.down(mod);
      await p.mouse.click(g.x + g.width / 2, g.y + 10);
      if (mod) await p.keyboard.up(mod);
      await p.waitForTimeout(80);
    };
    const shot = async (F, file) => {
      const box = await p.evaluate((F) => { const fs = [...document.querySelectorAll(F + ' .bn-block-frame')]; const t = Math.min(...fs.map((f) => f.getBoundingClientRect().top)); const bt = Math.max(...fs.map((f) => f.getBoundingClientRect().bottom)); const d = document.querySelector(F + ' .bn-nb-doc').getBoundingClientRect(); return { x: d.left - 30, y: t - 20, width: d.width + 60, height: bt - t + 40 }; }, F);
      await p.screenshot({ path: `${OUT}/${name}-${file}.png`, clip: box });
    };
    const res = {};
    await p.goto('file://' + require('./_pw.cjs').labPath); await p.waitForTimeout(300);
    for (const [label, F] of [['light', '.mk-frame:not(.dark) .lab-root'], ['dark', '.mk-frame.dark .lab-root']]) {
      // A run of three: the heading, a paragraph and the card after it.
      await pick(F, 0); await pick(F, 2, 'Shift');
      const fr = await frames(F);
      res[`run3_${label}`] = fr.map((f) => f.joined).join(' ');
      res[`run3_gaps_${label}`] = fr.slice(1).map((f, i) => +(f.top - fr[i].bottom).toFixed(1));
      res[`run3_radii_${label}`] = fr.map((f) => f.radii);
      res[`keyline_${label}`] = fr[0]?.keyline;
      await shot(F, `frames-run3-${label}`);
      await p.keyboard.press('Escape'); await p.waitForTimeout(80);
    }
    // Scattered picks on the pile: two runs.
    await p.selectOption('#dg-page', 'pile'); await p.waitForTimeout(200);
    const L = '.mk-frame:not(.dark) .lab-root';
    await pick(L, 2); await pick(L, 3, 'Shift'); await pick(L, 6, meta);
    res.scattered = (await frames(L)).map((f) => f.joined).join(' ');
    await shot(L, 'frames-scattered');
    // The lifted card while dragging: the same frame, lifted.
    await p.click('.mk-dpresets button[data-p="sortable"]'); await p.waitForTimeout(80);
    await p.keyboard.press('Escape'); await p.waitForTimeout(80); // the scattered picks off: one block
    await pick(L, 3); // a quote card (block 2 is a heading, which carries its section)
    res.pickedBeforeDrag = await p.evaluate((L) => [...document.querySelectorAll(L + ' .bn-nb-doc > .lab-block')].map((x, i) => x.classList.contains('bn-nb-in-selection') ? i : null).filter((x) => x !== null), L);
    const g = await (await p.$$(L + ' .bn-nb-doc > .lab-block .lab-grip'))[3].boundingBox();
    await p.mouse.move(g.x + g.width / 2, g.y + 10); await p.mouse.down();
    for (let k = 1; k <= 10; k++) await p.mouse.move(g.x + 40, g.y + 10 + k * 12);
    await p.waitForTimeout(250);
    res.lifted = await p.evaluate(() => { const gh = document.querySelector('.lab-ghost'); if (!gh) return null; const cs = getComputedStyle(gh); return { kind: gh.dataset.kind, radius: cs.borderTopLeftRadius, keyline: cs.borderTopWidth + ' ' + cs.borderTopColor, fill: cs.backgroundColor, shadow: cs.boxShadow !== 'none' }; });
    await p.screenshot({ path: `${OUT}/${name}-frames-lifted.png`, clip: { x: g.x - 60, y: g.y - 80, width: 900, height: 420 } });
    await p.mouse.up(); await p.waitForTimeout(300);
    res.errors = errs;
    console.log(name, JSON.stringify(res, null, 1));
    await b.close();
  }
})();
