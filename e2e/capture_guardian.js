// Capture the picture of Guardian's panel in the web interface: Fig. 2 of the manuscript
// (paper/bmc_bioinformatics/figures/Fig2.png).
//
// TARGET IT AT THE BUILD THE PAPER DESCRIBES, not at whatever is deployed. On
// 2026-08-05 the live beta was several commits behind: it still returned no
// confidence interval, no Cohen's d and no mean difference, and printed
// "Equal Variance: Violated" above p = 0.7906 -- so a capture from the live
// site reproduced the very defects the figure was being re-shot to remove.
// BASE therefore defaults to a LOCAL dev server.
//
// Usage:
//   local  (default):  cd e2e && node capture_guardian.js
//   live beta:         cd e2e && SFS_BASE=https://stickforstats.com \
//                        SFS_USER=beta SFS_BETA_PW='...' node capture_guardian.js
//
// Env:
//   SFS_BASE      base URL            (default http://localhost:3000)
//   SFS_USER      basic-auth user     (default 'beta'; ignored when no password)
//   SFS_BETA_PW   basic-auth password (omit entirely for a local server)
//   OUT_DIR       where to write the PNGs (default: paper/bmc_bioinformatics/figures)
//   PW_EXECUTABLE path of a Chromium or Chrome binary to drive instead
//   PW_CHANNEL    browser channel, e.g. 'chrome', to drive an already-installed
//                 Chrome instead of Playwright's bundled Chromium. Without it
//                 you need `npx playwright install chromium` first.
const { chromium } = require('playwright');
const BASE = process.env.SFS_BASE || 'http://localhost:3000';
const PW = process.env.SFS_BETA_PW;
const USER = process.env.SFS_USER || 'beta';
const OUT = process.env.OUT_DIR || require('path').join(__dirname, '..', 'paper', 'bmc_bioinformatics', 'figures');

(async () => {
  const browser = await chromium.launch(
    process.env.PW_EXECUTABLE ? { executablePath: process.env.PW_EXECUTABLE }
      : process.env.PW_CHANNEL ? { channel: process.env.PW_CHANNEL } : {}
  );
  const ctx = await browser.newContext({
    // Only send credentials when a password is supplied; a local dev server has
    // no basic-auth gate and an unsolicited Authorization header is noise.
    ...(PW ? { httpCredentials: { username: USER, password: PW } } : {}),
    ignoreHTTPSErrors: true,
    viewport: { width: 1280, height: 1600 },
    deviceScaleFactor: 2, // high-res for print
  });
  const page = await ctx.newPage();
  const errs = [];
  page.on('console', (m) => { if (m.type() === 'error') errs.push(m.text().slice(0, 160)); });

  console.log('BASE:', BASE, PW ? `(auth as ${USER})` : '(no auth)');
  await page.goto(BASE + '/modules/t-test-real', { waitUntil: 'domcontentloaded', timeout: 60000 });
  // The module is lazy-loaded; a fixed sleep raced it on a cold dev server and
  // left the page showing "Loading Real T-Test with Backend...". Wait for the
  // control that proves the chunk mounted.
  try { await page.getByRole('button', { name: /Calculate/i }).first().waitFor({ timeout: 60000 }); }
  catch (e) { console.log('module did not mount:', e.message.slice(0, 110)); }
  await page.waitForTimeout(1500);

  // Dismiss the "Welcome to StickForStats!" onboarding modal that overlays the controls.
  try { await page.getByRole('button', { name: /^Skip$/i }).click({ timeout: 8000 }); console.log('dismissed welcome modal'); }
  catch (e) { console.log('no welcome modal:', e.message.slice(0, 80)); }
  await page.waitForTimeout(1200);

  // Enter clearly right-skewed (non-normal) data so Guardian flags a normality violation
  // and recommends a nonparametric alternative (the full assumption -> cascade story).
  const s1 = '2, 2, 3, 3, 3, 4, 4, 5, 6, 9, 14, 22, 48, 95';
  const s2 = '3, 3, 4, 4, 4, 5, 5, 6, 8, 12, 19, 30, 60, 110';
  try {
    await page.getByLabel(/Sample 1/i).fill(s1);
    await page.getByLabel(/Sample 2/i).fill(s2);
    console.log('filled custom skewed data via labels');
  } catch (e) {
    console.log('label fill failed, trying textareas:', e.message.slice(0, 80));
    const tas = page.locator('textarea');
    try { await tas.nth(0).fill(s1); await tas.nth(1).fill(s2); console.log('filled via textareas'); }
    catch (e2) { console.log('textarea fill failed, falling back to Load Example:', e2.message.slice(0, 80));
      try { await page.getByRole('button', { name: /Load Example/i }).click({ timeout: 8000 }); } catch (e3) {} }
  }
  await page.waitForTimeout(1000);

  try { await page.getByRole('button', { name: /Calculate/i }).first().click({ timeout: 12000 }); }
  catch (e) { console.log('Calculate err:', e.message.slice(0, 110)); }

  // Guardian's panel, once the answer is there: it shows the status of the answer. (Until version 1.3.0 the page
  // showed checks of its own under the heading "Assumption Checks".)
  const panel = page.getByTestId('guardians-answer');
  try { await page.getByTestId('guardian-status').waitFor({ timeout: 35000 }); }
  catch (e) { console.log('Guardian wait err:', e.message.slice(0, 110)); }
  await page.waitForTimeout(2500);

  const shown = (await panel.count()) ? (await panel.innerText()).replace(/\s+/g, ' ') : '';
  // What the picture shows, as text, beside the picture: a test of the backend holds the caption of the figure to it.
  const page_says = (await page.locator('body').innerText()).split('\n').map((line) => line.trim()).filter(Boolean).join('\n');
  require('fs').writeFileSync(OUT + '/Fig2_what_the_page_says.txt', page_says + '\n');
  console.log('REPORT_PRESENT:', shown !== '');
  console.log('REPORT_TEXT:', shown ? shown.slice(0, 600) : '(not found)');

  await page.screenshot({ path: OUT + '/_guardian_fullpage.png', fullPage: true });
  // Clean clip: from the "T-Test Analysis" title down through the last line of the result (the effect size),
  // so the figure shows the request, Guardian's panel and the result of the test in one frame.
  try {
    const top = await page.getByText(/T-Test Analysis/i).first().boundingBox();
    // The value of the effect size stands under its label: the clip ends one line below the label.
    const lastLabel = await page.getByText(/Effect Size \(Cohen's d\)/).first().boundingBox().catch(() => null);
    let bottom = lastLabel ? { ...lastLabel, height: lastLabel.height + 64 } : null;
    if (!bottom) { console.log('THE RESULT WAS NOT FOUND: the clip ends at the panel'); bottom = await panel.boundingBox(); }
    const x = 36, width = 1208;
    const y = Math.max(0, top.y - 16);
    const height = (bottom.y + bottom.height + 18) - y;
    await page.screenshot({ path: OUT + '/Fig2.png', clip: { x, y, width, height } });
    console.log('SAVED Fig2.png  clip h=', Math.round(height));
  } catch (e) { console.log('clip screenshot err:', e.message.slice(0, 140)); }

  if (errs.length) { console.log('console errors:'); [...new Set(errs)].slice(0, 6).forEach((e) => console.log('  -', e)); }
  await browser.close();
})();
