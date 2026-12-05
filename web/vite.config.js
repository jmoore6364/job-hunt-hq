import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// The Python app (app.py) serves the built files from web/dist and answers /api.
// `npm run dev` proxies /api to it; the Origin header is rewritten because app.py only accepts its own.
const API = 'http://127.0.0.1:8765';

export default defineConfig({
  plugins: [react()],
  server: { proxy: { '/api': { target: API, headers: { Origin: API } } } },
});
