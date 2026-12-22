"use client";

interface Props {
  files: string[];
  selected: string;
  onSelect: (file: string) => void;
  onNew: () => void;
}

export default function FileExplorer({ files, selected, onSelect, onNew }: Props) {
  return (
    <div className="w-56 shrink-0 overflow-auto bg-zinc-950 border-r border-zinc-800 p-4 text-white">
      <div className="flex justify-between mb-4">
        <h2 className="font-bold">Explorer</h2>
        <button onClick={onNew} className="text-sm text-blue-400">+ New</button>
      </div>
      {files.map((file) => (
        <button
          key={file}
          onClick={() => onSelect(file)}
          className={`block w-full text-left text-sm py-1 break-all hover:text-blue-400 ${file === selected ? "text-blue-400" : ""}`}
        >
          📄 {file}
        </button>
      ))}
    </div>
  );
}
