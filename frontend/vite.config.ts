/// <reference types="vitest" />
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import path from "node:path";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: { alias: { "@": path.resolve(__dirname, "src") } },
  server: {
    port: 5173,
    // Same-origin API in dev so the httpOnly refresh cookie works without CORS credentials.
    proxy: { "/api": { target: process.env.VITE_API_PROXY || "http://127.0.0.1:8000", changeOrigin: false } },
  },
  build: {
    // The voice SDK chunk (~700 kB) is only loaded on demand when a browser test starts.
    chunkSizeWarningLimit: 800,
    rollupOptions: {
      output: { manualChunks: { react: ["react", "react-dom", "react-router-dom"], data: ["@tanstack/react-query", "react-hook-form", "zod"], charts: ["recharts"] } },
    },
  },
  test: { environment: "jsdom", setupFiles: ["./src/test/setup.ts"], globals: true, css: false },
});
