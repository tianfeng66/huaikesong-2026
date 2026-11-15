#!/usr/bin/env python3
"""Cut every Markdown document of the repo into sections -> kb.json (the project wiki Adam and the voice model search).
  python3 src/kb/build_kb.py [repo_root] [out.json]"""
import json, os, re, sys
root = sys.argv[1] if len(sys.argv) > 1 else "."
out = sys.argv[2] if len(sys.argv) > 2 else "src/ui/kb.json"
SKIP = (".git", "teleavatar-sim", "node_modules", "dist")
docs = []
for d, dirs, files in os.walk(root):
    dirs[:] = [x for x in dirs if x not in SKIP]
    for f in sorted(files):
        if f.endswith(".md"): docs.append(os.path.relpath(os.path.join(d, f), root))
secs = []
for doc in sorted(docs):
    text = open(os.path.join(root, doc), encoding="utf-8", errors="ignore").read()
    doc_title = next((l.lstrip("# ").strip() for l in text.splitlines() if l.startswith("# ")), doc)
    path, buf, incode = [doc_title], [], False

    def flush():
        body = "\n".join(buf).strip()
        if len(re.sub(r"\s", "", body)) >= 30:
            for k in range(0, len(body), 1500):          # long sections are cut so one hit stays readable
                secs.append({"id": len(secs), "doc": doc, "doc_title": doc_title, "title": " › ".join(path[-2:]) if len(path) > 1 else path[0], "text": body[k:k + 1500]})
        buf.clear()
    for line in text.splitlines():
        if line.strip().startswith("```"): incode = not incode
        m = None if incode else re.match(r"^(#{1,4})\s+(.*)", line)
        if m:
            flush(); lvl = len(m.group(1)); path[:] = path[:max(lvl - 1, 1)] + [m.group(2).strip()] if lvl > 1 else [m.group(2).strip()]
        else:
            buf.append(line)
    flush()
json.dump({"docs": [{"doc": d, "n": sum(1 for s in secs if s["doc"] == d), "title": next((s["doc_title"] for s in secs if s["doc"] == d), d)} for d in sorted(docs)], "sections": secs},
          open(out, "w", encoding="utf-8"), ensure_ascii=False)
print(f"{len(docs)} documents, {len(secs)} sections, {sum(len(s['text']) for s in secs)} chars -> {out}")
