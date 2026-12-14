import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// BASE_PATH lets the same code run at a sub-path (GitHub Pages: /ToplineSolar-CRM/)
// or at the root of its own domain (Vercel, localhost). Defaults to the root.
export default defineConfig({ base: process.env.BASE_PATH || "/", plugins: [react()] });
