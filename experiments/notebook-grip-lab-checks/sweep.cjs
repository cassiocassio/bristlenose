// Flicker probe: sweep the pointer at ~60fps through the lab and count frames
// where the controls under it drop out. Two sweeps:
//   1. down the margin column (the grip's x) from the heading to the last block;
//   2. across, from inside the paragraph's text out to the grip, then to the +.
// "Dropout" = no block's controls at >= 0.5 opacity while the pointer is over
// the page's vertical extent in the margin column.
const { chromium, webkit } = require('./_pw.cjs');
(async () => {
  for (const [name, bt] of [['chromium', chromium], ['webkit', webkit]]) {
    const b = await bt.launch();
    const p = await b.newPage({ viewport: { width: 1300, height: 1000 } });
    await p.goto('file://' + require('./_pw.cjs').labPath);
    await p.waitForTimeout(400);
    const geo = await p.evaluate(() => {
      const r = document.querySelector('.mk-frame .lab-root');
      const blocks = [...r.querySelectorAll('.lab-block')];
      const g = blocks[0].querySelector('.lab-grip').getBoundingClientRect();
      const pl = blocks[1].querySelector('.lab-plus').getBoundingClientRect();
      const para = blocks[1].getBoundingClientRect();
      return { gx: g.left + g.width / 2, top: blocks[0].getBoundingClientRect().top + 2,
        bottom: blocks[blocks.length - 1].getBoundingClientRect().bottom - 2,
        py: para.top + 10, px: para.left + 40, plx: pl.left + pl.width / 2, ply: pl.top + pl.height / 2 };
    });
    const visible = () => p.evaluate(() => [...document.querySelector('.mk-frame .lab-root').querySelectorAll('.lab-ctl')]
      .some((c) => parseFloat(getComputedStyle(c).opacity) >= 0.5));
    // 1. down the margin column
    let frames = 0, drop = 0, runs = 0, inRun = false;
    await p.mouse.move(geo.gx, geo.top);
    await p.waitForTimeout(300);
    for (let y = geo.top; y <= geo.bottom; y += 3) {
      await p.mouse.move(geo.gx, y);
      await p.waitForTimeout(16);
      frames += 1;
      const v = await visible();
      if (!v) { drop += 1; if (!inRun) { runs += 1; inRun = true; } } else inRun = false;
    }
    // 2. across: text -> grip -> +
    let frames2 = 0, drop2 = 0;
    await p.mouse.move(geo.px, geo.py);
    await p.waitForTimeout(300);
    const steps = 20;
    for (let i = 1; i <= steps; i++) {
      const x = geo.px + ((geo.plx - geo.px) * i) / steps;
      const y = geo.py + ((geo.ply - geo.py) * i) / steps;
      await p.mouse.move(x, y);
      await p.waitForTimeout(16);
      frames2 += 1;
      if (!(await visible())) drop2 += 1;
    }
    console.log(name, JSON.stringify({ down: { frames, dropoutFrames: drop, dropoutRuns: runs }, across: { frames: frames2, dropoutFrames: drop2 } }));
    await b.close();
  }
})();
