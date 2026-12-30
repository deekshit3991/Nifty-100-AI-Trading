import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// Nothing is put inside the stylesheet as data: the site's security policy only allows fonts that come as files.
export default defineConfig({ plugins: [react()], build: { assetsInlineLimit: 0 } });
