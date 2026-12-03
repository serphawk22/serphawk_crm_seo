"""Plain text of a TipTap/ProseMirror JSON document (port of server/minutes/tiptap-text.ts).

One line per block, list/task items prefixed with "- ", hard breaks become newlines. Derived on the
server (never trusted from the client); feeds search and AI."""
from typing import Any, List

BLOCKS = frozenset({"paragraph", "heading", "blockquote", "codeBlock", "listItem", "taskItem", "horizontalRule"})
MAX_CHARS = 100_000


def tiptap_to_text(doc: Any, max_chars: int = MAX_CHARS) -> str:
    lines: List[str] = []
    state = {"current": "", "prefix": ""}

    def flush() -> None:
        if state["current"].strip():
            lines.append(state["current"].rstrip())
        state["current"] = ""

    def append(text: str) -> None:
        if not state["current"] and state["prefix"]:
            state["current"] = state["prefix"]
            state["prefix"] = ""
        state["current"] += text

    def walk(node: Any, depth: int) -> None:
        if not isinstance(node, dict) or depth > 50:
            return
        node_type = node.get("type")
        if node_type == "text":
            text = node.get("text")
            if isinstance(text, str):
                append(text)
            return
        if node_type == "hardBreak":
            append("\n")
            return
        is_block = isinstance(node_type, str) and node_type in BLOCKS
        if is_block:
            flush()
            if node_type in ("listItem", "taskItem"):
                state["prefix"] = "- "
        children = node.get("content")
        if isinstance(children, list):
            for child in children:
                walk(child, depth + 1)
        if is_block:
            flush()

    walk(doc, 0)
    flush()
    return "\n".join(lines)[:max_chars]
