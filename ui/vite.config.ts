import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      "/chat": "http://127.0.0.1:8123",
      "/voice": "http://127.0.0.1:8123",
      "/confirm": "http://127.0.0.1:8123",
      "/memory": "http://127.0.0.1:8123",
      "/persona": "http://127.0.0.1:8123",
      "/activity": "http://127.0.0.1:8123",
      "/health": "http://127.0.0.1:8123",
    },
  },
});
