import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

export default defineConfig({
  plugins: [react()],
  server: {
    // Listen on every interface, so other machines on the LAN can open the dev site.
    host: true,
    proxy: {
      '/api': process.env.BACKEND_URL ?? 'http://127.0.0.1:8000',
    },
  },
})
