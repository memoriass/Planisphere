import { defineConfig } from "vite";
export default defineConfig({
  server: { proxy: { "/api": process.env.GALLERY_DEV_API_TARGET || "http://127.0.0.1:8787" } },
  preview: { proxy: { "/api": process.env.GALLERY_DEV_API_TARGET || "http://127.0.0.1:8787" } },
});
