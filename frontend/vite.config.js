import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// The dev server proxies /api to the FastAPI backend so the frontend can use
// same-origin relative URLs (no CORS juggling during development).
//
// Default target uses 127.0.0.1 (not "localhost") on purpose: Node 18+ resolves
// "localhost" to IPv6 (::1) first, but uvicorn binds IPv4 by default, so a
// "localhost" target hangs on Windows. Override with VITE_API_TARGET in Docker
// (e.g. http://backend:8000).
const API_TARGET = process.env.VITE_API_TARGET || "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      "/api": { target: API_TARGET, changeOrigin: true },
      "/health": { target: API_TARGET, changeOrigin: true },
    },
  },
});
