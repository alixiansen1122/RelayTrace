import vue from "@vitejs/plugin-vue";
import { defineConfig } from "vite";
export default defineConfig({
  define: { "process.env.NODE_ENV": JSON.stringify("production") },
  plugins: [vue()],
  build: {
    outDir: "../web/ui",
    emptyOutDir: true,
    license: { fileName: "THIRD_PARTY.md" },
    lib: {
      entry: "main.ts",
      name: "ConsoleUI",
      formats: ["iife"],
      fileName: () => "console.js",
      cssFileName: "console",
    },
    rollupOptions: { output: { inlineDynamicImports: true } },
  },
});
