// Hosted mode: the frontend is served from another site (as on Firebase Hosting) and talks to the
// local Qubix server cross-site, with tokens in headers. Simulates Firebase with a static server
// that follows firebase.json (only saas.* files, every other route -> saas.html).
const assert = require('node:assert/strict');
const http = require('node:http');
const fs = require('node:fs');
const {spawn} = require('node:child_process');
const {mkdtempSync} = require('node:fs');
const {tmpdir} = require('node:os');
const {join} = require('node:path');
const {chromium} = require('playwright');

async function runHostedBrowser() {
  const site = 'http://qubix-demo.test:4171';          // stands in for https://<project>.web.app
  const server = 'http://127.0.0.1:3171';              // the laptop's Qubix server (via tunnel in real use)
  const env = {
    ...process.env, APP_ENV: 'test', SA02_DB: join(mkdtempSync(join(tmpdir(), 'qubix-hosted-')), 'demo.db'),
    SA02_STOREFRONT_DEMO_ENABLED: 'true', SA02_DEMO_KEY: 'hosted-operator', SA02_STOREFRONT_ADMIN_KEY: 'hosted-admin',
    SA02_GRACE_SECONDS: '2', SA02_DETECTION_INTERVAL: '1', SA02_SKIP_DOTENV: '1', SA02_LLM_PROVIDER: 'none',
    SA02_ALLOWED_ORIGINS: site,
  };
  const backend = spawn(process.env.SA02_PYTHON || 'python', ['-m', 'uvicorn', 'backend.app.main:app', '--port', '8171'], {env, stdio: 'ignore'});
  const frontend = spawn(process.execPath, ['frontend/server.js'], {env: {...env, PORT: '3171', BACKEND_URL: 'http://127.0.0.1:8171'}, stdio: 'ignore'});
  const firebase = JSON.parse(fs.readFileSync('firebase.json', 'utf8')).hosting;
  const hosting = http.createServer((req, res) => {
    const name = new URL(req.url, site).pathname.slice(1);
    const file = ['saas.js', 'saas.css'].includes(name) ? name : 'saas.html';
    assert.equal(firebase.rewrites[0].destination, '/saas.html');
    res.writeHead(200, {'Content-Type': file.endsWith('.js') ? 'text/javascript' : file.endsWith('.css') ? 'text/css' : 'text/html'});
    res.end(fs.readFileSync(join('frontend', file)));
  }).listen(4171, '127.0.0.1');
  let browser;
  try {
    for (let i = 0; i < 80; i++) {
      try { if ((await fetch(server + '/api/health')).ok) break; } catch {}
      if (i === 79) throw new Error('servers did not start');
      await new Promise(r => setTimeout(r, 250));
    }
    // A site that is not allowlisted gets no cross-site access.
    const denied = await fetch(server + '/saas-api/session', {method: 'OPTIONS', headers: {Origin: 'https://evil.example'}});
    assert.equal(denied.status, 403);

    browser = await chromium.launch({headless: true, args: ['--host-resolver-rules=MAP qubix-demo.test 127.0.0.1']});
    const context = await browser.newContext({viewport: {width: 1440, height: 960}});
    const page = await context.newPage();
    const errors = [];
    page.on('pageerror', e => errors.push(e.message));

    await page.goto(site + '/dashboard');
    await page.getByRole('heading', {name: 'Connect to a Qubix server'}).waitFor();

    await page.goto(site + '/dashboard?server=' + encodeURIComponent(server));
    await page.getByLabel('Operator key').fill('hosted-operator');
    await page.getByRole('button', {name: 'Sign in', exact: true}).click();
    await page.getByRole('heading', {name: 'Overview', exact: true}).waitFor();
    assert.equal(new URL(page.url()).search, '');      // server param is stored, then removed from the URL

    const customer = await context.newPage();
    await customer.goto(site + '/demo');                // same browser profile: server remembered
    await page.getByRole('link', {name: 'Demo controls'}).click();
    await page.getByLabel('Scenario').selectOption('order_write_skipped');
    await page.getByRole('button', {name: 'Apply scenario'}).click();
    await page.getByRole('status').filter({hasText: 'Scenario saved'}).waitFor();
    await customer.getByRole('button', {name: 'Simulate checkout'}).click();
    await customer.locator('#checkout-state').getByText('Pending', {exact: true}).waitFor();
    await customer.reload();                            // checkout survives a reload via the stored token
    await customer.locator('#checkout-state').getByText('Pending', {exact: true}).waitFor();

    await page.getByRole('link', {name: 'Incidents', exact: true}).click();
    await page.getByRole('link', {name: 'Payment confirmed, merchant order missing'}).click();
    await page.getByRole('button', {name: 'Review mock recovery'}).click();
    await page.getByRole('button', {name: 'Approve mock refund'}).click();
    await page.locator('.chip').getByText('Mock recovery verified', {exact: true}).waitFor();
    await customer.getByRole('button', {name: 'Send question'}).click();
    await customer.getByRole('log').getByText('A mock refund was recorded. No money moved.').waitFor();

    await page.getByRole('link', {name: 'Automations', exact: true}).click();
    await page.locator('.wf-node').first().waitFor();
    await page.getByRole('button', {name: '▶ Replay last run'}).click();
    await page.locator('.wf-node.done[data-node="outcome"]').waitFor({timeout: 15000});
    if (process.env.SA02_SCREENSHOT_DIR) await page.screenshot({path: join(process.env.SA02_SCREENSHOT_DIR, 'hosted-automations.png')});

    await page.getByRole('button', {name: 'Sign out'}).click();
    await page.getByLabel('Operator key').waitFor();
    assert.deepEqual(errors, []);
    console.log('Hosted-mode checks passed: connect screen, cross-site sign-in, storefront, recovery, support, automations replay, sign-out, origin allowlist.');
  } finally {
    if (browser) await browser.close();
    hosting.close(); frontend.kill(); backend.kill();
  }
}

module.exports = {runHostedBrowser};
if (require.main === module) runHostedBrowser().catch(error => { console.error(error); process.exitCode = 1; });
