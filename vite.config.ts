import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: { host: "127.0.0.1", port: 5173 },
  build: {
    outDir: "work/dist",
    rollupOptions: {
      output: {
        manualChunks(id) {
          const normalized = id.replaceAll("\\", "/");
          if (normalized.includes("/node_modules/@supabase/")) return "supabase";
          if (normalized.includes("/node_modules/react/") || normalized.includes("/node_modules/react-dom/")) return "react-vendor";
          return undefined;
        },
      },
    },
  },
});

