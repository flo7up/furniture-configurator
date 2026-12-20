// Walks a first visit where the design chat is not there (the public demo without an access code) in a real
// browser, on a desktop and on a phone: the gallery of pieces is the start, the steps lead through the piece,
// the way on stays in view, and the dense "all options" panel only opens when asked for.
// Run it against a local server with the web app built:
//   uv run fc serve
//   node scripts/check_first_visit.js [http://127.0.0.1:8000]
// Needs Playwright with Chromium (npx playwright install chromium); it is not a dependency of the web app.
// The chat is reported as locked whatever the server says, so no access code has to be set up.
const { chromium } = require('playwright');
const BASE = process.argv[2] || 'http://127.0.0.1:8000';
let fails = 0;
const check = (ok, what) => { console.log((ok ? 'PASS ' : 'FAIL ') + what); if (!ok) fails++; };
(async () => {
  const b = await chromium.launch({ args: ["--use-gl=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"] });
  for (const [kind, width, height] of [['desktop', 1440, 900], ['phone', 390, 844]]) {
    const phone = kind === 'phone';
    const ctx = await b.newContext({ viewport: { width, height }, hasTouch: phone, isMobile: phone });
    const p = await ctx.newPage();
    const errors = [];
    p.on('pageerror', e => errors.push(e.message));
    await p.route('**/api/assistant', async (route) => {
      const r = await route.fetch(); const j = await r.json();
      await route.fulfill({ json: { ...j, available: false, locked: true, reason: 'The chat is private in this demo.', access_help: 'https://example.com/ask' } });
    });
    const press = (l) => (phone ? l.tap() : l.click());
    const seen = () => p.evaluate(() => {
      const inView = (el) => { if (!el) return false; const r = el.getBoundingClientRect(); return r.width > 0 && r.top >= 0 && r.bottom <= innerHeight; };
      return {
        gallery: document.querySelectorAll('.gallery-card').length,
        details: !!document.querySelector('.main.with-details'),
        composer: inView(document.querySelector('.composer')),
        code: inView(document.querySelector('a[href^="/access"]')),
        step: document.querySelector('.rail li.active .rail-name')?.textContent,
        cards: document.querySelectorAll('.pstep .choice').length,
        next: inView(document.querySelector('.pstep-foot .btn.primary')),
        hide: [...document.querySelectorAll('.pstep-more .link')].map(e => e.textContent).join(','),
        canvas: inView(document.querySelector('.stage canvas')),
      };
    });
    // a visit before this change left "details open" behind: it must not cover a first visit
    await p.addInitScript(() => { if (!sessionStorage.getItem('seeded')) { localStorage.setItem('fc.details.v1', '1'); sessionStorage.setItem('seeded', '1'); } });
    await p.goto(BASE + '/');
    await p.waitForSelector('.gallery-card', { timeout: 15000 }).catch(() => {});
    await p.waitForTimeout(800);
    let s = await seen();
    check(s.gallery >= 5, `${kind}: a first visit opens with the gallery of pieces (${s.gallery} cards)`);
    check(!s.details, `${kind}: the options panel is not open`);
    check(!s.composer, `${kind}: no dead message box`);
    check(s.code, `${kind}: the way to enter an access code is in view`);

    await press(p.locator('.gallery-card', { hasText: 'Cabinet' }));
    await p.waitForSelector('.pstep .choice', { timeout: 20000 });
    await p.waitForTimeout(1500);
    s = await seen();
    check(s.step === 'Piece' && s.cards >= 2, `${kind}: picking a piece opens its first step (${s.step}, ${s.cards} cards)`);
    check(s.next, `${kind}: "Next" is in view without scrolling`);
    check(s.canvas, `${kind}: the piece is in view in 3D`);
    check(!s.details, `${kind}: still no options panel`);
    check(!/Hide/.test(s.hide), `${kind}: the steps cannot be hidden where there is no chat (${s.hide})`);

    await press(p.locator('.pstep-foot .btn.primary'));
    await p.waitForFunction(() => document.querySelector('.rail li.active .rail-name')?.textContent === 'Size', null, { timeout: 10000 }).catch(() => {});
    await p.waitForSelector('.pstep .choice', { timeout: 20000 });
    await p.waitForTimeout(1200);
    s = await seen();
    check(s.step === 'Size' && s.next, `${kind}: Next leads to Size, and its own Next is in view (${s.step})`);

    await press(p.locator('.rail-chat'));
    await p.waitForTimeout(500);
    s = await seen();
    check(s.code && !s.composer, `${kind}: the chat view says how to get in instead of a locked box`);
    await press(p.locator('button', { hasText: 'Back to the steps' }));
    await p.waitForSelector('.pstep .choice', { timeout: 20000 });
    s = await seen();
    check(s.step === 'Size', `${kind}: and leads back to the step (${s.step})`);

    await p.reload();
    await p.waitForSelector('.pstep .choice', { timeout: 20000 });
    s = await seen();
    check(s.step === 'Size' && s.gallery === 0, `${kind}: a reload keeps the piece and the step (${s.step})`);
    check(errors.length === 0, `${kind}: no page errors ${errors.join(' | ')}`);
    await ctx.close();
  }
  await b.close();
  console.log(fails ? `${fails} FAILED` : 'all passed');
  process.exit(fails ? 1 : 0);
})();
