// The Finder behaviours the Mac-feel review asked for (6 Dec 2026), one case each.
const { chromium, webkit, labPath } = require('./_pw.cjs');
const FILE = 'file://' + labPath;
const F = '.mk-frame:not(.dark) .lab-root';
const meta = process.platform === 'darwin' ? 'Meta' : 'Control'; // as the lab: ⌘ on the Mac
(async () => {
  for (const [name, bt] of [['chromium', chromium], ['webkit', webkit]]) {
    const b = await bt.launch();
    const res = {};
    async function page(h = 1900) {
      const p = await b.newPage({ viewport: { width: 1300, height: h } });
      p._errs = []; p.on('pageerror', (e) => p._errs.push(String(e)));
      await p.goto(FILE); await p.waitForTimeout(250);
      await p.selectOption('#dg-page', 'pile'); await p.waitForTimeout(150);
      return p;
    }
    const sel = (p) => p.evaluate((F) => [...document.querySelector(F).querySelectorAll('.bn-nb-doc > .lab-block')].map((x, i) => (x.classList.contains('bn-nb-in-selection') ? i : null)).filter((x) => x !== null).join(','), F);
    const order = (p) => p.evaluate((F) => [...document.querySelector(F).querySelectorAll('.bn-nb-doc > .lab-block')].map((x) => (x.querySelector('.quote-text') || x.querySelector('.lab-body')).textContent.trim().slice(0, 6)).join('|'), F);
    const left = (p) => p.evaluate(() => document.querySelectorAll('.lab-ghost, .lab-flyer, .lab-drop-line, .lab-slot, .lab-carried, .lab-dragging').length);
    async function grip(p, i, center = true) {
      const bl = (await p.$$(F + ' .bn-nb-doc > .lab-block'))[i];
      if (center) await bl.evaluate((el) => el.scrollIntoView({ block: 'center' }));
      await bl.hover(); await p.waitForTimeout(130);
      return (await p.$$(F + ' .bn-nb-doc > .lab-block .lab-grip'))[i].boundingBox();
    }
    async function click(p, i, mod) { const g = await grip(p, i); if (mod) await p.keyboard.down(mod); await p.mouse.click(g.x + 8, g.y + 10); if (mod) await p.keyboard.up(mod); }

    // 1. A plain press on an unpicked grip picks it alone, on the press.
    { const p = await page(); await click(p, 4); await click(p, 6, meta);
      const g = await grip(p, 8); await p.mouse.move(g.x + 8, g.y + 10); await p.mouse.down();
      const onPress = await sel(p);
      await p.mouse.up();
      res.pressPicksAlone = { before: '4,6', onPress, afterRelease: await sel(p), errs: p._errs }; await p.close(); }
    // 2. Shift held at the start of a drag extends, then carries the run.
    { const p = await page(); await click(p, 3);
      const g = await grip(p, 5); await p.keyboard.down('Shift'); await p.mouse.move(g.x + 8, g.y + 10); await p.mouse.down();
      await p.mouse.move(g.x + 14, g.y + 40); await p.keyboard.up('Shift'); await p.mouse.move(g.x + 20, g.y + 80); await p.waitForTimeout(300);
      const carried = await p.evaluate(() => document.querySelector('.lab-ghost .lab-count')?.textContent ?? '1');
      await p.keyboard.press('Escape'); await p.mouse.up(); await p.waitForTimeout(300);
      res.shiftDrag = { carried, sel: await sel(p), left: await left(p), errs: p._errs }; await p.close(); }
    // 3. On the Mac, Control-click is the context click: the selection stays.
    { const p = await page(); await click(p, 4); await click(p, 6, meta);
      await click(p, 8, 'Control');
      res.controlClick = { sel: await sel(p), expected: process.platform === 'darwin' ? '4,6' : '4,6,8', errs: p._errs }; await p.close(); }
    // 4. A ⌘- or Shift-click in the text leaves the picked blocks; a plain one clears them.
    { const p = await page(); await click(p, 4); await click(p, 6, meta);
      const para = await (await p.$$(F + ' .bn-nb-doc > .lab-block'))[1].boundingBox();
      await p.keyboard.down(meta); await p.mouse.click(para.x + 40, para.y + 10); await p.keyboard.up(meta);
      const afterMod = await sel(p);
      await p.mouse.click(para.x + 40, para.y + 10);
      res.textClick = { afterModified: afterMod, afterPlain: await sel(p), errs: p._errs }; await p.close(); }
    // 5. ⌘A with blocks picked picks them all.
    { const p = await page(); await click(p, 4); await p.keyboard.press(`${meta}+a`);
      res.selectAll = { sel: await sel(p), errs: p._errs }; await p.close(); }
    // 6. Undo puts back the order and what was picked.
    { const p = await page(); const s0 = await order(p); await click(p, 4); await click(p, 6, meta); await click(p, 8, meta);
      await p.keyboard.press('Delete'); await p.mouse.click(5, 5); await p.keyboard.press(`${meta}+z`);
      res.undoSelection = { order: (await order(p)) === s0, sel: await sel(p), errs: p._errs }; await p.close(); }
    // 7. A drag held near the window's top edge scrolls the page up, and lands at the top.
    { const p = await page(900);
      const last = (await p.$$(F + ' .bn-nb-doc > .lab-block'))[9];
      await last.evaluate((el) => el.scrollIntoView({ block: 'end' })); await p.waitForTimeout(100);
      const y0 = await p.evaluate(() => scrollY);
      await last.hover(); await p.waitForTimeout(130);
      const g = (await p.$$(F + ' .bn-nb-doc > .lab-block .lab-grip'))[9]; const gb = await g.boundingBox();
      const top = await p.evaluate(() => document.querySelector('.mk-bar').getBoundingClientRect().bottom);
      await p.mouse.move(gb.x + 8, gb.y + 10); await p.mouse.down();
      for (let k = 1; k <= 10; k++) await p.mouse.move(gb.x + 14, gb.y + 10 + ((top + 8 - (gb.y + 10)) * k) / 10);
      await p.waitForTimeout(2500);
      const y1 = await p.evaluate(() => scrollY);
      const badge = await p.evaluate(() => { const c = document.querySelector('.lab-ghost .lab-count'); return c ? Math.round(c.getBoundingClientRect().left) : null; });
      // Now over the first gap's band: below the title-less page top, above the first heading's middle.
      const h0 = await (await p.$$(F + ' .bn-nb-doc > .lab-block'))[0].boundingBox();
      await p.mouse.move(gb.x + 14, h0.y + 4); await p.waitForTimeout(250);
      await p.mouse.up(); await p.waitForTimeout(400);
      res.autoscroll = { scrolledUp: Math.round(y0 - y1), first: (await order(p)).split('|')[0], left: await left(p), errs: p._errs }; await p.close(); }
    // 8. Several picked: the count sits by the pointer, not at the stack's far end.
    { const p = await page(); await click(p, 4); await click(p, 6, meta); await click(p, 8, meta);
      const g = await grip(p, 6); await p.mouse.move(g.x + 8, g.y + 10); await p.mouse.down();
      await p.mouse.move(g.x + 14, g.y - 40); await p.mouse.move(g.x + 20, g.y - 120); await p.waitForTimeout(350);
      const pos = await p.evaluate(() => { const c = document.querySelector('.lab-ghost .lab-count').getBoundingClientRect(); const s = document.querySelector('.lab-ghost').getBoundingClientRect(); return { badgeLeft: Math.round(c.left), stackLeft: Math.round(s.left), stackRight: Math.round(s.right) }; });
      await p.keyboard.press('Escape'); await p.mouse.up(); await p.waitForTimeout(300);
      res.badge = { ...pos, pointerX: Math.round(g.x + 20), nearPointer: Math.abs(pos.badgeLeft - (g.x + 20)) < 40, errs: p._errs }; await p.close(); }
    // 9. A heading's drag carries its section; cancelled, only the heading stays picked.
    for (const preset of ['sortable', 'finder']) {
      const p = await b.newPage({ viewport: { width: 1300, height: 1900 } });
      p._errs = []; p.on('pageerror', (e) => p._errs.push(String(e)));
      await p.goto(FILE); await p.waitForTimeout(250);
      await p.click(`.mk-dpresets button[data-p="${preset}"]`);
      const g = await grip(p, 4); // "What would help", with its paragraph
      await p.mouse.move(g.x + 8, g.y + 10); await p.mouse.down();
      await p.mouse.move(g.x + 14, g.y - 30); await p.mouse.move(g.x + 20, g.y - 90); await p.waitForTimeout(250);
      const during = await sel(p);
      await p.keyboard.press('Escape'); await p.mouse.up(); await p.waitForTimeout(350);
      res['sectionCancel_' + preset] = { during, after: await sel(p), left: await left(p), errs: p._errs }; await p.close();
    }
    // 10. A scattered selection dropped inside its own span gathers there, in order.
    { const p = await page(); await p.click('.mk-dpresets button[data-p="finder"]'); // nothing moves while it drags
      await click(p, 4); await click(p, 6, meta); await click(p, 8, meta);
      const sister = await (await p.$$(F + ' .bn-nb-doc > .lab-block'))[5].boundingBox();
      const g = await grip(p, 6, false); await p.mouse.move(g.x + 8, g.y + 10); await p.mouse.down();
      for (let k = 1; k <= 8; k++) await p.mouse.move(g.x + 14, g.y + 10 + ((sister.y + sister.height + 3 - (g.y + 10)) * k) / 8);
      await p.waitForTimeout(250); await p.mouse.up(); await p.waitForTimeout(350);
      res.dropInsideOwnSpan = { order: await order(p), expected: 'Why pe|The st|Unsort|I got |My sis|If it |Check:|The co|I clos|Why do', left: await left(p), errs: p._errs }; await p.close(); }
    console.log(name, JSON.stringify(res));
    await b.close();
  }
})();
