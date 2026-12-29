"use client";

import { useEffect, useState } from "react";

import FileExplorer from "../components/FileExplorer";
import CodeEditor from "../components/CodeEditor";
import ChatPanel, { type AgentResult } from "../components/ChatPanel";
import AuthForm from "../components/AuthForm";
import { api, supabase } from "../lib";

export default function Home() {
  // undefined: still checking, null: logged out
  const [user, setUser] = useState<{ id: string; email: string } | null | undefined>(undefined);

  useEffect(() => {
    const { data } = supabase.auth.onAuthStateChange((_event, session) => {
      setUser(session ? { id: session.user.id, email: session.user.email ?? "" } : null);
    });
    return () => data.subscription.unsubscribe();
  }, []);

  if (user === undefined) return <p className="m-auto">Loading...</p>;
  if (user === null) return <AuthForm />;
  // The key gives every account a fresh editor and chat.
  return <Workspace key={user.id} email={user.email} />;
}

function Workspace({ email }: { email: string }) {
  const [files, setFiles] = useState<string[]>([]);
  const [path, setPath] = useState("");
  const [code, setCode] = useState("");
  const [savedCode, setSavedCode] = useState("");
  const [proposal, setProposal] = useState<{ path: string; content: string } | null>(null);
  const [status, setStatus] = useState("");
  const [busy, setBusy] = useState(false);

  const [stdin, setStdin] = useState("");
  const [output, setOutput] = useState<{ text: string; ok: boolean } | null>(null);
  const [running, setRunning] = useState(false);

  const dirty = code !== savedCode;

  const runCode = async () => {
    setRunning(true);
    setOutput({ text: "Compiling and running...", ok: true });
    try {
      const res = await api<{ output: string; ok: boolean }>("/run", "POST", { path, content: code, stdin });
      setOutput({ text: res.output, ok: res.ok });
    } catch (e) {
      setOutput({ text: (e as Error).message, ok: false });
    } finally {
      setRunning(false);
    }
  };

  const run = async (task: () => Promise<void>) => {
    setBusy(true);
    setStatus("Working...");
    try {
      await task();
    } catch (e) {
      setStatus((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  useEffect(() => {
    api<string[]>("/files").then(setFiles).catch((e: Error) => setStatus(e.message));
  }, []);

  const canLeave = () => !dirty || window.confirm("Discard unsaved changes?");

  const show = (file: string, content: string, saved: string) => {
    setPath(file);
    setCode(content);
    setSavedCode(saved);
    setProposal(null);
    setOutput(null);
    setStatus("");
  };

  const open = (file: string) => {
    if (busy || file === path || !canLeave()) return;
    run(async () => {
      const data = await api<{ content: string }>(`/file?path=${encodeURIComponent(file)}`);
      show(file, data.content, data.content);
    });
  };

  const newFile = () => {
    if (busy || !canLeave()) return;
    const name = window.prompt("New file name, for example app.py")?.trim();
    if (!name) return;
    if (files.includes(name)) {
      setStatus("That file already exists.");
      return;
    }
    run(async () => {
      await api("/file", "PUT", { path: name, content: "" });
      setFiles(await api<string[]>("/files"));
      show(name, "", "");
    });
  };

  const save = () => {
    const content = code;
    run(async () => {
      await api("/file", "PUT", { path, content });
      setSavedCode(content);
      setStatus("Saved.");
    });
  };

  const onResult = (result: AgentResult) => {
    const { new_content: next, path: target, changed } = result;
    if (next !== null && target) {
      if (target === path) {
        setProposal({ path: target, content: next });
      } else if (canLeave()) {
        run(async () => {
          const data = await api<{ content: string }>(`/file?path=${encodeURIComponent(target)}`);
          show(target, data.content, data.content);
          setProposal({ path: target, content: next });
        });
      }
    }
    if (changed) {
      run(async () => {
        const list = await api<string[]>("/files");
        setFiles(list);
        setStatus("");
        if (!path) return;
        if (!list.includes(path)) {
          show("", "", "");
        } else if (!dirty) {
          const data = await api<{ content: string }>(`/file?path=${encodeURIComponent(path)}`);
          show(path, data.content, data.content);
        }
      });
    }
  };

  // A proposal only applies to the file it was made for.
  const pending = proposal && proposal.path === path ? proposal.content : null;

  return (
    <div className="flex h-screen">
      <FileExplorer files={files} selected={path} onSelect={open} onNew={newFile} />

      <main className="flex-1 min-w-0 flex flex-col bg-zinc-900 text-white">
        <div className="flex items-center gap-3 p-2 border-b border-zinc-800 text-sm">
          <span className="truncate">{path || "No file open"}{dirty && " ●"}</span>
          <span className="flex-1 truncate text-zinc-400">{status}</span>
          <button
            onClick={runCode}
            disabled={running || pending !== null || !/\.(c|cpp|cc|py|java|js)$/i.test(path)}
            className="bg-green-600 px-3 py-1 rounded disabled:opacity-40"
          >
            ▶ Run
          </button>
          <button onClick={() => canLeave() && supabase.auth.signOut()} title={email} className="text-zinc-400 hover:text-white">
            Log out
          </button>
          {pending !== null ? (
            <>
              <button
                onClick={() => { setCode(pending); setProposal(null); setStatus("Applied. Press Save to keep it."); }}
                className="bg-green-600 px-3 py-1 rounded"
              >
                Accept
              </button>
              <button onClick={() => setProposal(null)} className="bg-zinc-700 px-3 py-1 rounded">Reject</button>
            </>
          ) : (
            <button onClick={save} disabled={!path || !dirty || busy} className="bg-blue-600 px-3 py-1 rounded disabled:opacity-40">
              Save
            </button>
          )}
        </div>
        <div className="flex-1 min-h-0">
          <CodeEditor path={path} code={code} proposal={pending} onChange={setCode} />
        </div>
        {path && (
          <div className="h-48 flex border-t border-zinc-800 text-sm font-mono">
            <textarea
              value={stdin}
              onChange={(e) => setStdin(e.target.value)}
              placeholder="Program input (type it before pressing Run)"
              className="w-1/3 bg-zinc-950 p-2 outline-none resize-none border-r border-zinc-800"
            />
            <pre className={`flex-1 overflow-auto p-2 whitespace-pre-wrap ${output && !output.ok ? "text-red-400" : ""}`}>
              {output ? output.text : "Output appears here."}
            </pre>
          </div>
        )}
      </main>

      <ChatPanel
        path={path}
        code={code}
        onResult={onResult}
      />
    </div>
  );
}
