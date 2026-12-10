const {chromium} = require('playwright');
const {spawn} = require('node:child_process');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const assert = require('node:assert/strict');

(async () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'qubix-browser-'));
  const backend = spawn(process.env.SA02_PYTHON || 'python', ['-m', 'uvicorn', 'backend.app.main:app', '--host', '127.0.0.1', '--port', '8123'],
    {env: {...process.env, SA02_DB: path.join(dir, 'demo.db'), SA02_DETECTION_INTERVAL: '0', ANTHROPIC_API_KEY: ''}, stdio: 'inherit'});
  const frontend = spawn(process.execPath, ['frontend/server.js'],
    {env: {...process.env, PORT: '3123', BACKEND_URL: 'http://127.0.0.1:8123'}, stdio: 'inherit'});
  let browser;
  try {
    for (let i = 0; i < 60; i++) {
      try { if ((await fetch('http://127.0.0.1:3123/api/health')).ok) break; } catch {}
      if (i === 59) throw new Error('Servers did not become ready');
      await new Promise(resolve => setTimeout(resolve, 500));
    }
    browser = await chromium.launch({executablePath: process.env.SA02_CHROMIUM, headless: true});
    const page = await browser.newPage({viewport: {width: 1440, height: 1000}});
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    await page.goto('http://127.0.0.1:3123/index.html');
    await page.locator('#connection-status').filter({hasText: 'Backend connected'}).waitFor();
    await page.locator('#tab-workflows').click();
    await page.locator('#reset-demo').click();
    await page.locator('#app-status').filter({hasText: 'Demo reset'}).waitFor();
    await page.locator('#simulate-event').click();
    await page.locator('#app-status').filter({hasText: 'Simulated silent failure'}).waitFor();
    await page.locator('#run-detection').click();
    await page.locator('[data-incident]').first().waitFor();
    await page.locator('[data-incident]').first().click();
    await page.locator('[data-action="approve"]').waitFor();
    await page.locator('[data-action="approve"]').click();
    await page.locator('#incident-detail').filter({hasText: 'refund_settled'}).waitFor();
    await page.locator('#tab-conversations').click();
    await page.locator('[data-chat="orders"]').click();
    await page.locator('#case-status').filter({hasText: 'resolved'}).waitFor();
    await page.locator('.bubble.bot').filter({hasText: 'No real money has moved'}).waitFor();
    await page.locator('#tab-workflows').click();
    await page.locator('#reset-demo').click();
    await page.locator('#incident-list').filter({hasText: 'No incidents'}).waitFor();
    await page.locator('#simulate-event').click();
    await page.locator('#app-status').filter({hasText: 'Simulated silent failure'}).waitFor();
    await page.locator('#run-detection').click();
    await page.locator('[data-incident]').first().waitFor();
    await page.locator('#tab-conversations').click();
    await page.locator('[data-chat="support"]').click();
    await page.locator('#case-status').filter({hasText: 'escalated'}).waitFor();
    await page.locator('#tab-insights').click();
    await page.locator('#metric-escalated').filter({hasText: '1'}).waitFor();
    await page.screenshot({path: 'prototype-desktop.png', fullPage: true});
    await page.setViewportSize({width: 390, height: 844});
    await page.locator('#tab-conversations').click();
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth + 1), false,
      'Mobile page should not overflow horizontally');
    await page.screenshot({path: 'prototype-mobile.png', fullPage: true});
    await page.goto('http://127.0.0.1:8123/prototype/');
    await page.locator('#connection-status').filter({hasText: 'Backend connected'}).waitFor();
    await page.goto('http://127.0.0.1:3123/index.html?key=invalid');
    await page.locator('#app-status').filter({hasText: '401'}).waitFor();
    assert.deepEqual(errors, []);
    console.log('Browser integration passed: real backend chat, approval, escalation, metrics, reset, invalid key, backend-origin assets, mobile layout.');
  } finally {
    if (browser) await browser.close();
    frontend.kill(); backend.kill();
  }
})().then(() => require('./saas.browser.cjs').runSaasBrowser())
  .catch(error => {console.error(error); process.exitCode = 1;});
