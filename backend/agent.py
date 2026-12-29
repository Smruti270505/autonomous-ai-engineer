"""Chat commands. A command must be at the START of the message.

This is the multi-user version: commands that run code are turned off, because
they would let one user reach the server and other people's data.
"""
import ast
import datetime
import operator
import random
import re

from fastapi import HTTPException

import memory
from core import generate, provider
from store import clean_path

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
}
ALIASES = {
    "what tools": "help", "available tools": "help", "create a file": "create file",
    "read code": "read file", "debug file": "fix bugs", "what is the time": "time",
    "backup file": "backup", "restore backup": "restore",
}
DISABLED = ("run python", "self heal", "run command")
# How many AI requests each command uses from the daily limit.
AI_COST = {"update file": 1, "analyze project": 1, "summarize code": 1, "analyze bugs": 1,
           "improve code": 1, "fix bugs": 1, "multi agent": 4, "plan": 1}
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
    names = {**{c: c for c in (*COMMANDS, *DISABLED)}, **ALIASES}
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


def project_text(user) -> str:
    # Groq's free plan allows far fewer tokens per minute.
    budget = 18_000 if provider() == "groq" else 60_000
    chunks = []
    for name, content in user.all_files():
        chunk = f"### {name}\n{content[:8000]}\n"
        if len(chunk) > budget:
            break
        budget -= len(chunk)
        chunks.append(chunk)
    return "".join(chunks) or "(empty project)"


def dependency_map(user) -> str:
    lines = []
    for name, content in user.all_files():
        if not name.endswith(".py"):
            continue
        try:
            tree = ast.parse(content)
        except (SyntaxError, ValueError):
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


def multi_agent(task: str) -> str:
    plan = generate(f"You are a planning agent. Write a short step-by-step plan.\nTask: {task}")
    code = generate(f"You are a coding agent. Implement this plan.\nTask: {task}\nPlan:\n{plan}")
    review = generate(f"You are a code reviewer. Review this solution for bugs and gaps.\nTask: {task}\n{code}")
    final = generate(f"You are a coding agent. Improve your solution using the review.\nTask: {task}\n"
                     f"Solution:\n{code}\nReview:\n{review}")
    return f"=== PLAN ===\n{plan}\n\n=== REVIEW ===\n{review}\n\n=== FINAL CODE ===\n{final}"


def run_plan(user, task: str, open_path: str | None, content: str | None) -> dict:
    catalog = "\n".join(f"- {COMMANDS[c]}" for c in sorted(PLAN_SAFE))
    out = generate(
        f"Break the task into at most 5 commands, written exactly like these examples:\n{catalog}\n"
        f"Files: {user.files()[:100]}\nTask: {task}",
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
            done = run(user, *step, open_path, content)
            changed = changed or done["changed"]
            logs.append(f"> {line}\n{done['reply']}")
        except HTTPException as error:
            logs.append(f"> {line}\nFailed: {error.detail}")
    return result("\n\n".join(logs) or "No steps were planned.", changed=changed)


def run(user, command: str, arg: str, open_path: str | None = None, content: str | None = None) -> dict:
    if command in DISABLED:
        return result("To run a program, open the file and press the Run button. Server commands are turned off.")
    if command in AI_COST:
        user.charge(AI_COST[command])
    user.log(f"{datetime.datetime.now(datetime.timezone.utc):%Y-%m-%d %H:%M} UTC  {command} {arg}".strip())

    def code_of(path: str) -> str:
        # Prefer what is in the editor, even if not saved yet.
        if path == open_path and content is not None:
            return content
        return user.read(path)

    def require_saved(path: str) -> None:
        if path == open_path and content is not None and content != user.find(path):
            raise HTTPException(409, "Save the file first.")

    if command == "help":
        return result("\n".join(f"{name}  →  {usage}" for name, usage in COMMANDS.items()))
    if command == "create file":
        # Accepts "app.py" and also "named hello.c and write a hello world program".
        words = re.sub(r"^(with\s+)?((named|called)\s+)?((with|as)\s+)?", "", arg, flags=re.IGNORECASE).split(maxsplit=1)
        if not words:
            return result("Say the file name, for example: create file app.py")
        name, wanted = words[0].strip("\"'`,:"), words[1] if len(words) > 1 else ""
        if user.find(name) is not None:
            return result("That file already exists.")
        text = ""
        if wanted:
            user.charge()
            text = generate(f"Write the complete contents of the file {name}. Request: {wanted}\n"
                            "Put only the file contents in new_content, without markdown fences.",
                            schema=CODE_SCHEMA)["new_content"]
        user.write(name, text)
        return result(f"Created {name}. Click it in the Explorer to open it.", changed=True)
    if command == "read file":
        return result(code_of(arg))
    if command == "update file":
        name, _, instruction = arg.partition(" ")
        if not instruction:
            return result("Say what to change, for example: update file app.py add a main function")
        return propose(name, code_of(name), instruction)
    if command == "delete file":
        require_saved(arg)
        user.backup(arg)
        user.delete(arg)
        return result(f"Deleted {arg}. To undo, type: restore {arg}", changed=True)
    if command == "rename file":
        names = arg.split()
        if len(names) != 2:
            return result("Use: rename file old.py new.py")
        require_saved(names[0])
        old, new = names
        if user.find(old) is None or user.find(new) is not None:
            return result("The old file must exist and the new name must be free.")
        user.rename(old, new)
        return result(f"Renamed {old} to {new}.", changed=True)
    if command in ("list files", "scan project"):
        return result("\n".join(user.files()) or "No files.")
    if command == "directory info":
        files = user.all_files()
        return result(f"{len(files)} files, {sum(len(c.encode()) for _, c in files)} bytes.")
    if command == "analyze project":
        return result(generate(f"Explain the architecture of this project and suggest improvements.\n{project_text(user)}"))
    if command == "dependency map":
        return result(dependency_map(user))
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
        user.backup(arg)
        return result(f"Backup of {arg} created.")
    if command == "restore":
        if user.find(arg) is not None:
            require_saved(arg)
        copy = user.find(arg, "backups")
        if copy is None:
            return result("No backup exists for that file.")
        user.write(clean_path(arg), copy)
        return result(f"Restored {arg}.", changed=True)
    if command == "multi agent":
        return result(multi_agent(arg))
    if command == "plan":
        return run_plan(user, arg, open_path, content)
    if command == "store memory":
        memory.store(user, arg)
        return result("Memory stored.")
    if command == "search memory":
        return result("\n\n".join(memory.search(user, arg)) or "Nothing found.")
    if command == "show history":
        return result("\n".join(user.history()))
    if command == "calculate":
        return result(calculate(arg))
    if command == "time":
        return result(f"{datetime.datetime.now(datetime.timezone.utc):%d-%m-%Y %H:%M} UTC")
    if command == "random number":
        return result(str(random.randint(1, 100)))
    if command == "echo":
        return result(arg)
    return result("Unknown command.")
