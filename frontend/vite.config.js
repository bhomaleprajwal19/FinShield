import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// `npm run dev` sends API calls to the Python service on port 8000
export default defineConfig({
  plugins: [react()],
  server: { port: 5173, proxy: { '/api': 'http://localhost:8000' } },
  build: { chunkSizeWarningLimit: 900 },
})
