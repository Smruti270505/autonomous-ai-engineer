"""Chat commands. A command must be at the START of the message."""
import ast
import datetime
import operator
import os
import random
import re
import signal
import subprocess
import sys

from fastapi import HTTPException

import memory
from core import DATA, MAX_CHARS, WORKSPACE, generate, provider, read_text, safe_path, workspace_files

BACKUPS = WORKSPACE / ".backups"
HISTORY = DATA / "history.log"

COMMANDS = {
    "help": "list all commands (also: what tools)",
    "create file": "create file app.py",
    "read file": "read file app.py (also: read code)",
    "update file": "update file app.py add a main function",
    "delete file": "delete file app.py (a backup is kept)",
    "rename file": "rename file old.py new.py",
    "list files": "list files",
    "directory info": "directory info",
    "scan project": "scan project",
    "analyze project": "analyze project",
    "dependency map": "dependency map",
    "summarize code": "summarize code app.py",
    "analyze bugs": "analyze bugs app.py",
    "improve code": "improve code app.py",
    "fix bugs": "fix bugs app.py (also: debug file)",
    "check syntax": "check syntax app.py",
    "backup": "backup app.py",
    "restore": "restore app.py",
    "multi agent": "multi agent build a login page",
    "plan": "plan scan the project and check app.py for bugs",
    "store memory": "store memory this project uses FastAPI",
    "search memory": "search memory FastAPI",
    "show history": "show history",
    "calculate": "calculate 12 * (3 + 4)",
    "time": "time (also: what is the time)",
    "random number": "random number",
    "echo": "echo hello",
    "run python": "run python app.py",
    "self heal": "self heal app.py",
    "run command": "run command pip list",
}
ALIASES = {
    "what tools": "help", "available tools": "help", "create a file": "create file",
    "read code": "read file", "debug file": "fix bugs", "what is the time": "time",
    "backup file": "backup", "restore backup": "restore",
}
NO_ARGUMENT = {"help", "list files", "directory info", "scan project", "analyze project",
               "dependency map", "show history", "time", "random number"}
# What the planner may use on its own: nothing that deletes, overwrites or executes.
PLAN_SAFE = {"create file", "read file", "list files", "directory info", "scan project",
             "analyze project", "dependency map", "summarize code", "analyze bugs",
             "check syntax", "search memory", "calculate", "time"}

CODE_SCHEMA = {
    "type": "OBJECT",
    "properties": {"reply": {"type": "STRING"}, "new_content": {"type": "STRING"}},
    "required": ["reply", "new_content"],
}


def parse(message: str) -> tuple[str, str] | None:
    text = message.strip()
    names = {**{c: c for c in COMMANDS}, **ALIASES}
    for phrase in sorted(names, key=len, reverse=True):
        match = re.match(rf"{re.escape(phrase)}(?=$|\s|\?)", text, re.IGNORECASE)
        if match:
            command, argument = names[phrase], text[match.end():].strip(" ?")
            # "time complexity of this?" or "plan" alone is a question, not a command.
            if (command in NO_ARGUMENT) != (not argument) and command != "help":
                return None
            return command, argument
    return None


def result(reply, new_content=None, path=None, changed=False) -> dict:
    return {"reply": reply, "new_content": new_content, "path": path, "changed": changed}


def propose(path: str, code: str, instruction: str) -> dict:
    out = generate(
        f"{instruction}\nReturn the COMPLETE new file in new_content and explain the change in reply.\n"
        f"File: {path}\n<file>\n{code}\n</file>",
        schema=CODE_SCHEMA,
    )
    new = out["new_content"]
    return result(out["reply"], None if new == code else new, path)


def backup(path: str) -> None:
    source = safe_path(path)
    content = read_text(source)
    copy = BACKUPS / source.relative_to(WORKSPACE)
    copy.parent.mkdir(parents=True, exist_ok=True)
    copy.write_text(content, encoding="utf-8")


def project_text() -> str:
    # Groq's free plan allows far fewer tokens per minute.
    budget = 18_000 if provider() == "groq" else 60_000
    chunks = []
    for name in workspace_files():
        try:
            chunk = f"### {name}\n{read_text(safe_path(name))[:8000]}\n"
        except HTTPException:
            continue
        if len(chunk) > budget:
            break
        budget -= len(chunk)
        chunks.append(chunk)
    return "".join(chunks) or "(empty project)"


def dependency_map() -> str:
    lines = []
    for name in workspace_files():
        if not name.endswith(".py"):
            continue
        try:
            tree = ast.parse(read_text(safe_path(name)))
        except (SyntaxError, ValueError, HTTPException):
            lines.append(f"{name}: could not read")
            continue
        found = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                found.update(a.name for a in node.names)
            elif isinstance(node, ast.ImportFrom):
                found.add("." * node.level + (node.module or ""))
        lines.append(f"{name}: {', '.join(sorted(found)) or 'no imports'}")
    return "\n".join(lines) or "No Python files."


OPERATORS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
             ast.Div: operator.truediv, ast.Mod: operator.mod, ast.FloorDiv: operator.floordiv,
             ast.USub: operator.neg, ast.UAdd: operator.pos}


def calculate(expression: str) -> str:
    """Arithmetic only. No eval()."""
    def value(node):
        if isinstance(node, ast.Constant) and type(node.value) in (int, float) and abs(node.value) < 1e15:
            return node.value
        if isinstance(node, ast.BinOp) and type(node.op) in OPERATORS:
            return OPERATORS[type(node.op)](value(node.left), value(node.right))
        if isinstance(node, ast.UnaryOp) and type(node.op) in OPERATORS:
            return OPERATORS[type(node.op)](value(node.operand))
        raise ValueError

    try:
        return str(value(ast.parse(expression[:200], mode="eval").body))
    except (SyntaxError, ValueError, ZeroDivisionError, OverflowError, RecursionError):
        return "I can only calculate with numbers and + - * / // %."


def execute(command, shell: bool = False) -> tuple[bool, str]:
    """Run code in the workspace. This is NOT a sandbox, so it is off by default."""
    if os.getenv("ENABLE_CODE_EXECUTION", "").lower() != "true":
        raise HTTPException(403, "Code execution is off. Set ENABLE_CODE_EXECUTION=true on the server to allow it.")
    env = {k: os.environ[k] for k in ("PATH", "SYSTEMROOT", "LANG") if k in os.environ}
    process = subprocess.Popen(
        command, shell=shell, cwd=WORKSPACE, env=env, stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace",
        start_new_session=os.name != "nt",
    )
    try:
        output, _ = process.communicate(timeout=30)
    except subprocess.TimeoutExpired:
        if os.name != "nt":
            os.killpg(process.pid, signal.SIGKILL)
        else:
            process.kill()
        process.communicate()
        return False, "Stopped after 30 seconds."
    return process.returncode == 0, output[-8000:] or "(no output)"


def self_heal(path: str) -> dict:
    target = safe_path(path)
    read_text(target)
    logs, changed = [], False
    for attempt in range(4):  # up to 3 fixes, each one tested
        ok, output = execute([sys.executable, str(target)])
        logs.append(f"Run {attempt + 1}: {'success' if ok else 'failed'}\n{output}")
        if ok or attempt == 3:
            break
        fix = propose(path, read_text(target), f"This program fails with:\n{output}\nFix it.")
        if fix["new_content"] is None:
            logs.append("No fix was suggested.")
            break
        if not changed:
            backup(path)
            changed = True
        target.write_text(fix["new_content"], encoding="utf-8")
        logs.append(f"Fix applied: {fix['reply']}")
    if changed:
        logs.append(f"The original is backed up. Type: restore {path}")
    return result("\n\n".join(logs), changed=changed)


def multi_agent(task: str) -> str:
    plan = generate(f"You are a planning agent. Write a short step-by-step plan.\nTask: {task}")
    code = generate(f"You are a coding agent. Implement this plan.\nTask: {task}\nPlan:\n{plan}")
    review = generate(f"You are a code reviewer. Review this solution for bugs and gaps.\nTask: {task}\n{code}")
    final = generate(f"You are a coding agent. Improve your solution using the review.\nTask: {task}\n"
                     f"Solution:\n{code}\nReview:\n{review}")
    return f"=== PLAN ===\n{plan}\n\n=== REVIEW ===\n{review}\n\n=== FINAL CODE ===\n{final}"


def run_plan(task: str, open_path: str | None, content: str | None) -> dict:
    catalog = "\n".join(f"- {COMMANDS[c]}" for c in sorted(PLAN_SAFE))
    out = generate(
        f"Break the task into at most 5 commands, written exactly like these examples:\n{catalog}\n"
        f"Files: {workspace_files()[:100]}\nTask: {task}",
        schema={"type": "OBJECT", "properties": {"commands": {"type": "ARRAY", "items": {"type": "STRING"}}},
                "required": ["commands"]},
    )
    logs, changed = [], False
    for line in out["commands"][:5]:
        step = parse(line)
        if not step or step[0] not in PLAN_SAFE:
            logs.append(f"> {line}\nSkipped: not allowed in a plan.")
            continue
        try:
            done = run(*step, open_path, content)
            changed = changed or done["changed"]
            logs.append(f"> {line}\n{done['reply']}")
        except HTTPException as error:
            logs.append(f"> {line}\nFailed: {error.detail}")
    return result("\n\n".join(logs) or "No steps were planned.", changed=changed)


def run(command: str, arg: str, open_path: str | None = None, content: str | None = None) -> dict:
    with HISTORY.open("a", encoding="utf-8") as log:
        log.write(f"{datetime.datetime.now():%Y-%m-%d %H:%M} {command} {arg}".strip()[:300] + "\n")

    def code_of(path: str) -> str:
        # Prefer what is in the editor, even if not saved yet.
        if path == open_path and content is not None:
            return content
        return read_text(safe_path(path))

    def require_saved(path: str) -> None:
        if path == open_path and content is not None and content != read_text(safe_path(path)):
            raise HTTPException(409, "Save the file first.")

    if command == "help":
        return result("\n".join(f"{name}  →  {usage}" for name, usage in COMMANDS.items()))
    if command == "create file":
        target = safe_path(arg)
        if target.exists():
            return result("That file already exists.")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("", encoding="utf-8")
        return result(f"Created {arg}.", changed=True)
    if command == "read file":
        return result(code_of(arg))
    if command == "update file":
        name, _, instruction = arg.partition(" ")
        if not instruction:
            return result("Say what to change, for example: update file app.py add a main function")
        return propose(name, code_of(name), instruction)
    if command == "delete file":
        require_saved(arg)
        backup(arg)
        safe_path(arg).unlink()
        return result(f"Deleted {arg}. To undo, type: restore {arg}", changed=True)
    if command == "rename file":
        names = arg.split()
        if len(names) != 2:
            return result("Use: rename file old.py new.py")
        require_saved(names[0])
        old, new = safe_path(names[0]), safe_path(names[1])
        if not old.is_file() or new.exists():
            return result("The old file must exist and the new name must be free.")
        new.parent.mkdir(parents=True, exist_ok=True)
        old.rename(new)
        return result(f"Renamed {names[0]} to {names[1]}.", changed=True)
    if command in ("list files", "scan project"):
        return result("\n".join(workspace_files()) or "No files.")
    if command == "directory info":
        files = workspace_files()
        size = sum((WORKSPACE / f).stat().st_size for f in files)
        return result(f"{len(files)} files, {size} bytes.")
    if command == "analyze project":
        return result(generate(f"Explain the architecture of this project and suggest improvements.\n{project_text()}"))
    if command == "dependency map":
        return result(dependency_map())
    if command == "summarize code":
        return result(generate(f"Summarize this code.\n{code_of(arg)}"))
    if command == "analyze bugs":
        return result(generate(f"Find the bugs in this code.\n{code_of(arg)}"))
    if command == "improve code":
        return propose(arg, code_of(arg), "Improve this code without changing what it does.")
    if command == "fix bugs":
        return propose(arg, code_of(arg), "Fix the bugs in this code.")
    if command == "check syntax":
        try:
            ast.parse(code_of(arg))
        except (SyntaxError, ValueError) as error:
            return result(f"Syntax error: {error}")
        return result("Python syntax is valid.")
    if command == "backup":
        backup(arg)
        return result(f"Backup of {arg} created.")
    if command == "restore":
        require_saved(arg) if safe_path(arg).is_file() else None
        target = safe_path(arg)
        copy = BACKUPS / target.relative_to(WORKSPACE)
        if not copy.is_file():
            return result("No backup exists for that file.")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(copy.read_text(encoding="utf-8"), encoding="utf-8")
        return result(f"Restored {arg}.", changed=True)
    if command == "multi agent":
        return result(multi_agent(arg))
    if command == "plan":
        return run_plan(arg, open_path, content)
    if command == "store memory":
        memory.store(arg)
        return result("Memory stored.")
    if command == "search memory":
        return result("\n\n".join(memory.search(arg)) or "No memories stored.")
    if command == "show history":
        return result(HISTORY.read_text(encoding="utf-8")[-4000:])
    if command == "calculate":
        return result(calculate(arg))
    if command == "time":
        return result(f"{datetime.datetime.now().astimezone():%d-%m-%Y %H:%M:%S %Z}")
    if command == "random number":
        return result(str(random.randint(1, 100)))
    if command == "echo":
        return result(arg)
    if command == "run python":
        require_saved(arg)
        return result(execute([sys.executable, str(safe_path(arg))])[1], changed=True)
    if command == "self heal":
        require_saved(arg)
        return self_heal(arg)
    if command == "run command":
        return result(execute(arg, shell=True)[1], changed=True)
    return result("Unknown command.")
