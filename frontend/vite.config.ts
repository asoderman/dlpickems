import { readFileSync } from 'node:fs'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

const pyproject = readFileSync(new URL('../pyproject.toml', import.meta.url), 'utf8')
const version = /^version = "(.+)"$/m.exec(pyproject)?.[1]
if (version === undefined) {
  throw new Error('pyproject.toml has no version')
}

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  define: { __APP_VERSION__: JSON.stringify(version) },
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
