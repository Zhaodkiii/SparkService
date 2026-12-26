import { defineConfig, type Plugin } from "vite";
import { brotliCompressSync, constants, gzipSync } from "node:zlib";
import vue from "@vitejs/plugin-vue";

import Components from "unplugin-vue-components/vite";
import { AntDesignVueResolver } from "unplugin-vue-components/resolvers";

// Keep the original URL for servers that don't negotiate static compression.
function precompressScripts(): Plugin {
  return {
    name: "precompress-scripts",
    apply: "build",
    enforce: "post",
    generateBundle(_, bundle) {
      for (const entry of Object.values(bundle)) {
        if (entry.type !== "chunk" || Buffer.byteLength(entry.code) < 100_000)
          continue;
        const bytes = Buffer.from(entry.code);
        const br = brotliCompressSync(bytes, {
          params: { [constants.BROTLI_PARAM_QUALITY]: 8 },
        });
        this.emitFile({
          type: "asset",
          fileName: entry.fileName + ".br",
          source: br,
        });
        this.emitFile({
          type: "asset",
          fileName: entry.fileName + ".gz",
          source: gzipSync(bytes, { level: 9 }),
        });
      }
    },
  };
}

export default defineConfig({
  plugins: [
    vue(),
    precompressScripts(),
    Components({
      dts: false,
      resolvers: [AntDesignVueResolver({ importStyle: false })],
    }),
  ],
  server: {
    port: 6018,
    proxy: {
      "/api": { target: "http://127.0.0.1:2026", changeOrigin: true },
    },
  },
});
