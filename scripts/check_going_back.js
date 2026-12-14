// Walks the ways back through the designer in a real browser and checks each one brings the design or step
// before it back: tapping the style before, undo and redo, the browser's back and forward between steps and
// the gallery, a slow server, a server that fails a few times or stays down, Ctrl+Z from the empty chat box.
// Run it against a local server with the web app built:
//   uv run fc serve
//   node scripts/check_going_back.js [http://127.0.0.1:8000]
// Needs Playwright with Chromium (npx playwright install chromium); it is not a dependency of the web app.
// The chat is reported as available (no API key needed): the gallery start only shows where it is.
const { chromium } = require('playwright');
const BASE = process.argv[2] || 'http://127.0.0.1:8000';
let fails = 0;
const check = (ok, what) => { console.log((ok ? 'PASS ' : 'FAIL ') + what); if (!ok) fails++; };
(async () => {
  const b = await chromium.launch({ args: ["--use-gl=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"] });
  const ctx = await b.newContext({ viewport: { width: 1500, height: 820 } });
  const p = await ctx.newPage();
  const errors = [];
  p.on('pageerror', e => errors.push(e.message));
  await p.route('**/api/assistant', async (route) => {
    const r = await route.fetch(); const j = await r.json(); j.available = true; delete j.reason; await route.fulfill({ json: j });
  });
  let designMode = 'ok'; let designCalls = 0;
  await p.route('**/api/design', async (route) => {
    designCalls++;
    if (designMode === 'slow') { await new Promise(r => setTimeout(r, 6000)); return route.continue().catch(() => {}); }
    if (designMode === 'flaky' && designCalls % 3 !== 0) return route.fulfill({ status: 503, body: 'upstream connect error' });
    if (designMode === 'down') return route.fulfill({ status: 503, body: 'upstream connect error' });
    return route.continue();
  });
  await p.route('**/api/design/steps*', async (route) => {
    if (designMode === 'slow') { await new Promise(r => setTimeout(r, 6000)); return route.continue().catch(() => {}); }
    return route.continue();
  });
  const st = () => p.evaluate(() => ({
    name: document.querySelector('.design-name, header input')?.getAttribute('placeholder'),
    dims: document.querySelector('.summary-dims')?.textContent,
    on: [...document.querySelectorAll('.pstep .choice.on .choice-label')].map(e => e.textContent).join(','),
    step: document.querySelector('.rail li.active .rail-name')?.textContent,
    gallery: !!document.querySelector('.gallery'),
    keep: document.querySelector('.gallery-head .btn')?.textContent,
    stale: !!document.querySelector('.pstep-body.stale'),
    disabled: [...document.querySelectorAll('.pstep .choice')].filter(c => c.disabled).length,
    updating: !!document.querySelector('.stage.updating'),
    busyText: document.querySelector('.summary-busy')?.textContent,
    alert: document.querySelector('.stage-alert')?.textContent?.slice(0, 120),
    undo: !document.querySelector('[aria-label="Undo"]').disabled,
    hist: history.length,
    hash: location.hash.slice(0, 12),
  }));
  const settle = async (ms = 1800) => p.waitForTimeout(ms);
  await p.goto(BASE + '/?debug');
  await p.waitForSelector('.gallery-card');
  const h0 = await p.evaluate(() => history.length);
  await p.locator('.gallery-card', { hasText: 'Cabinet' }).click();
  await p.waitForSelector('.pstep .choice'); await settle(3000);
  let s = await st();
  check(s.on === 'Sideboard' && s.step === 'Piece', `start on Sideboard, step Piece (${s.on}, ${s.step})`);
  check((await p.locator('.pstep-foot .btn', { hasText: 'Other pieces' }).count()) === 1, 'step 1 has a way back: ← Other pieces');

  // 1. tap Dresser, then Sideboard, undo and redo
  await p.locator('.pstep .choice', { hasText: 'Dresser' }).click(); await settle();
  s = await st(); check(s.dims?.startsWith('800 × 450 × 900') && s.on === 'Dresser', `Dresser shown (${s.dims})`);
  await p.locator('.pstep .choice', { hasText: 'Sideboard' }).click(); await settle();
  s = await st(); check(s.dims?.startsWith('1500 × 400 × 760') && s.on === 'Sideboard', `back to Sideboard by tapping it (${s.dims})`);
  await p.locator('[aria-label="Undo"]').click(); await settle();
  s = await st(); check(s.dims?.startsWith('800 × 450 × 900') && s.on === 'Dresser', `undo brings the Dresser back (${s.dims}, ${s.on})`);
  await p.locator('[aria-label="Undo"]').click(); await settle();
  s = await st(); check(s.dims?.startsWith('1500 × 400 × 760') && s.on === 'Sideboard', `undo again: the Sideboard (${s.dims})`);
  await p.locator('[aria-label="Redo"]').click(); await settle();
  s = await st(); check(s.dims?.startsWith('800 × 450 × 900'), `redo: the Dresser again (${s.dims})`);

  // 2. a slow server: the cards of the design before are dimmed and cannot be tapped, the stage says it is updating
  designMode = 'slow';
  await p.locator('.pstep .choice', { hasText: 'Sideboard' }).click();
  await p.waitForSelector('.stage.updating .summary-busy .busy-text', { timeout: 8000 }).catch(() => {});
  s = await st();
  check(s.stale && s.disabled >= 3, `while it updates the old cards are stale and disabled (${s.stale}, ${s.disabled})`);
  check(s.updating && /Updating/.test(s.busyText || ''), `stage says Updating (${s.busyText})`);
  check(s.name === null || !/Sideboard 800/.test(s.name || ''), `no mixed name like "Sideboard 800×900" (${s.name})`);
  await p.screenshot({ path: '/tmp/rb/e2e-slow.png' });
  await p.waitForFunction(() => (document.querySelector('.summary-dims')?.textContent || '').startsWith('1500') && !document.querySelector('.pstep-body.stale'), null, { timeout: 20000 }).catch(() => {});
  await settle(500);
  s = await st(); check(!s.stale && !s.updating && s.dims?.startsWith('1500'), `after the answer: fresh cards, Sideboard (${s.dims})`);
  designMode = 'ok';

  // 3. browser back between steps
  await p.locator('.pstep-foot .btn.primary').click(); await settle(); // Next: Size
  await p.locator('.pstep-foot .btn.primary').click(); await settle(); // Next: Layout
  s = await st(); const hashNow = s.hash;
  check(s.step === 'Wood', `on Wood (${s.step})`);
  await p.goBack(); await settle(800);
  s = await st(); check(s.step === 'Size', `browser back: Size (${s.step})`);
  check(s.hash === hashNow, `address still holds the design as it is (${s.hash})`);
  await p.goBack(); await settle(800);
  s = await st(); check(s.step === 'Piece' && !s.gallery, `browser back: Piece (${s.step})`);
  await p.goBack(); await settle(800);
  s = await st(); check(s.gallery && /Keep my cabinet/.test(s.keep || ''), `browser back: the gallery with "Keep my cabinet" (${s.keep})`);
  await p.goForward(); await settle(800);
  s = await st(); check(!s.gallery && s.step === 'Piece', `forward: Piece again (${s.step})`);
  check(s.dims?.startsWith('1500'), `the design did not change on back/forward (${s.dims})`);

  // 4. ← Other pieces, then Keep my cabinet goes back the way it came
  const len1 = await p.evaluate(() => history.length);
  await p.locator('.pstep-foot .btn', { hasText: 'Other pieces' }).click(); await settle(800);
  s = await st(); check(s.gallery, 'Other pieces opens the gallery');
  await p.locator('.gallery-head .btn', { hasText: 'Keep my' }).click(); await settle(1200);
  s = await st(); check(!s.gallery && s.step === 'Piece', `Keep my cabinet: back to Piece (${s.step})`);
  await p.goBack(); await settle(800);
  s = await st(); check(s.gallery, `back from there opens the gallery that came before (${s.gallery})`);
  await p.goForward(); await settle(800);

  // 5. a server that fails a few times and then answers: the design still arrives
  designMode = 'flaky'; designCalls = 0;
  await p.locator('.pstep .choice', { hasText: 'Nightstand' }).click();
  await p.waitForFunction(() => (document.querySelector('.summary-dims')?.textContent || '').startsWith('450') || !!document.querySelector('.stage-alert'), null, { timeout: 30000 }).catch(() => {});
  await settle(500);
  s = await st(); check(s.dims?.startsWith('450') && !s.alert, `after two 503s the Nightstand arrives (${s.dims}, calls ${designCalls})`);

  // 6. a server that stays down: the stage says the 3D view is not up to date, Try again works once it is back
  designMode = 'down';
  await p.locator('.pstep .choice', { hasText: 'Wardrobe' }).click();
  await p.waitForFunction(() => /could not be updated/.test(document.querySelector('.stage-alert')?.textContent || ''), null, { timeout: 40000 }).catch(() => {});
  s = await st(); check(/could not be updated/.test(s.alert || ''), `down: alert shown (${s.alert})`);
  await p.screenshot({ path: '/tmp/rb/e2e-down.png' });
  designMode = 'ok';
  await p.locator('.stage-alert .link', { hasText: 'Try again' }).click(); await settle(2500);
  s = await st(); check(!s.alert && s.dims?.startsWith('1000'), `Try again: the Wardrobe (${s.dims})`);

  // 7. Ctrl+Z with the cursor in the empty chat box takes the design back
  await p.locator('.pstep .choice', { hasText: 'Dresser' }).click();
  await p.waitForFunction(() => (document.querySelector('.summary-dims')?.textContent || '').startsWith('800'), null, { timeout: 20000 });
  await settle(800);
  await p.locator('textarea').first().click();
  await p.keyboard.press('Control+z');
  await p.waitForFunction(() => (document.querySelector('.summary-dims')?.textContent || '').startsWith('1000'), null, { timeout: 20000 }).catch(() => {});
  s = await st(); check(s.dims?.startsWith('1000'), `Ctrl+Z in the empty chat box: back to the Wardrobe (${s.dims})`);
  await p.locator('textarea').first().fill('etwas');
  await p.keyboard.press('Control+z'); await settle(800);
  s = await st(); check(s.dims?.startsWith('1000'), `Ctrl+Z in a box with text stays with the text (${s.dims})`);

  // 8. a reload keeps the step and the design
  await p.reload(); await p.waitForSelector('.pstep .choice'); await settle(2500);
  s = await st(); check(!s.gallery && s.dims?.startsWith('1000'), `reload keeps the design (${s.dims}, ${s.step})`);

  check(errors.length === 0, 'no page errors ' + errors.join(' | '));
  console.log(fails ? `${fails} FAILED` : "ALL PASSED");
  process.exitCode = fails ? 1 : 0;
  await b.close();
})();
