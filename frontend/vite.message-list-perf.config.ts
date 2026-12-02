import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  build: {
    outDir: "dist-message-list-perf",
    emptyOutDir: true,
    rollupOptions: {
      input: "src/messageListPerfFixture.tsx",
      output: {
        entryFileNames: "fixture.js",
        format: "es",
      },
    },
  },
});
