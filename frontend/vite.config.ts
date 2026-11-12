import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

export default defineConfig({
  plugins: [react()],
  build: {
    // Readable CSS in its own folder under a fixed name (css/app.css): the booth bundle mounts
    // that folder, so the CSS can be hot-fixed there without rebuilding the image.
    cssMinify: false,
    rollupOptions: {
      output: {
        assetFileNames: (asset) => (asset.names.some((n) => n.endsWith('.css')) ? 'css/app.css' : 'assets/[name]-[hash][extname]'),
      },
    },
  },
  server: {
    // Listen on every interface, so other machines on the LAN can open the dev site.
    host: true,
    proxy: {
      '/api': process.env.BACKEND_URL ?? 'http://127.0.0.1:8000',
    },
  },
})
