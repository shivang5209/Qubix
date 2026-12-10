// Runs Qubix on this laptop and shares it through a free Cloudflare Tunnel, for the
// Firebase-hosted frontend (https://<project>.web.app) to use. Ctrl+C stops everything.
// Usage: node scripts/public-qubix.js   (start-qubix-public.bat does this for you)
const {spawn, spawnSync} = require('node:child_process');
const {randomBytes} = require('node:crypto');
const fs = require('node:fs');
const path = require('node:path');

const root = path.resolve(__dirname, '..');
const win = process.platform === 'win32';
const python = [path.join(root, '.venv', win ? 'Scripts/python.exe' : 'bin/python')].find(fs.existsSync) || (win ? 'python' : 'python3');
let project = process.env.FIREBASE_PROJECT;
try { project ||= JSON.parse(fs.readFileSync(path.join(root, '.firebaserc'), 'utf8')).projects.default; } catch {}
if (!project) {
  console.error('No Firebase project set. Run deploy-firebase.bat once first (it writes .firebaserc).');
  process.exit(1);
}
if (spawnSync('cloudflared', ['--version'], {shell: win}).status !== 0) {
  console.error('cloudflared is not installed. Install it once with:\n  winget install --id Cloudflare.cloudflared\nthen open a new window and run this again.');
  process.exit(1);
}

// Fresh keys every run: a public link must never use the well-known demo key.
const operatorKey = randomBytes(9).toString('base64url');
const env = {
  ...process.env, APP_ENV: 'demo', SA02_STOREFRONT_DEMO_ENABLED: 'true',
  SA02_DEMO_KEY: operatorKey, SA02_STOREFRONT_ADMIN_KEY: randomBytes(18).toString('base64url'),
  SA02_ALLOWED_ORIGINS: `https://${project}.web.app,https://${project}.firebaseapp.com`,
};
const children = [];
const run = (cmd, args, opts = {}) => {
  const child = spawn(cmd, args, {cwd: root, env, ...opts});
  children.push(child);
  return child;
};
const stop = () => { for (const c of children) { try { c.kill(); } catch {} } process.exit(0); };
process.on('SIGINT', stop); process.on('SIGTERM', stop);

run(python, ['-m', 'uvicorn', 'backend.app.main:app', '--host', '127.0.0.1', '--port', '8000'], {stdio: 'inherit'});
run(process.execPath, [path.join('frontend', 'server.js')], {stdio: 'inherit'});
const tunnel = run('cloudflared', ['tunnel', '--no-autoupdate', '--url', 'http://127.0.0.1:3000'], {shell: win});
let shown = false;
const watch = chunk => {
  const match = /https:\/\/[a-z0-9-]+\.trycloudflare\.com/.exec(chunk.toString());
  if (!match || shown) return;
  shown = true;
  const link = `https://${project}.web.app/dashboard?server=${encodeURIComponent(match[0])}`;
  console.log(`\n================ Qubix is live ================\n`);
  console.log(`  Share this link:   ${link}`);
  console.log(`  Customer demo:     https://${project}.web.app/demo?server=${encodeURIComponent(match[0])}`);
  console.log(`  Operator key:      ${operatorKey}   (new every run; give it only to people who should sign in)`);
  console.log(`\n  Keep this window open. Press Ctrl+C to stop sharing.\n`);
  console.log(`===============================================\n`);
};
tunnel.stdout.on('data', watch);
tunnel.stderr.on('data', watch);
tunnel.on('exit', code => { if (!shown) console.error(`cloudflared stopped (exit ${code}). Check your internet connection.`); });
