import tailwindcss from "@tailwindcss/vite";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [tailwindcss()],
  server: {
    strictPort: true,
    proxy: { "/api/health": "http://127.0.0.1:8000" },
  },
});
