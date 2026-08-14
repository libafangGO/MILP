import { defineConfig } from "vitest/config";
import { loadEnv } from "vite";
import react from "@vitejs/plugin-react";
export default defineConfig(function (_a) {
    var mode = _a.mode;
    var env = loadEnv(mode, ".", "");
    return {
        plugins: [react()],
        server: {
            host: "127.0.0.1",
            port: 5196,
            strictPort: true,
            proxy: {
                "/api": {
                    target: env.VITE_API_TARGET || "http://127.0.0.1:8000",
                    changeOrigin: true
                }
            }
        },
        test: {
            environment: "jsdom",
            globals: true,
            include: ["src/**/*.test.ts", "src/**/*.test.tsx"]
        }
    };
});
