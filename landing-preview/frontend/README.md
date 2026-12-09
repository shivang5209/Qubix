# Qubix frontend

This folder contains the current Qubix landing page UI. The page includes interactive platform tabs, mobile navigation, and a scripted chat preview. It has no npm dependencies; the included Node server serves the static files.

## Install and start

Requires Node.js and npm.

```sh
cd frontend
npm ci
npm start
```

Open `http://127.0.0.1:3000`. Set `PORT` to change the port. No build step is needed.

## Integration status

- The chat preview in `app.js` uses the `chatReplies` **mock data** map. Its buttons do not call the backend.
- The platform, workflow, and insights panels are presentation content. They do not display live data.
- Navigation links stay on this landing page. There are no account, dashboard, workflow editor, analytics, or human support screens in this frontend yet.
- `firebase-config.js` contains blank placeholder values. Firebase initialization stays disabled until a project configuration is provided. The optional browser module loads Firebase from Google's CDN only after those values are filled. No environment variables are required for the current UI.

The repository's backend and API contract are separate from this landing page. Replace the mock chat handler with backend calls when integrating them.
