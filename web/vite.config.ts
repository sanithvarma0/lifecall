import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// In development the API runs on the VM and is tunnelled to localhost:8000
// (gcloud compute ssh ... -L 8000:127.0.0.1:8000). In production Caddy serves both.
export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      "/api": { target: "http://127.0.0.1:8000", changeOrigin: true },
      "/health": { target: "http://127.0.0.1:8000", changeOrigin: true },
    },
  },
});
