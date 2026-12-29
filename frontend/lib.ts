import { createClient } from "@supabase/supabase-js";

export const API_URL = (process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000").replace(/\/$/, "");

// Placeholders let the build succeed; logging in needs the real values.
export const supabase = createClient(
  process.env.NEXT_PUBLIC_SUPABASE_URL || "http://missing.invalid",
  process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY || "missing",
);

export async function api<T>(path: string, method = "GET", body?: unknown): Promise<T> {
  const { data: auth } = await supabase.auth.getSession(); // refreshes an expired token
  let res: Response;
  try {
    res = await fetch(API_URL + path, {
      method,
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${auth.session?.access_token ?? ""}`,
      },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new Error("Cannot reach the server. A free server can take a minute to wake up.");
  }
  const data = await res.json().catch(() => null);
  if (!res.ok) {
    throw new Error(typeof data?.detail === "string" ? data.detail : `Request failed (${res.status}).`);
  }
  return data as T;
}
