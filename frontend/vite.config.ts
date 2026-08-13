import { defineConfig, loadEnv } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import path from 'path'

// Read the root .env (single source of truth) for the API auth token. The
// backend requires API_AUTH_TOKEN on every route and the terminal WebSocket.
// Instead of exposing the token to the browser, the dev-server proxy injects
// it as an X-API-Token header on every proxied /api request and WebSocket
// handshake. The token therefore never reaches client JS.
const rootEnv = loadEnv('', path.resolve(__dirname, '..'), '');
const apiToken = (rootEnv.API_AUTH_TOKEN || '').trim();

export default defineConfig({
  plugins: [
    react(),
    tailwindcss()
  ],
  resolve: {
    alias: {
      '@': path.resolve(__dirname, './src')
    }
  },
  server: {
    port: 5174,
    proxy: {
      '/api': {
        target: 'http://localhost:8001',
        changeOrigin: true,
        ws: true,
        proxyTimeout: 300000,  // 5 min — code gen can take 60-90s
        timeout: 300000,       // 5 min socket timeout
        configure: (proxy, _options) => {
          if (apiToken) {
            proxy.on('proxyReq', (proxyReq) => {
              proxyReq.setHeader('X-API-Token', apiToken);
            });
            proxy.on('proxyReqWs', (proxyReq) => {
              proxyReq.setHeader('X-API-Token', apiToken);
            });
          }
          proxy.on('error', (err, _req, _res) => {
            console.log('proxy error:', err);
          });
        }
      }
    }
  }
})
