import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// Dev: Vite serves the app on :5173 and proxies API/flag requests to the
// FastAPI backend on :8000, so the browser sees a single origin.
// Prod: `npm run build` emits dist/, which FastAPI serves on :8000.
export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      '/api': 'http://127.0.0.1:8000',
      '/flags': 'http://127.0.0.1:8000',
    },
  },
})
