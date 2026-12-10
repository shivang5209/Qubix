const assert = require('node:assert/strict');
const {spawn} = require('node:child_process');
const {mkdtempSync, readFileSync} = require('node:fs');
const {tmpdir} = require('node:os');
const {join} = require('node:path');
const {chromium} = require('playwright');

async function runSaasBrowser() {
  const base = 'http://127.0.0.1:3124';
  const backendUrl = 'http://127.0.0.1:8124';
  const db = join(mkdtempSync(join(tmpdir(), 'qubix-saas-')), 'demo.db');
  const env = {
    ...process.env, APP_ENV: 'test', SA02_DB: db, SA02_STOREFRONT_DEMO_ENABLED: 'true',
    SA02_DEMO_KEY: 'browser-test-operator', SA02_STOREFRONT_ADMIN_KEY: 'browser-test-admin',
    SA02_GRACE_SECONDS: '2', SA02_DETECTION_INTERVAL: '1', ANTHROPIC_API_KEY: '',
    SA02_SECURE_COOKIES: 'false',
  };
  const backend = spawn(process.env.SA02_PYTHON || 'python',
    ['-m', 'uvicorn', 'backend.app.main:app', '--port', '8124'], {env, stdio: 'inherit'});
  const frontend = spawn(process.execPath, ['frontend/server.js'], {
    env: {...env, PORT: '3124', BACKEND_URL: backendUrl}, stdio: 'inherit',
  });
  let browser;
  try {
    for (let attempt = 0; attempt < 60; attempt++) {
      try { if ((await fetch(base + '/api/health')).ok) break; } catch {}
      if (attempt === 59) throw new Error('SaaS servers did not become ready');
      await new Promise(resolve => setTimeout(resolve, 250));
    }
    browser = await chromium.launch({headless: true, executablePath: process.env.SA02_CHROMIUM});
    const page = await browser.newPage({viewport: {width: 1440, height: 960}});
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    await page.goto(base);
    await page.getByRole('heading', {name: 'Resolve customer issues before they become support tickets.'}).waitFor();
    if (process.env.SA02_SCREENSHOT_DIR) {
      await page.screenshot({path: join(process.env.SA02_SCREENSHOT_DIR, 'saas-landing.png'), fullPage: true});
    }
    await page.getByRole('link', {name: 'Open dashboard'}).first().click();
    await page.getByLabel('Operator key').fill(env.SA02_DEMO_KEY);
    await page.getByRole('button', {name: 'Sign in', exact: true}).click();
    await page.getByRole('heading', {name: 'Overview', exact: true}).waitFor();

    const customer = await browser.newPage();
    await customer.goto(base + '/demo');
    await customer.getByRole('button', {name: 'Simulate checkout'}).click();
    await customer.locator('#checkout-state').getByText('Confirmed', {exact: true}).nth(1).waitFor();
    await new Promise(resolve => setTimeout(resolve, 2400));
    const normalIncidents = await page.request.get(base + '/saas-api/incidents');
    assert.deepEqual(await normalIncidents.json(), []);
    assert.equal((await customer.request.get(base + '/saas-api/workspace')).status(), 401);
    assert.equal((await customer.request.put(base + '/saas-api/storefront/scenario', {
      data: {scenario: 'order_write_skipped'},
    })).status(), 401);

    await page.getByRole('link', {name: 'Demo controls'}).click();
    await page.getByLabel('Scenario').selectOption('order_write_skipped');
    await page.getByRole('button', {name: 'Apply scenario'}).click();
    await page.getByRole('status').filter({hasText: 'Scenario saved'}).waitFor();
    await customer.getByRole('button', {name: 'Simulate checkout'}).click();
    await customer.locator('#checkout-state').getByText('Pending', {exact: true}).waitFor();
    await customer.reload();
    await customer.locator('#checkout-state').getByText('Pending', {exact: true}).waitFor();

    await page.getByRole('link', {name: 'Incidents', exact: true}).click();
    await page.getByRole('link', {name: 'Payment confirmed, merchant order missing'}).click();
    await page.getByRole('heading', {name: 'Evidence'}).waitFor();
    await page.getByRole('link', {name: 'Investigation', exact: true}).click();
    await page.getByText('Rules-based assessment').waitFor();
    await page.getByRole('link', {name: 'Timeline', exact: true}).click();
    await page.getByRole('heading', {name: 'Incident timeline'}).waitFor();
    await page.getByRole('button', {name: 'Review mock recovery'}).click();
    await page.getByRole('dialog').getByText('Simulation · No real money will move.').waitFor();
    await page.getByRole('button', {name: 'Approve mock refund'}).click();
    await page.locator('.chip').getByText('Mock recovery verified', {exact: true}).waitFor();
    await customer.getByRole('button', {name: 'Send question'}).click();
    await customer.getByRole('log').getByText('A mock refund was recorded. No money moved.').waitFor();
    await page.getByRole('link', {name: 'Integrations', exact: true}).click();
    await page.getByText('Not configured', {exact: true}).waitFor();
    assert.equal((await customer.request.get(base + '/saas-api/analytics')).status(), 401);
    await page.getByRole('link', {name: 'Analytics', exact: true}).click();
    await page.getByRole('heading', {name: 'Daily activity', exact: true}).waitFor();
    const today = await page.getByLabel('End date (UTC)').inputValue();
    await page.getByLabel('Start date (UTC)').fill(today);
    await page.getByRole('button', {name: 'Apply dates'}).click();
    await page.getByRole('heading', {name: 'Daily activity', exact: true}).waitFor();
    await page.locator('.q-analytics-table tbody tr').waitFor();
    assert.equal(await page.locator('.q-analytics-table tbody tr').count(), 1);
    const pendingDownload = page.waitForEvent('download');
    await page.getByRole('button', {name: 'Download CSV'}).click();
    const download = await pendingDownload;
    const lines = readFileSync(await download.path(), 'utf8').trim().split(/\r?\n/);
    const values = lines[1].split(',');
    const dailyCells = await page.locator('.q-analytics-table tbody td').allTextContents();
    assert.deepEqual(values.slice(0, 3), ['total', today, today]);
    assert.deepEqual(values.slice(3, 8), dailyCells.slice(0, 5).map(text => text.trim()));
    assert.equal(values[7], '1');

    await page.getByRole('link', {name: 'Overview', exact: true}).click();
    await page.getByRole('heading', {name: 'Recent incidents'}).waitFor();
    if (process.env.SA02_SCREENSHOT_DIR) {
      await page.screenshot({path: join(process.env.SA02_SCREENSHOT_DIR, 'saas-dashboard.png'), fullPage: true});
    }
    for (const width of [1024, 390, 360]) {
      await page.setViewportSize({width, height: 844});
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth + 1), false);
    }
    await page.getByText('Workspace menu', {exact: true}).click();
    await page.getByRole('link', {name: 'Back to website', exact: true}).click();
    await page.getByRole('heading', {name: 'How it works'}).waitFor();
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth + 1), false);
    assert.deepEqual(errors, []);
    console.log('SaaS browser checks passed: operator access, normal and skipped checkout, recovery, support and responsive navigation.');
  } finally {
    if (browser) await browser.close();
    frontend.kill();
    backend.kill();
  }
}

module.exports = {runSaasBrowser};
if (require.main === module) runSaasBrowser().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
