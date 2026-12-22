"use client";

import Editor, { DiffEditor } from "@monaco-editor/react";

const LANGUAGES: Record<string, string> = {
  py: "python", js: "javascript", jsx: "javascript", ts: "typescript", tsx: "typescript",
  json: "json", md: "markdown", html: "html", css: "css",
};

interface Props {
  path: string;
  code: string;
  proposal: string | null;
  onChange: (code: string) => void;
}

export default function CodeEditor({ path, code, proposal, onChange }: Props) {
  if (!path) {
    return <p className="p-6 text-zinc-400">Select a file, or create a new one.</p>;
  }
  const language = LANGUAGES[path.split(".").pop() ?? ""] ?? "plaintext";

  if (proposal !== null) {
    return (
      <DiffEditor
        height="100%"
        theme="vs-dark"
        language={language}
        original={code}
        modified={proposal}
        options={{ readOnly: true }}
        keepCurrentOriginalModel
        keepCurrentModifiedModel
      />
    );
  }
  return (
    <Editor
      key={path}
      height="100%"
      theme="vs-dark"
      path={path}
      language={language}
      value={code}
      onChange={(value) => onChange(value ?? "")}
    />
  );
}
