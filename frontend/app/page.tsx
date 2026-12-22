"use client";

import { useState } from "react";

import FileExplorer from "../components/FileExplorer";
import CodeEditor from "../components/CodeEditor";
import ChatPanel, { type AgentResult } from "../components/ChatPanel";
import { api } from "../lib";

export default function Home() {
  const [password, setPassword] = useState("");
  const [signedIn, setSignedIn] = useState(false);
  const [files, setFiles] = useState<string[]>([]);
  const [path, setPath] = useState("");
  const [code, setCode] = useState("");
  const [savedCode, setSavedCode] = useState("");
  const [proposal, setProposal] = useState<{ path: string; content: string } | null>(null);
  const [status, setStatus] = useState("");
  const [busy, setBusy] = useState(false);

  const dirty = code !== savedCode;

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

  const signIn = (event: React.FormEvent) => {
    event.preventDefault();
    run(async () => {
      setFiles(await api<string[]>(password, "/files"));
      setSignedIn(true);
      setStatus("");
    });
  };

  const canLeave = () => !dirty || window.confirm("Discard unsaved changes?");

  const show = (file: string, content: string, saved: string) => {
    setPath(file);
    setCode(content);
    setSavedCode(saved);
    setProposal(null);
    setStatus("");
  };

  const open = (file: string) => {
    if (busy || file === path || !canLeave()) return;
    run(async () => {
      const data = await api<{ content: string }>(password, `/file?path=${encodeURIComponent(file)}`);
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
      await api(password, "/file", "PUT", { path: name, content: "" });
      setFiles(await api<string[]>(password, "/files"));
      show(name, "", "");
    });
  };

  const save = () => {
    const content = code;
    run(async () => {
      await api(password, "/file", "PUT", { path, content });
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
          const data = await api<{ content: string }>(password, `/file?path=${encodeURIComponent(target)}`);
          show(target, data.content, data.content);
          setProposal({ path: target, content: next });
        });
      }
    }
    if (changed) {
      run(async () => {
        const list = await api<string[]>(password, "/files");
        setFiles(list);
        setStatus("");
        if (!path) return;
        if (!list.includes(path)) {
          show("", "", "");
        } else if (!dirty) {
          const data = await api<{ content: string }>(password, `/file?path=${encodeURIComponent(path)}`);
          show(path, data.content, data.content);
        }
      });
    }
  };

  if (!signedIn) {
    return (
      <form onSubmit={signIn} className="m-auto w-80 space-y-3">
        <h1 className="font-bold text-xl">Autonomous AI Engineer</h1>
        <input
          type="password"
          placeholder="App password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          className="w-full bg-zinc-900 text-white p-3 rounded"
        />
        <button disabled={busy} className="w-full bg-blue-600 text-white p-3 rounded disabled:opacity-50">
          Open editor
        </button>
        <p className="text-sm text-red-400">{status}</p>
      </form>
    );
  }

  // A proposal only applies to the file it was made for.
  const pending = proposal && proposal.path === path ? proposal.content : null;

  return (
    <div className="flex h-screen">
      <FileExplorer files={files} selected={path} onSelect={open} onNew={newFile} />

      <main className="flex-1 min-w-0 flex flex-col bg-zinc-900 text-white">
        <div className="flex items-center gap-3 p-2 border-b border-zinc-800 text-sm">
          <span className="truncate">{path || "No file open"}{dirty && " ●"}</span>
          <span className="flex-1 truncate text-zinc-400">{status}</span>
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
      </main>

      <ChatPanel
        password={password}
        path={path}
        code={code}
        onResult={onResult}
      />
    </div>
  );
}
