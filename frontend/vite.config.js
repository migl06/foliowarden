import { readFileSync } from 'node:fs'
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

// https://vite.dev/config/
export default defineConfig({
  // the phone shows which version it is (local/api.js)
  define: { __APP_VERSION__: JSON.stringify(readFileSync(new URL('../VERSION', import.meta.url), 'utf8').trim()) },
  plugins: [
    react(),
    tailwindcss(),
  ],
  // the error boundary names the components (ErrorBoundary.jsx)
  build: { rolldownOptions: { output: { keepNames: true } } },
  server: {
    host: 'localhost', // dev only; the phone app syncs via the temporary LAN listener of the backend
    port: 5173,
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8642',
        changeOrigin: true,
      }
    }
  }
})
