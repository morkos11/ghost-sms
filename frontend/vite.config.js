import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

// Build goes straight into the Python app (app/web) so end users never need Node.
export default defineConfig({
  plugins: [vue()],
  build: { outDir: '../app/web', emptyOutDir: true },
  server: { proxy: { '/api': 'http://localhost:8000', '/captcha': 'http://localhost:8000' } }
})
