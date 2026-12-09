#!/usr/bin/env python3
"""render_transcript.py: render a Claude Code session transcript (.jsonl or .jsonl.gz) as readable Markdown.

Usage: render_transcript.py <session.jsonl[.gz]> <out.md> [--title TITLE]

Keeps the user's messages and the assistant's text in full; tool calls appear as one line each (tool name plus a
shortened input), tool results as their first lines. Thinking blocks and harness metadata are left out.
"""
import argparse
import gzip
import json


def shorten(text, n):
    text = " ".join(str(text).split())
    return text if len(text) <= n else text[:n] + " …"


def tool_input_summary(name, inp):
    if not isinstance(inp, dict):
        return shorten(inp, 200)
    for key in ("command", "file_path", "pattern", "prompt", "description", "query", "url"):
        if key in inp:
            return shorten(inp[key], 300)
    return shorten(json.dumps(inp), 200)


def result_text(content):
    if isinstance(content, str):
        return content
    parts = []
    for c in content or []:
        if isinstance(c, dict) and c.get("type") == "text":
            parts.append(c.get("text", ""))
        elif isinstance(c, dict) and c.get("type") == "image":
            parts.append("[image]")
    return "\n".join(parts)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("transcript")
    ap.add_argument("out")
    ap.add_argument("--title", default="")
    args = ap.parse_args()
    opener = gzip.open if args.transcript.endswith(".gz") else open
    out = [f"# {args.title or args.transcript}\n"]
    for line in opener(args.transcript, "rt", errors="replace"):
        try:
            e = json.loads(line)
        except ValueError:
            continue
        kind = e.get("type")
        msg = e.get("message") or {}
        content = msg.get("content")
        stamp = (e.get("timestamp") or "")[:16].replace("T", " ")
        if kind == "user":
            if isinstance(content, str):
                if content.startswith("<") and "command-name" not in content:
                    continue  # harness metadata (system reminders, caveats)
                out.append(f"\n## User ({stamp})\n\n{content.strip()}\n")
                continue
            for c in content or []:
                if c.get("type") == "text" and not c.get("text", "").startswith("<"):
                    out.append(f"\n## User ({stamp})\n\n{c['text'].strip()}\n")
                elif c.get("type") == "tool_result":
                    text = result_text(c.get("content"))
                    lines = [l for l in text.splitlines() if l.strip()][:6]
                    if lines:
                        out.append("\n".join("    > " + shorten(l, 200) for l in lines) + "\n")
        elif kind == "assistant":
            for c in content if isinstance(content, list) else []:
                if c.get("type") == "text" and c.get("text", "").strip():
                    out.append(f"\n**Assistant ({stamp}):** {c['text'].strip()}\n")
                elif c.get("type") == "tool_use":
                    out.append(f"\n- `{c.get('name')}`: {tool_input_summary(c.get('name'), c.get('input'))}\n")
    with open(args.out, "w") as f:
        f.write("".join(out))


if __name__ == "__main__":
    main()
