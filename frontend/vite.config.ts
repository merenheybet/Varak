import { svelte } from "@sveltejs/vite-plugin-svelte";
import { defineConfig } from "vite";

const backend = process.env.OCRLLM_BACKEND ?? "http://127.0.0.1:8765";

export default defineConfig({
  plugins: [svelte()],
  // The windows show the interface under different addresses.
  base: "./",
  build: { target: "safari16" },
  server: {
    host: "127.0.0.1",
    port: 5173,
    strictPort: true,
    // While developing, this server adds the token, so the browser never sees it.
    proxy: {
      "/api": {
        target: backend,
        headers: { authorization: `Bearer ${process.env.OCRLLM_TOKEN ?? ""}` },
      },
    },
  },
});
