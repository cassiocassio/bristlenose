// The room a gap opens: full, the stack's, or full while the next block's head stays in view.
const { chromium, webkit } = require('./_pw.cjs');
const F = '.mk-frame:not(.dark) .lab-root';
const OUT = require('./_pw.cjs').outDir;
(async () => {
  for (const [name, bt] of [['chromium', chromium], ['webkit', webkit]]) {
    const b = await bt.launch(); const p = await b.newPage({ viewport: { width: 1300, height: 1100 }, deviceScaleFactor: 2 });
    const errs = []; p.on('pageerror', (e) => errs.push(String(e)));
    const meta = process.platform === 'darwin' ? 'Meta' : 'Control'; // as the lab: ⌘ on the Mac
    const blocks = () => p.$$(F + ' .bn-nb-doc > .lab-block');
    const out = {};
    for (const room of ['head', 'full', 'stack']) {
      for (const where of ['high', 'low']) {
        await p.goto('file://' + require('./_pw.cjs').labPath); await p.waitForTimeout(250);
        await p.selectOption('#dg-page', 'pile'); await p.selectOption('#dg-room', room); await p.waitForTimeout(150);
        // Put the gap after "The start of a chapter." high in the window, or low.
        await (await blocks())[1].evaluate((el, y) => { const r = el.getBoundingClientRect(); scrollBy(0, r.bottom - y); }, where === 'high' ? 320 : 760);
        await p.waitForTimeout(100);
        // Pick three cards from below with Cmd, without scrolling (keyboard + script clicks on grips).
        await p.evaluate(([F]) => {
          const bl = [...document.querySelector(F).querySelectorAll('.bn-nb-doc > .lab-block')];
          bl.forEach((x) => x.classList.remove('bn-nb-in-selection'));
          [5, 7, 9].forEach((i) => bl[i].classList.add('bn-nb-in-selection'));
        }, [F]);
        // Drag from the first line of the selected block 5's grip only if on screen; else from block 3's grip with Cmd (joins).
        const bl = await blocks();
        const target = (await bl[1].boundingBox());
        const src = await bl[3].boundingBox();
        await bl[3].hover(); await p.waitForTimeout(130);
        const g = (await p.$$(F + ' .bn-nb-doc > .lab-block .lab-grip'))[3]; const gb = await g.boundingBox();
        const sx = gb.x + 8, sy = Math.max(gb.y + 10, 250);
        await p.keyboard.down(meta); await p.mouse.move(sx, sy); await p.mouse.down();
        await p.mouse.move(sx + 10, sy - 10); await p.keyboard.up(meta);
        const ty = target.y + target.height + 3;
        for (let k = 1; k <= 16; k++) await p.mouse.move(sx + 10, sy - 10 + ((ty - (sy - 10)) * k) / 16);
        await p.waitForTimeout(350);
        const r = await p.evaluate(([F]) => {
          const root = document.querySelector(F);
          const bl = [...root.querySelectorAll('.bn-nb-doc > .lab-block')].filter((x) => !x.classList.contains('lab-carried'));
          const next = bl[2]; // "Unsorted", the block after the gap
          const nr = next.getBoundingClientRect();
          return { carriedH: drag ? drag.carried.map((x) => Math.round(x.getBoundingClientRect().height) + ':' + (x.querySelector('.quote-text')||x).textContent.trim().slice(0,6)) : null, room: root._room, nextTop: Math.round(nr.top), nextHeadBottom: Math.round(nr.top + Math.min(nr.height, 60)), window: innerHeight, nextHeadVisible: nr.top + Math.min(nr.height, 30) <= innerHeight };
        }, [F]);
        if (room === 'head') await p.screenshot({ path: `${OUT}/${name}-room-${where}.png` });
        await p.mouse.up(); await p.waitForTimeout(400);
        const after = await p.evaluate((F) => [...document.querySelector(F).querySelectorAll('.bn-nb-doc > .lab-block')].map((x) => (x.querySelector('.quote-text') || x.querySelector('.lab-body')).textContent.trim().slice(0, 8)).join('|'), F);
        const left = await p.evaluate(() => document.querySelectorAll('.lab-ghost, .lab-flyer, .lab-drop-line, .lab-slot, .lab-carried, .lab-dragging').length);
        out[`${room}-${where}`] = { ...r, after, left, srcOnScreen: src.y > 0 };
      }
    }
    console.log(name, JSON.stringify(out, null, 1), 'errors:', JSON.stringify(errs));
    await b.close();
  }
})();
