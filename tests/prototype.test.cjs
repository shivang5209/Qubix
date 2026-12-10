const {test} = require('node:test');
const assert = require('node:assert/strict');
const http = require('node:http');
const {createServer} = require('../frontend/server.js');

test('frontend serves UI assets, proxies real HTTP, and reports offline backend', async t => {
  const upstream = http.createServer((req, res) => {
    assert.equal(req.url, '/support/query?demo=1');
    assert.equal(req.headers['x-api-key'], 'test-key');
    let body = '';
    req.on('data', data => {body += data;});
    req.on('end', () => {
      assert.equal(JSON.parse(body).message, 'help');
      res.writeHead(202, {'Content-Type': 'application/json'});
      res.end(JSON.stringify({reply: 'proxied response'}));
    });
  });
  await new Promise(resolve => upstream.listen(0, '127.0.0.1', resolve));
  const server = createServer({backend: 'http://127.0.0.1:' + upstream.address().port});
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  t.after(() => {server.closeAllConnections(); server.close(); upstream.closeAllConnections(); upstream.close();});
  const base = 'http://127.0.0.1:' + server.address().port;
  assert.match(await (await fetch(base)).text(), /Proactive customer support/);
  assert.match(await (await fetch(base + '/index.html')).text(), /id="chat-form"/);
  assert.match(await (await fetch(base + '/dashboard/incidents/inc_123')).text(), /saas\.js/);
  assert.equal((await fetch(base + '/dashboard/settings')).status, 404);
  assert.equal((await fetch(base + '/saas-api/workspace')).status, 401);
  assert.equal((await fetch(base + '/server.js')).status, 404);
  assert.equal((await fetch(base + '/.env')).status, 404);
  const response = await fetch(base + '/api/support/query?demo=1', {
    method: 'POST', headers: {'X-API-Key': 'test-key', 'Content-Type': 'application/json'},
    body: JSON.stringify({message: 'help'})});
  assert.equal(response.status, 202);
  assert.equal((await response.json()).reply, 'proxied response');
  await new Promise(resolve => {upstream.closeAllConnections(); upstream.close(resolve);});
  const unavailable = await fetch(base + '/api/health');
  assert.equal(unavailable.status, 502);
  assert.match((await unavailable.json()).detail, /Backend unavailable/);
});
