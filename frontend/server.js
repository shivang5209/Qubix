const http = require('node:http');
const fs = require('node:fs');
const path = require('node:path');

function createServer({backend = process.env.BACKEND_URL || 'http://127.0.0.1:8000'} = {}) {
  const target = new URL(backend);
  if (target.protocol !== 'http:') throw new Error('BACKEND_URL must be a local HTTP backend URL');
  const publicFiles = {'/': 'index.html', '/index.html': 'index.html',
    '/styles.css': 'styles.css', '/app.js': 'app.js'};
  const mime = {'.html': 'text/html; charset=utf-8', '.css': 'text/css; charset=utf-8',
    '.js': 'text/javascript; charset=utf-8'};
  return http.createServer((request, response) => {
    let url;
    try { url = new URL(request.url, 'http://localhost'); }
    catch { response.writeHead(400).end('Bad request'); return; }
    if (url.pathname.startsWith('/api/')) {
      const upstream = http.request({
        hostname: target.hostname, port: target.port || 80,
        path: url.pathname.slice(4) + url.search, method: request.method,
        headers: {...request.headers, host: target.host}, timeout: 15000
      }, incoming => {
        response.writeHead(incoming.statusCode, incoming.headers);
        incoming.pipe(response);
        incoming.on('error', () => response.destroy());
      });
      upstream.on('timeout', () => upstream.destroy(new Error('Backend timeout')));
      upstream.on('error', () => {
        if (!response.headersSent) response.writeHead(502, {'Content-Type': 'application/json'})
          .end(JSON.stringify({detail: 'Backend unavailable. Start FastAPI on port 8000 and retry.'}));
        else response.destroy();
      });
      request.on('aborted', () => upstream.destroy());
      request.pipe(upstream);
      return;
    }
    const file = publicFiles[url.pathname];
    if (!file) { response.writeHead(404).end('Not found'); return; }
    fs.readFile(path.join(__dirname, file), (error, content) => {
      if (error) { response.writeHead(404).end('Not found'); return; }
      response.writeHead(200, {'Content-Type': mime[path.extname(file)], 'Cache-Control': 'no-cache'});
      response.end(content);
    });
  });
}
if (require.main === module) {
  const port = Number(process.env.PORT) || 3000;
  createServer().listen(port, '127.0.0.1', () => console.log('Qubix at http://127.0.0.1:' + port));
}
module.exports = {createServer};
