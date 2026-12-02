import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

export default defineConfig({
  base: '/RuletaNavidena/',
  plugins: [react()],
  server: {
    host: true,
    allowedHosts: ['.trycloudflare.com', '.ngrok-free.dev'],
  },
});