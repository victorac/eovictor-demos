import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// In development, /sim and /ml go to the live APIs (override with API_ORIGIN,
// e.g. http://localhost:8010 for the docker compose stack's sim).
const api = process.env.API_ORIGIN ?? "https://demos.eovictor.com";

export default defineConfig({
  plugins: [react()],
  build: { chunkSizeWarningLimit: 700 }, // Observable Plot + d3 ≈ 180 kB gzipped
  server: {
    proxy: {
      "/sim": { target: api, changeOrigin: true },
      "/ml": { target: api, changeOrigin: true },
    },
  },
});
