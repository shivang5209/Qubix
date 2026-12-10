# Hosting: frontend on Firebase, server on your laptop

The Qubix web app is served by **Firebase Hosting** (free Spark plan, no card). The backend and the
operator/checkout proxy keep running on your laptop. A free **Cloudflare Tunnel** gives the laptop
a temporary public `https://` address, so the hosted page works for anyone while the laptop is on.

```
Browser ──► https://<project>.web.app        (Firebase Hosting: saas.html / saas.js / saas.css)
   │
   └──► https://<random>.trycloudflare.com   (tunnel) ──► laptop :3000 Node proxy ──► :8000 FastAPI
```

## One-time setup (Windows)

1. Install once: Firebase CLI (`npm install -g firebase-tools`) and Cloudflare Tunnel
   (`winget install --id Cloudflare.cloudflared`).
2. Double-click **`deploy-firebase.bat`**. It signs you in to Firebase, picks or creates a project,
   deploys the site, then runs `firebase init hosting:github` to connect `shivang5209/Qubix`
   (answers: build script **No**, deploy on merge **Yes**, branch **main**). It commits the generated
   workflow and `.firebaserc` and pushes them.
3. From then on, **every push to `main` redeploys the site automatically** (GitHub Actions).

## Every demo

Double-click **`start-qubix-public.bat`**. It prints:

- the **share link**: `https://<project>.web.app/dashboard?server=<tunnel>`
- the **customer demo link**
- a fresh **operator key** for this run (the public site never accepts `demo-key-123`)

Keep the window open; Ctrl+C stops sharing. The tunnel address changes every run, so share the new link.

## How the hosted page talks to the laptop

- The `?server=` address is stored in the browser and removed from the URL.
- Browsers drop cookies across sites, so the hosted page sends its sign-in and checkout tokens in
  `X-Qubix-Session` / `X-Qubix-Checkout` headers. On `localhost` the app keeps using HTTP-only cookies.
- The Node server answers cross-site calls only from `SA02_ALLOWED_ORIGINS`
  (`https://<project>.web.app` and `https://<project>.firebaseapp.com`); other sites get HTTP 403.
- Tested by `tests/hosted.browser.cjs` (runs in CI).

## Limits

- The app is only live while the laptop runs `start-qubix-public.bat` and is online.
- Quick tunnels are for demos: no uptime guarantee; the address changes each run.
- For always-on hosting, move the backend to Cloud Run (Blaze plan) or Render.
