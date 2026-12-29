"use client";

import { useState } from "react";
import { supabase } from "../lib";

export default function AuthForm() {
  const [signingUp, setSigningUp] = useState(false);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setMessage("");
    const credentials = { email: email.trim(), password };
    const { data, error } = signingUp
      ? await supabase.auth.signUp(credentials)
      : await supabase.auth.signInWithPassword(credentials);
    if (error) setMessage(error.message);
    else if (!data.session) setMessage("Check your email to confirm your account, then log in.");
    setBusy(false);
  };

  const field = "w-full bg-zinc-900 text-white p-3 rounded";

  return (
    <form onSubmit={submit} className="m-auto w-80 space-y-3">
      <h1 className="font-bold text-xl">Autonomous AI Engineer</h1>
      <input type="email" required placeholder="Email" value={email}
        onChange={(e) => setEmail(e.target.value)} className={field} />
      <input type="password" required minLength={8} placeholder="Password (8 or more characters)" value={password}
        onChange={(e) => setPassword(e.target.value)} className={field} />
      <button disabled={busy} className="w-full bg-blue-600 text-white p-3 rounded disabled:opacity-50">
        {signingUp ? "Create account" : "Log in"}
      </button>
      <button type="button" onClick={() => { setSigningUp(!signingUp); setMessage(""); }}
        className="w-full text-sm text-blue-500">
        {signingUp ? "Already have an account? Log in" : "New here? Create an account"}
      </button>
      <p className="text-sm text-red-400">{message}</p>
    </form>
  );
}
