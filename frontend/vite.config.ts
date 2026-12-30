import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  build: {
    // Keep images as files. Inlined, the item icons alone more than doubled the
    // script that every visitor downloads.
    assetsInlineLimit: 0,
  },
  server: {
    port: 5173,
    proxy: {
      // Forward API calls to the FastAPI backend during development.
      '/api': 'http://localhost:8000',
    },
  },
})
