import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// Celá URL HTTP triggera zo skybowu (Triggered Action „API - nova rezervacia“ → záložka Trigger).
// Obsahuje aj kľúč (parameter code), preto je v .env a nie v kóde. Nenastavená = /skybow vráti 404.
const skybowUrl = process.env.SKYBOW_TRIGGER_URL ? new URL(process.env.SKYBOW_TRIGGER_URL) : null

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    // V Dockeri na Windows sa zmeny súborov do kontajnera "nenahlásia", preto ich tam
    // Vite musí sám pravidelne kontrolovať. docker-compose.override.yml nastaví VITE_USE_POLLING.
    watch: { usePolling: process.env.VITE_USE_POLLING === 'true' },
    // Požiadavky na /api pošle Vite ďalej na backend a /api z adresy odstráni
    // (/api/vehicles -> http://localhost:8000/vehicles). Prehliadač tak vidí jednu adresu
    // (localhost:5173) a cookie s tokenom funguje rovnako ako v produkcii za nginx.
    // V Dockeri je backend na http://api:8000, nastaví to docker-compose.override.yml.
    proxy: {
      '/api': {
        target: process.env.API_PROXY_TARGET ?? 'http://localhost:8000',
        rewrite: (path) => path.replace(/^\/api/, ''),
      },
      // Rezervácie servisu: POST /skybow pošle Vite na URL triggera v skybowe aj s kľúčom.
      // Prehliadač vidí len našu adresu, takže kľúč nie je v jeho kóde a CORS netreba.
      ...(skybowUrl && {
        '/skybow': {
          target: skybowUrl.origin,
          changeOrigin: true, // Host hlavička = adresa skybowu, nie localhost
          rewrite: () => skybowUrl.pathname + skybowUrl.search,
        },
      }),
    },
  },
})
