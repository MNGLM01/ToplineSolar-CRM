import { createClient } from "@supabase/supabase-js";

// The project's public address and anon key. Both are public by design (they ship inside the
// app); the data is protected by the database's row rules. They are the fallback when a hosting
// setting is missing or was pasted with hidden characters (spaces, line breaks, invisible marks),
// which browsers refuse in request headers ("non ISO-8859-1 code point").
const DEFAULT_URL = "https://lryxmzgmgeelzdtsbtse.supabase.co";
const DEFAULT_KEY = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6ImxyeXhtemdtZ2VlbHpkdHNidHNlIiwicm9sZSI6ImFub24iLCJpYXQiOjE3OTQ3MjkzNTgsImV4cCI6MjExMDMwNTM1OH0.vXImax_MdeJWF62XbELEGOBHUo9Ej4rLD37JczjRhHo";

/** Keep only visible ASCII, then use the value only if it still looks right. */
function setting(raw: unknown, valid: RegExp, fallback: string) {
  const v = String(raw ?? "").replace(/[^\x21-\x7E]/g, "");
  return valid.test(v) ? v : fallback;
}
const url = setting(import.meta.env.VITE_SUPABASE_URL, /^https:\/\/[a-z0-9-]+\.supabase\.co$/, DEFAULT_URL);
const key = setting(import.meta.env.VITE_SUPABASE_ANON_KEY, /^(eyJ[\w-]+\.[\w-]+\.[\w-]+|sb_publishable_[\w-]+)$/, DEFAULT_KEY);

export const supabase = createClient(url, key, {
  auth: { persistSession: true, autoRefreshToken: true },
});

/** Staff log in with their mobile number; it maps to this internal email. */
export const mobileToEmail = (mobile: string) => `${mobile}@users.toplinesolar.app`;

export async function callManageUsers<T = { ok: boolean }>(body: Record<string, unknown>): Promise<T> {
  const { data, error } = await supabase.functions.invoke("manage-users", { body });
  if (error) {
    // try to read the JSON error message returned by the function
    const ctx = (error as { context?: Response }).context;
    if (ctx && typeof ctx.json === "function") {
      try { const j = await ctx.json(); if (j?.error) throw new Error(j.error); } catch (e) { if (e instanceof Error && e.message) throw e; }
    }
    throw new Error(error.message);
  }
  if (data?.error) throw new Error(data.error);
  return data as T;
}
