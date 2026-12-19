import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

export default defineConfig({
  plugins: [react()],
  worker: { format: 'es' },
  build: { chunkSizeWarningLimit: 2000 }, // MapLibre and three.js are big; they load once
  server: { port: 5173, strictPort: true }, // the port the backend allows in development
  test: { environment: 'jsdom', setupFiles: ['src/test/setup.ts'], restoreMocks: true },
})
