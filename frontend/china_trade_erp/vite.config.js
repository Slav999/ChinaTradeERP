import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

export default defineConfig({
  plugins: [vue()],
  optimizeDeps: {
    // The warehouse chart is lazy-loaded; prepare its dependencies before navigation.
    include: ['chart.js', 'vue-chartjs'],
  },
  server: {
    port: 5173,
  },
})

