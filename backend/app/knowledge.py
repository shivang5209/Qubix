"""Tiny keyword retrieval over the company's policy/FAQ markdown files.

Deliberately simple and transparent for the MVP; a vector index can replace it later.
"""
import re
from functools import lru_cache

from . import config

_WORD = re.compile(r"[a-z0-9]+")
_STOP = {"the", "a", "an", "is", "to", "of", "and", "or", "my", "i", "it", "be", "for", "in",
         "on", "but", "was", "where", "what", "our", "you", "your", "if", "by", "with", "not"}


def _tokens(text: str) -> set[str]:
    return {w for w in _WORD.findall(text.lower()) if w not in _STOP and len(w) > 2}


@lru_cache(maxsize=1)
def _sections() -> list[dict]:
    sections = []
    for path in sorted(config.KNOWLEDGE_DIR.glob("*.md")):
        current = None
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.startswith("## "):
                current = {"doc": path.name, "section": line[3:].strip(), "text": ""}
                sections.append(current)
            elif current is not None and line.strip():
                current["text"] += line.strip() + " "
    for s in sections:
        s["text"] = s["text"].strip()
        s["_tokens"] = _tokens(s["section"] + " " + s["text"])
    return sections


def search(query: str, k: int = 2) -> list[dict]:
    q = _tokens(query)
    scored = []
    for s in _sections():
        score = len(q & s["_tokens"])
        if score:
            scored.append((score, s))
    scored.sort(key=lambda x: -x[0])
    return [{"doc": s["doc"], "section": s["section"], "text": s["text"]} for _, s in scored[:k]]
