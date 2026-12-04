import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      "/chat": "http://127.0.0.1:8000",
      "/voice": "http://127.0.0.1:8000",
      "/confirm": "http://127.0.0.1:8000",
      "/memory": "http://127.0.0.1:8000",
      "/persona": "http://127.0.0.1:8000",
      "/activity": "http://127.0.0.1:8000",
      "/health": "http://127.0.0.1:8000",
    },
  },
});
