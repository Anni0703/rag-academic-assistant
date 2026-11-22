import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// `npm run dev`   -> dev server on http://localhost:5173 (API calls proxied to FastAPI on :8000)
// `npm run build` -> production build written to ../app/static, served by FastAPI
export default defineConfig({
  plugins: [react()],
  build: {
    outDir: "../app/static",
    emptyOutDir: true,
  },
  server: {
    port: 5173,
    proxy: {
      "/api": "http://127.0.0.1:8000",
    },
  },
});
