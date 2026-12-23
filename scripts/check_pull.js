// Changes a piece by pulling the handles in the 3D view, in a real browser: with the mouse on a desktop, with a
// finger on a phone, and with the keyboard. Checks that the piece, its price and its checks follow the hand, that
// letting go is one step to undo, that Escape takes a pull back, and that a tapped part has handles of its own.
// Run it against a local server with the web app built:
//   uv run fc serve
//   node scripts/check_pull.js [http://127.0.0.1:8000]
// Needs Playwright with Chromium (npx playwright install chromium); it is not a dependency of the web app.
// The chat is reported as locked whatever the server says, so no access code and no AI call is needed.
const { chromium } = require('playwright');
const BASE = process.argv[2] || 'http://127.0.0.1:8000';
const SHOTS = process.env.SHOTS; // a folder for a screenshot of each stage
let fails = 0;
const check = (ok, what) => { console.log((ok ? 'PASS ' : 'FAIL ') + what); if (!ok) fails++; };
const hash = (spec) => '#d=' + Buffer.from(JSON.stringify(spec)).toString('base64url');
const SLOW = 40000; // a machine without a graphics card takes its time over the first picture

async function open(b, kind, path) {
  const phone = kind === 'phone';
  const ctx = await b.newContext({ viewport: phone ? { width: 390, height: 844 } : { width: 1440, height: 900 }, hasTouch: phone, isMobile: phone });
  const p = await ctx.newPage();
  p.errors = [];
  p.on('pageerror', (e) => p.errors.push(e.message));
  await p.route('**/api/assistant', async (route) => {
    const r = await route.fetch(); const j = await r.json();
    await route.fulfill({ json: { ...j, available: false, locked: true, reason: 'The chat is private in this demo.' } });
  });
  await p.goto(`${BASE}/?debug${path}`);
  p.shot = (n) => (SHOTS ? p.screenshot({ path: `${SHOTS}/${n}.png` }) : null);
  p.dims = () => p.evaluate(() => document.querySelector('.summary-dims')?.textContent ?? '');
  p.grips = () => p.evaluate(() => Object.fromEntries([...document.querySelectorAll('.grip')]
    .filter((e) => e.style.visibility === 'visible' && getComputedStyle(e).opacity !== '0')
    .map((e) => { const r = e.getBoundingClientRect(); return [e.dataset.grip, { x: r.x + r.width / 2, y: r.y + r.height / 2,
      turn: parseFloat(e.style.getPropertyValue('--turn')) * Math.PI / 180, now: +e.getAttribute('aria-valuenow') }]; })));
  p.has = (key) => p.waitForFunction((k) => document.querySelector(`[data-grip="${k}"]`)?.style.visibility === 'visible', key, { timeout: SLOW });
  p.bubble = () => p.evaluate(() => document.querySelector('.pull-bubble')?.innerText.replace(/\s+/g, ' ') ?? null);
  // the picture is drawn only when something changes: a machine without a graphics card is busy enough with that
  p.calm = async () => { await p.waitForFunction(() => window.__fcDebug && document.querySelector('.summary-dims'), null, { timeout: SLOW });
    await p.evaluate(() => window.__fcDebug.get().setFrameloop('demand')); };
  p.settled = () => p.waitForFunction(() => !document.querySelector('.pull-bubble') && !document.querySelector('.summary-busy'), null, { timeout: SLOW });
  p.reads = (re) => p.waitForFunction(([s]) => new RegExp(s).test(document.querySelector('.summary-dims')?.textContent ?? ''), [re.source], { timeout: SLOW }).then(() => true, () => false);
  return p;
}

/** Pull a handle `px` pixels along its way (negative: back); `at` runs with the button still down. */
async function pull(p, key, px, at, leave = 'up') {
  const g = (await p.grips())[key];
  if (!g) throw new Error(`no handle ${key}`);
  const [dx, dy] = [Math.cos(g.turn) * px, Math.sin(g.turn) * px];
  await p.mouse.move(g.x, g.y);
  await p.mouse.down();
  for (let i = 1; i <= 6; i++) await p.mouse.move(g.x + (dx * i) / 6, g.y + (dy * i) / 6);
  await p.waitForFunction(() => { const t = document.querySelector('.pull-bubble')?.innerText; return t && !/Checking/.test(t); }, null, { timeout: SLOW });
  await p.waitForTimeout(400);
  const seen = at ? await at() : null;
  if (leave === 'escape') await p.keyboard.press('Escape');
  await p.mouse.up();
  await p.settled();
  return seen;
}

async function sizeStep(b) {
  const p = await open(b, 'desktop', '');
  await p.locator('.gallery-card', { hasText: 'Play table' }).click({ timeout: SLOW });
  await p.calm();
  await p.has('len');
  await p.mouse.move(5, 890);
  const bare = await p.waitForFunction(() => [...document.querySelectorAll('.grip')].every((e) => getComputedStyle(e).opacity === '0'), null, { timeout: 8000 }).then(() => true, () => false);
  check(bare, 'size step: in View the piece stands alone while the mouse is elsewhere');
  await p.locator('.pstep-foot .btn.primary').click();
  await p.waitForFunction(() => /round handle/.test(document.querySelector('.pstep-hint')?.textContent ?? ''), null, { timeout: SLOW });
  await p.has('len');
  await p.waitForTimeout(700);
  const g = await p.grips();
  check(g.len && g.wid && g.hgt, `size step: handles for length, depth and height are there by themselves (${Object.keys(g)})`);
  const labels = await p.locator('.dim.edit').allTextContents();
  check(labels.length === 3, `size step: so are the sizes (${labels.join(', ')})`);
  check(await p.locator('[data-mode="sizes"]').getAttribute('aria-checked') === 'true', 'size step: the tools say that Sizes is on');
  await p.shot('1-size-step');

  const before = await p.dims();
  const link = p.url();
  const mid = await pull(p, 'len', 110, async () => {
    await p.shot('2-pulling');
    return { bubble: await p.bubble(), dims: await p.dims(), link: p.url(), tools: await p.evaluate(() => getComputedStyle(document.querySelector('.stage-tools')).opacity) };
  });
  check(/Length .*mm .*CHF/.test(mid.bubble) && /passed|Passes/.test(mid.bubble), `a pull shows size, checks and price at the hand (${mid.bubble})`);
  check(mid.dims !== before, `the piece follows the hand before it lets go (${before} -> ${mid.dims})`);
  check(mid.link === link, 'the design itself waits until the handle is let go');
  check(mid.tools === '0', 'the tools make way during a pull');
  const after = await p.dims();
  check(after === mid.dims, `letting go keeps what was under the hand (${after})`);
  await p.keyboard.press('Control+z');
  check(await p.reads(new RegExp(before)), `one undo takes the whole pull back (${await p.dims()})`);

  await p.has('len'); await p.settled(); await p.waitForTimeout(900);
  const undo = p.locator('.undo-redo button').first();
  const could = await undo.isEnabled();
  await pull(p, 'wid', 60, null, 'escape');
  await p.waitForTimeout(400);
  check(await p.dims() === before && (await undo.isEnabled()) === could, `Escape calls a pull off and leaves no step (${await p.dims()})`);

  await p.has('len'); await p.waitForTimeout(500);
  const at = (await p.grips()).len;
  await p.mouse.click(at.x, at.y);
  await p.waitForSelector('.dim-editor input', { timeout: 5000 });
  await p.keyboard.type('910');
  await p.keyboard.press('Enter');
  check(await p.reads(/^910 /), `a tap on a handle opens the size to type (${await p.dims()})`);

  await p.settled(); await p.has('len');
  await p.locator('[data-grip="len"]').focus();
  for (let i = 0; i < 3; i++) await p.keyboard.press('ArrowRight');
  check(await p.reads(/^940 /), `three presses of an arrow key are three steps (${await p.dims()})`);

  await p.locator('[data-mode="view"]').click();
  await p.mouse.move(5, 890);
  await p.waitForTimeout(500);
  check(await p.locator('.dim.edit').count() === 0 && Object.keys(await p.grips()).filter((k) => k !== 'len').length === 0, 'size step: View still shows the piece alone when asked for');
  check(!p.errors.length, `size step: no script errors (${p.errors.join('; ')})`);
  await p.context().close();
}

async function parts(b) {
  const p = await open(b, 'desktop', hash({ option: 'SH-A' }));
  await p.calm();
  await p.locator('[data-mode="sizes"]').click();
  await p.has('len');
  await p.waitForTimeout(600);
  const bad = await pull(p, 'len', 150, async () => {
    await p.shot('3-fails-here');
    return { bubble: await p.bubble(), alert: await p.locator('.stage-alert').count() };
  });
  check(/Fails: shelf sag/.test(bad.bubble), `a pull says which check fails there (${bad.bubble})`);
  check(bad.alert === 0, 'the big warning waits while the handle is pulled');
  await p.waitForSelector('.stage-alert .fix-btn', { timeout: SLOW });
  check(true, 'and comes, with its one-tap fixes, when it is let go');
  await p.keyboard.press('Control+z');
  await p.reads(/^800 /);
  await p.settled();
  await p.waitForTimeout(900);
  // tap the second shelf
  const at = await p.evaluate(() => {
    const s = window.__fcDebug.get(); let m = null;
    s.scene.traverse((o) => { if (!m && o.userData.part === 'shelf-2') m = o; });
    const v = m.getWorldPosition(new s.camera.position.constructor()).project(s.camera);
    const r = s.gl.domElement.getBoundingClientRect();
    return [r.x + ((v.x + 1) / 2) * r.width, r.y + ((1 - v.y) / 2) * r.height];
  });
  await p.mouse.click(at[0], at[1]);
  await p.has('part:shelf');
  await p.waitForTimeout(1500);
  check(Object.keys(await p.grips()).join() === 'part:shelf', 'a tapped shelf has its own handle, and only that');
  const shelf = await pull(p, 'part:shelf', 40, async () => { await p.shot('4-shelf'); return p.bubble(); });
  check(/mm below · \d+ mm above/.test(shelf) && !/336 mm below/.test(shelf), `it moves the shelf between its neighbours (${shelf})`);
  const gaps = await p.evaluate(() => JSON.parse(atob(location.hash.slice(3).replace(/-/g, '+').replace(/_/g, '/')).replace(/^[^{]*/, '')));
  check(JSON.stringify(gaps).includes('compartments_mm'), 'and the link holds the new heights');
  check(!p.errors.length, `parts: no script errors (${p.errors.join('; ')})`);
  await p.context().close();

  // a stool cannot be deeper than it is long: a handle let go there goes back to where it can be built
  const q = await open(b, 'desktop', hash({ option: 'SL-A' }));
  await q.calm();
  await q.locator('[data-mode="sizes"]').click();
  await q.has('wid');
  await q.waitForTimeout(600);
  const stuck = await pull(q, 'wid', 170, async () => { await q.shot('5-cannot'); return q.bubble(); });
  check(/Can't be built/.test(stuck), `a pull says where the piece cannot be built (${stuck})`);
  const said = await q.locator('.toast').textContent().catch(() => '');
  check(/went back to/.test(said) && await q.locator('.stage-alert').count() === 0, `let go there, it goes back and says so (${said})`);
  await q.context().close();
}

async function phone(b) {
  const p = await open(b, 'phone', '');
  await p.locator('.gallery-card', { hasText: 'Play table' }).tap({ timeout: SLOW });
  await p.calm();
  await p.locator('.pstep-foot .btn.primary').tap();
  await p.has('len');
  await p.waitForTimeout(900);
  const g = await p.grips();
  check(Object.keys(g).length === 3, `phone: the size step has its handles (${Object.keys(g)})`);
  await p.shot('6-phone');
  const before = await p.dims();
  const cdp = await p.context().newCDPSession(p);
  const touch = (type, x, y) => cdp.send('Input.dispatchTouchEvent', { type, touchPoints: type === 'touchEnd' ? [] : [{ x, y }] });
  const scroll = await p.evaluate(() => scrollY + (document.querySelector('.pstep')?.scrollTop ?? 0));
  const { x, y, turn } = g.hgt;
  await touch('touchStart', x, y);
  for (let i = 1; i <= 6; i++) await touch('touchMove', x + Math.cos(turn) * 5 * i, y + Math.sin(turn) * 5 * i);
  await p.waitForFunction(() => { const t = document.querySelector('.pull-bubble')?.innerText; return t && !/Checking/.test(t); }, null, { timeout: SLOW });
  await p.waitForTimeout(400);
  await p.shot('7-phone-pull');
  const box = await p.locator('.pull-bubble').boundingBox();
  check(box.x >= 0 && box.x + box.width <= 390 && box.y > 50, `phone: the label stays on the screen (${await p.bubble()})`);
  await touch('touchEnd');
  await p.settled();
  check(await p.locator('[data-grip="hgt"]').getAttribute('aria-valuenow').then(Number) > g.hgt.now, `phone: a finger pulls the height (${g.hgt.now} -> ${await p.locator('[data-grip="hgt"]').getAttribute('aria-valuenow')}; was ${before})`);
  check(await p.evaluate(() => scrollY + (document.querySelector('.pstep')?.scrollTop ?? 0)) === scroll, 'phone: and the page stays where it is');
  check(!p.errors.length, `phone: no script errors (${p.errors.join('; ')})`);
  await p.context().close();
}

(async () => {
  const b = await chromium.launch({ args: ['--use-gl=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'] });
  const only = process.env.ONLY?.split(',');
  const runs = { sizeStep, parts, phone };
  for (const [name, run] of Object.entries(runs)) {
    if (only && !only.includes(name)) continue;
    await run(b).catch((e) => check(false, `${name} stopped: ${e.message.split('\n')[0]}`));
  }
  await b.close();
  console.log(fails ? `${fails} failed` : 'all passed');
  process.exit(fails ? 1 : 0);
})();
