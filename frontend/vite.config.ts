import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      // Forward API calls to the FastAPI backend during development.
      '/teams': 'http://localhost:8000',
      '/players': 'http://localhost:8000',
      '/users': 'http://localhost:8000',
      '/user-teams': 'http://localhost:8000',
      '/draft': 'http://localhost:8000',
      '/scoring-schemes': 'http://localhost:8000',
      '/items': 'http://localhost:8000',
      '/matches': 'http://localhost:8000',
      '/tournaments': 'http://localhost:8000',
      '/scores': 'http://localhost:8000',
      '/review': 'http://localhost:8000',
    },
  },
})