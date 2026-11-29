/// <reference types="vitest/config" />
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig, loadEnv, type ProxyOptions } from 'vite'
import { markOtherComputer } from './proxy-guard.ts'

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, '.', '')
  const proxy: Record<string, ProxyOptions> = {
    '/api': {
      target: env.API_PROXY_TARGET || 'http://127.0.0.1:8000',
      changeOrigin: true,
      configure: (server) => { server.on('proxyReq', markOtherComputer) },
    },
  }
  return {
    plugins: [react(), tailwindcss()],
    server: { port: 5173, strictPort: true, proxy },
    build: {
      rolldownOptions: {
        output: { codeSplitting: { groups: [{ name: 'charts', test: /node_modules[\/](recharts|d3-[a-z]+|victory-vendor)[\/]/ }] } },
      },
    },
    preview: { port: 4173, proxy },
    test: {
      environment: 'jsdom',
      setupFiles: './src/test/setup.ts',
      include: ['src/**/*.test.{ts,tsx}'],
      testTimeout: 40000,
    },
  }
})
