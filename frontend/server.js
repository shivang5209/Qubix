const http = require('node:http');
const fs = require('node:fs');
const path = require('node:path');
const {randomBytes, timingSafeEqual} = require('node:crypto');

function createServer({
  backend = process.env.BACKEND_URL || 'http://127.0.0.1:8000',
  operatorKey = process.env.SA02_DEMO_KEY,
  adminKey = process.env.SA02_STOREFRONT_ADMIN_KEY,
  secureCookies = process.env.SA02_SECURE_COOKIES === 'true',
  // Pages hosted elsewhere (e.g. https://<project>.web.app) that may call this server. Comma-separated origins.
  allowedOrigins = (process.env.SA02_ALLOWED_ORIGINS || '').split(',').map(o => o.trim().replace(/\/$/, '')).filter(Boolean),
} = {}) {
  const target = new URL(backend);
  if (target.protocol !== 'http:') throw new Error('BACKEND_URL must be a local HTTP backend URL');
  const publicFiles = new Map(Object.entries({
    '/index.html': 'index.html',
    '/styles.css': 'styles.css', '/app.js': 'app.js',
    '/saas.css': 'saas.css', '/saas.js': 'saas.js',
    '/favicon.svg': 'favicon.svg', '/favicon.ico': 'favicon.ico', '/favicon-32.png': 'favicon-32.png',
    '/apple-touch-icon.png': 'apple-touch-icon.png', '/icon-512.png': 'icon-512.png',
    '/downloads/qubix-sdk-0.1.0.tgz': 'downloads/qubix-sdk-0.1.0.tgz',
    '/downloads/qubix-sdk-0.1.0.zip': 'downloads/qubix-sdk-0.1.0.zip',
  }));
  const appRoute = /^\/(?:demo\/?|dashboard(?:\/(?:automations|integrations|analytics|demo|incidents(?:\/[a-zA-Z0-9_-]+)?))?\/?)?$/;
  const mime = {'.html': 'text/html; charset=utf-8', '.css': 'text/css; charset=utf-8',
    '.js': 'text/javascript; charset=utf-8', '.tgz': 'application/gzip', '.zip': 'application/zip',
    '.svg': 'image/svg+xml', '.ico': 'image/x-icon', '.png': 'image/png'};
  const sessions = new Map();
  const sessionLife = 4 * 60 * 60 * 1000;
  const sessionCookie = 'qubix_operator=';
  const checkoutCookie = 'qubix_checkout=';
  const cookieFlags = '; Path=/; HttpOnly; SameSite=Strict' + (secureCookies ? '; Secure' : '');
  const allowedOperatorReads = /^(?:\/workspace|\/workflow|\/analytics(?:\/export\.csv)?|\/incidents(?:\/[a-zA-Z0-9_-]+)?)$/;
  const allowedOperatorWrites = /^\/incidents\/[a-zA-Z0-9_-]+\/(?:approve|escalate)$/;
  const customerCheckout = /^\/storefront\/checkouts\/[a-zA-Z0-9_-]+$/;
  function json(response, status, payload, headers = {}) {
    response.writeHead(status, {'Content-Type': 'application/json', 'Cache-Control': 'no-store', ...response.cors, ...headers});
    response.end(JSON.stringify(payload));
  }

  return http.createServer(async (request, response) => {
    let url;
    try { url = new URL(request.url, 'http://localhost'); }
    catch { response.writeHead(400).end('Bad request'); return; }
    // Cross-site calls from an allowed hosted page carry tokens in headers (browsers drop cross-site cookies).
    const origin = request.headers.origin;
    const crossSite = Boolean(origin) && allowedOrigins.includes(origin);
    const cors = crossSite ? {
      'Access-Control-Allow-Origin': origin, 'Vary': 'Origin',
      'Access-Control-Allow-Headers': 'Content-Type, X-Qubix-Session, X-Qubix-Checkout',
      'Access-Control-Allow-Methods': 'GET, POST, PUT, DELETE', 'Access-Control-Max-Age': '600',
    } : {};
    response.cors = cors;
    if (request.method === 'OPTIONS' && url.pathname.startsWith('/saas-api/')) {
      response.writeHead(crossSite ? 204 : 403, cors).end();
      return;
    }
    const cookies = (request.headers.cookie || '').split(';').map(part => part.trim());
    const cookie = name => cookies.find(part => part.startsWith(name))?.slice(name.length);
    const header = name => (crossSite && typeof request.headers[name] === 'string') ? request.headers[name] : undefined;
    const currentToken = header('x-qubix-session') || cookie(sessionCookie);
    const checkout = /^(checkout_[a-f\d]{32})\.([a-zA-Z0-9_-]{40,50})$/.exec(header('x-qubix-checkout') || cookie(checkoutCookie) || '');
    const authenticated = (sessions.get(currentToken) || 0) > Date.now();
    const method = request.method;
    if (url.pathname === '/saas-api/customer-session' && method === 'GET') {
      return json(response, 200, {checkoutId: checkout?.[1] || null});
    }
    if (url.pathname === '/saas-api/session') {
      if (method === 'DELETE') {
        sessions.delete(currentToken);
        return json(response, 200, {signedIn: false}, {'Set-Cookie': sessionCookie + cookieFlags + '; Max-Age=0'});
      }
      if (method === 'GET') return json(response, 200, {signedIn: authenticated, demoAdmin: authenticated && Boolean(adminKey)});
      if (method !== 'POST') return json(response, 405, {detail: 'Method not allowed.'});
      if (!operatorKey) return json(response, 503, {detail: 'Configure SA02_DEMO_KEY on the frontend and backend servers.'});
      if (!request.headers['content-type']?.startsWith('application/json')) {
        return json(response, 415, {detail: 'Expected a JSON request.'});
      }
      try {
        let body = '';
        for await (const chunk of request) {
          body += chunk.toString();
          if (body.length > 4096) return json(response, 413, {detail: 'Request too large.'});
        }
        const {key} = JSON.parse(body);
        if (typeof key !== 'string') return json(response, 400, {detail: 'Enter an operator key.'});
        const supplied = Buffer.from(key);
        const expected = Buffer.from(operatorKey);
        if (supplied.length !== expected.length || !timingSafeEqual(supplied, expected)) {
          return json(response, 401, {detail: 'The operator key did not match.'});
        }
        for (const [token, expiry] of sessions) if (expiry <= Date.now()) sessions.delete(token);
        sessions.delete(currentToken);
        const token = randomBytes(32).toString('base64url');
        sessions.set(token, Date.now() + sessionLife);
        return json(response, 200, {signedIn: true, ...(crossSite ? {token} : {})},
          {'Set-Cookie': sessionCookie + token + cookieFlags + '; Max-Age=' + sessionLife / 1000});
      } catch {
        return json(response, 400, {detail: 'Could not read the sign-in request.'});
      }
    }
    const managed = url.pathname.startsWith('/saas-api/');
    if (managed || url.pathname.startsWith('/api/')) {
      const route = url.pathname.slice(managed ? 9 : 4);
      const headers = {...request.headers, host: target.host};
      delete headers.cookie;
      if (managed) {
        const admin = (method === 'PUT' && route === '/storefront/scenario')
          || (method === 'POST' && route === '/storefront/reconcile');
        const operator = admin || (method === 'GET' && allowedOperatorReads.test(route))
          || (method === 'POST' && allowedOperatorWrites.test(route));
        const customer = (method === 'GET' && (route === '/storefront/product' || customerCheckout.test(route)))
          || (method === 'POST' && (route === '/storefront/checkouts'
            || (route.endsWith('/support') && customerCheckout.test(route.slice(0, -8)))));
        if (!operator && !customer) return json(response, 404, {detail: 'API route not found.'});
        if (operator && !authenticated) return json(response, 401, {detail: 'Sign in to the operator workspace.'});
        if (admin && !adminKey) return json(response, 403, {detail: 'Demo administration is not configured.'});
        delete headers['x-api-key'];
        delete headers['x-demo-admin-key'];
        delete headers.authorization;
        if (operator) headers['x-api-key'] = operatorKey;
        if (admin) headers['x-demo-admin-key'] = adminKey;
        const checkoutRoute = '/storefront/checkouts/' + checkout?.[1];
        if (checkout && (route === checkoutRoute || route === checkoutRoute + '/support')) {
          headers.authorization = 'Bearer ' + checkout[2];
        }
      } else if (operatorKey && route !== '/health') {
        if (!authenticated) return json(response, 401, {detail: 'Sign in to the operator workspace.'});
        headers['x-api-key'] = operatorKey;
        delete headers['x-demo-admin-key'];
      }
      const upstream = http.request({
        hostname: target.hostname, port: target.port || 80,
        path: route + url.search, method,
        headers, timeout: 15000
      }, incoming => {
        if (managed && route === '/storefront/checkouts' && incoming.statusCode === 201) {
          let raw = '';
          incoming.setEncoding('utf8');
          incoming.on('data', chunk => { raw += chunk; });
          incoming.on('error', () => {
            if (!response.headersSent) json(response, 502, {detail: 'Checkout response interrupted.'});
          });
          incoming.on('end', () => {
            if (response.headersSent) return;
            try {
              const {checkout_id, checkout_token, ...data} = JSON.parse(raw);
              if (!/^checkout_[a-f\d]{32}$/.test(checkout_id) || !/^[a-zA-Z0-9_-]{40,50}$/.test(checkout_token)) {
                throw new Error('Invalid checkout');
              }
              const session = checkout_id + '.' + checkout_token;
              return json(response, 201, {checkout_id, ...data, ...(crossSite ? {checkout_session: session} : {})},
                {'Set-Cookie': checkoutCookie + checkout_id + '.' + checkout_token + cookieFlags + '; Max-Age=14400'});
            } catch {
              return json(response, 502, {detail: 'Checkout returned an invalid response.'});
            }
          });
          return;
        }
        response.writeHead(incoming.statusCode, {...incoming.headers, ...cors});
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
    const file = appRoute.test(url.pathname) ? 'saas.html' : publicFiles.get(url.pathname);
    if (!file) { response.writeHead(404).end('Not found'); return; }
    fs.readFile(path.join(__dirname, file), (error, content) => {
      if (error) { response.writeHead(404).end('Not found'); return; }
      const download = file.startsWith('downloads/') ? {'Content-Disposition': `attachment; filename="${path.basename(file)}"`} : {};
      response.writeHead(200, {'Content-Type': mime[path.extname(file)], 'Cache-Control': 'no-cache', ...download});
      const html = file === 'saas.html'
        ? content.toString('utf8').replace('<head>', '<head><meta name="qubix-api" content="same-origin">')
        : content;
      response.end(html);
    });
  });
}
if (require.main === module) {
  const port = Number(process.env.PORT) || 3000;
  createServer().listen(port, '127.0.0.1', () => console.log('Qubix at http://127.0.0.1:' + port));
}
module.exports = {createServer};
