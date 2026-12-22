"use client";

import { useState } from "react";
import { api } from "../lib";

interface Message {
  role: "user" | "assistant";
  content: string;
}

interface Props {
  password: string;
  path: string;
  code: string;
  onResult: (result: AgentResult) => void;
}

export interface AgentResult {
  reply: string;
  new_content: string | null;
  path: string | null;
  changed: boolean;
}

export default function ChatPanel({ password, path, code, onResult }: Props) {
  const [message, setMessage] = useState("");
  const [messages, setMessages] = useState<Message[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const send = async (event: React.FormEvent) => {
    event.preventDefault();
    const text = message.trim();
    if (!text || loading) return;

    const history: Message[] = [...messages, { role: "user", content: text }];
    setMessages(history);
    setMessage("");
    setError("");
    setLoading(true);
    try {
      const res = await api<AgentResult>(password, "/chat", "POST", {
        messages: history.slice(-20),
        path: path || null,
        content: path ? code : null,
      });
      setMessages([...history, { role: "assistant", content: res.reply }]);
      onResult(res);
    } catch (e) {
      // Put the question back so it can be sent again.
      setMessages(messages);
      setMessage(text);
      setError((e as Error).message);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="w-80 shrink-0 bg-zinc-950 border-l border-zinc-800 text-white flex flex-col">
      <div className="p-4 border-b border-zinc-800 font-bold">AI Assistant</div>
      <div className="flex-1 overflow-y-auto p-4 space-y-4">
        {messages.map((msg, index) => (
          <div
            key={index}
            className={`p-3 rounded-lg max-w-[90%] whitespace-pre-wrap break-words ${msg.role === "user" ? "bg-blue-600 ml-auto" : "bg-zinc-800"}`}
          >
            {msg.content}
          </div>
        ))}
        {loading && <div className="bg-zinc-800 p-3 rounded-lg w-fit">Thinking...</div>}
        {error && <p className="text-red-400 text-sm">{error}</p>}
      </div>
      <form onSubmit={send} className="p-4 border-t border-zinc-800">
        <input
          type="text"
          placeholder={path ? `Ask about ${path}, or type help` : "Ask AI anything, or type help"}
          value={message}
          onChange={(e) => setMessage(e.target.value)}
          className="w-full bg-zinc-900 p-3 rounded outline-none mb-3"
        />
        <button disabled={loading} className="w-full bg-blue-600 hover:bg-blue-700 disabled:opacity-50 p-3 rounded">
          Send
        </button>
      </form>
    </div>
  );
}
