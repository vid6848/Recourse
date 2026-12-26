import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

const api = "http://127.0.0.1:8000";

export default defineConfig(({ mode }) => ({
  plugins: [react()],
  // The public website plays a recording back, from any folder on any server.
  ...(mode === "website" && { base: "./", publicDir: "recording" }),
  build: { outDir: mode === "website" ? "dist-website" : "dist", cssTarget: ["chrome123", "firefox128", "safari18"] }, // these know light-dark(); the rewrite for older ones breaks bands that stay light
  server: { proxy: { "/v1": api, "/demo": api } }, // for `npm run dev`; the built pages come from the API itself
}));
