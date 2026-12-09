import { firebaseConfig } from './firebase-config.js';

// The landing page remains usable while the Firebase config is incomplete.
const ready = ['apiKey', 'projectId', 'appId'].every((key) => firebaseConfig[key]);

export const firebaseApp = ready
  ? import('https://www.gstatic.com/firebasejs/13.4.0/firebase-app.js')
      .then(({ initializeApp }) => initializeApp(firebaseConfig))
      .catch((error) => {
        console.error('Firebase initialization failed:', error);
        return null;
      })
  : Promise.resolve(null);
