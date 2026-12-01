import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// In development, /sim and /ml go to the live APIs. Override either with
// SIM_ORIGIN / ML_ORIGIN, e.g. ML_ORIGIN=http://localhost:8011 for a local
// `ROOT_PATH=/ml uvicorn ml.api:server --port 8011`.
const live = "https://demos.eovictor.com";
const sim = process.env.SIM_ORIGIN ?? live;
const ml = process.env.ML_ORIGIN ?? live;

export default defineConfig({
  plugins: [react()],
  build: { chunkSizeWarningLimit: 700 }, // Observable Plot + d3 ≈ 180 kB gzipped
  server: {
    proxy: {
      "/sim": { target: sim, changeOrigin: true },
      "/ml": { target: ml, changeOrigin: true },
    },
  },
});
