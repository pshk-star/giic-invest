/// <reference types="vitest" />
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// El frontend habla con Supabase (VITE_SUPABASE_URL / VITE_SUPABASE_ANON_KEY).
export default defineConfig({
  plugins: [react()],
  server: { port: 5173, proxy: { "/local-api": { target: "http://127.0.0.1:8011", changeOrigin: false, rewrite: path => path.replace(/^\/local-api/, "") } } },
  test: {
    environment: "node", // las pruebas de analytics son puras (sin DOM)
    include: ["src/**/*.test.ts"],
  },
});
