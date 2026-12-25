import { defineConfig, loadEnv } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, ".", "VITE_");
  const apiTarget = env.VITE_API_PROXY_TARGET || "http://127.0.0.1:8000";
  const wsTarget = apiTarget.replace(/^http/, "ws");

  return {
    plugins: [react()],
    server: {
      host: "127.0.0.1",
      port: 5173,
      proxy: {
        "/api": {
          target: apiTarget,
          changeOrigin: false,
        },
        "/ws": {
          target: wsTarget,
          ws: true,
          changeOrigin: false,
        },
        "/health": {
          target: apiTarget,
          changeOrigin: false,
        },
      },
    },
  };
});
