import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

// https://vite.dev/config/
export default defineConfig({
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
