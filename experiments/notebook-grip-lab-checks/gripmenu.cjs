// The grip's menu (a lab switch, off by default): Move Block Up / Down / Remove, by pointer and keys.
const { chromium, webkit, labPath } = require('./_pw.cjs');
const FILE = 'file://' + labPath;
const F = '.mk-frame:not(.dark) .lab-root';
const meta = process.platform === 'darwin' ? 'Meta' : 'Control';
(async () => {
  for (const [name, bt] of [['chromium', chromium], ['webkit', webkit]]) {
    const b = await bt.launch();
    const p = await b.newPage({ viewport: { width: 1300, height: 1900 } });
    const errs = []; p.on('pageerror', (e) => errs.push(String(e)));
    const res = {};
    const order = () => p.evaluate((F) => [...document.querySelector(F).querySelectorAll('.bn-nb-doc > .lab-block')].map((x) => (x.querySelector('.quote-text') || x.querySelector('.lab-body')).textContent.trim().slice(0, 6)).join('|'), F);
    const items = () => p.evaluate(() => [...document.querySelectorAll('.lab-menu [role="menuitem"]')].map((x) => x.textContent.slice(1) + (x.getAttribute('aria-disabled') === 'true' ? ' (off)' : '')));
    async function clickGrip(i, mod) {
      const bl = (await p.$$(F + ' .bn-nb-doc > .lab-block'))[i];
      await bl.hover(); await p.waitForTimeout(130);
      const g = await (await p.$$(F + ' .bn-nb-doc > .lab-block .lab-grip'))[i].boundingBox();
      if (mod) await p.keyboard.down(mod);
      await p.mouse.click(g.x + 8, g.y + 10);
      if (mod) await p.keyboard.up(mod);
    }
    await p.goto(FILE); await p.waitForTimeout(250);
    // Off by default: a click selects, no menu.
    await clickGrip(1);
    res.offByDefault = { menu: (await items()).length };
    await p.check('#dg-menu');
    const s0 = await order();
    // The first block: Move Up greyed.
    await clickGrip(0);
    res.atTop = await items();
    await p.keyboard.press('Escape');
    res.escapeCloses = (await items()).length === 0;
    // A click on Move Block Down moves the paragraph one step.
    await clickGrip(1);
    await p.click('.lab-menu [data-key="down"]');
    res.down = { order: await order(), closed: (await items()).length === 0, picked: await p.evaluate((F) => document.querySelector(F + ' .bn-nb-in-selection .lab-body').textContent.trim().slice(0, 6), F) };
    // By keys: open, ↓ to the first live row (Move Up), Return.
    await clickGrip(2);
    await p.keyboard.press('ArrowDown'); await p.keyboard.press('Enter');
    res.keysUp = await order();
    // Remove a card, then ⌘Z.
    const cardIdx = await p.evaluate((F) => [...document.querySelector(F).querySelectorAll('.bn-nb-doc > .lab-block')].findIndex((x) => x.classList.contains('lab-ev')), F);
    await clickGrip(cardIdx);
    res.cardItems = await items();
    await p.click('.lab-menu [data-key="remove"]');
    const removed = await order();
    await p.keyboard.press(`${meta}+z`);
    res.remove = { removed, undone: await order() };
    // A scattered selection: both moves greyed.
    await p.selectOption('#dg-page', 'pile'); await p.waitForTimeout(150);
    await clickGrip(4); await p.keyboard.press('Escape');
    await clickGrip(6, meta);
    await clickGrip(6); // a plain click inside the selection opens the menu for all of it
    res.scattered = await items();
    await p.keyboard.press('Escape');
    // A run of three: the menu moves it as one, and it stays selected.
    await clickGrip(3); await p.keyboard.press('Escape');
    await clickGrip(5, 'Shift'); // a modified click opens no menu
    const runBefore = await order();
    await clickGrip(4);
    res.runItems = await items();
    await p.click('.lab-menu [data-key="down"]');
    res.run = { before: runBefore, after: await order(), picked: await p.evaluate((F) => [...document.querySelector(F).querySelectorAll('.bn-nb-doc > .lab-block')].map((x, i) => (x.classList.contains('bn-nb-in-selection') ? i : null)).filter((x) => x !== null).join(','), F) };
    res.start = s0; res.errs = errs;
    console.log(name, JSON.stringify(res, null, 1));
    await b.close();
  }
})();
