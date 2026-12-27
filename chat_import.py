"""Reads ChatGPT and Claude data exports (a .zip or the conversations.json inside it) into plain chats.

Only the conversation text is kept. Images, files, account email and phone number are never read.
"""
import json
import re
import zipfile
from datetime import datetime

MAX_JSON = 400 * 1024 * 1024   # largest conversations file we will open
MAX_CHATS = 300                # newest chats kept from one import
MAX_MSGS = 120                 # newest messages kept per chat
MAX_TEXT = 20000               # characters kept per message
MAX_TOTAL = 40 * 1024 * 1024   # characters kept in one import

_CONV_NAME = re.compile(r"^conversations(-\d+)?\.json$", re.I)


class ImportError_(Exception):
    pass


def _t(x):
    return x.strip() if isinstance(x, str) else ""


def _iso(s):
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00")).timestamp()
    except Exception:
        return 0.0


def _num(x):
    return float(x) if isinstance(x, (int, float)) else 0.0


def _gpt_text(content):
    if not isinstance(content, dict) or content.get("content_type") not in ("text", "multimodal_text"):
        return ""
    parts = content.get("parts")
    if not isinstance(parts, list):
        return ""
    return "\n".join(p for p in parts if isinstance(p, str)).strip()


def from_chatgpt(conv):
    mapping = conv.get("mapping")
    if not isinstance(mapping, dict) or not mapping:
        return None
    chain, seen, node = [], set(), conv.get("current_node")
    while isinstance(node, str) and node in mapping and node not in seen:
        seen.add(node)
        chain.append(mapping[node])
        node = mapping[node].get("parent")
    if chain:
        chain.reverse()
    else:  # no usable current_node: use every message in time order
        chain = sorted((n for n in mapping.values() if isinstance(n, dict)), key=lambda n: _num((n.get("message") or {}).get("create_time")))
    msgs = []
    for n in chain:
        m = n.get("message") if isinstance(n, dict) else None
        if not isinstance(m, dict):
            continue
        role = (m.get("author") or {}).get("role")
        if role not in ("user", "assistant") or m.get("recipient", "all") != "all":
            continue
        if (m.get("metadata") or {}).get("is_visually_hidden_from_conversation"):
            continue
        text = _gpt_text(m.get("content"))
        if text:
            msgs.append({"role": role, "content": text, "time": _num(m.get("create_time"))})
    if not msgs:
        return None
    return {"src": "chatgpt:" + _t(conv.get("conversation_id") or conv.get("id")), "title": _t(conv.get("title")),
            "time": _num(conv.get("update_time") or conv.get("create_time")), "msgs": msgs}


def from_claude(conv):
    raw = conv.get("chat_messages")
    if not isinstance(raw, list):
        return None
    msgs = []
    for m in raw:
        if not isinstance(m, dict):
            continue
        role = {"human": "user", "assistant": "assistant"}.get(m.get("sender"))
        if not role:
            continue
        text = _t(m.get("text"))
        if not text and isinstance(m.get("content"), list):
            text = "\n".join(_t(b.get("text")) for b in m["content"] if isinstance(b, dict) and b.get("type") == "text").strip()
        if role == "user":
            names = [_t(f.get("file_name")) for f in (m.get("attachments") or []) + (m.get("files") or []) if isinstance(f, dict)]
            names = [n for n in names if n]
            if names:
                text = (text + "\n" if text else "") + "(attached: " + ", ".join(names[:5]) + ")"
        if text:
            msgs.append({"role": role, "content": text, "time": _iso(m.get("created_at"))})
    if not msgs:
        return None
    return {"src": "claude:" + _t(conv.get("uuid")), "title": _t(conv.get("name")),
            "time": _iso(conv.get("updated_at") or conv.get("created_at")), "msgs": msgs}


def _load_json(raw):
    try:
        return json.loads(raw)
    except Exception:
        raise ImportError_("That file is not a chat export. Choose the .zip you downloaded, or its conversations.json.")


def parse(path):
    """Returns {"source": "ChatGPT"|"Claude", "chats": [...], "name": str}. Raises ImportError_ with a plain message."""
    blobs, users = [], None
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as z:
            for i in z.infolist():
                base = i.filename.replace("\\", "/").rsplit("/", 1)[-1]
                if i.is_dir() or i.file_size > MAX_JSON:
                    continue
                if _CONV_NAME.match(base):
                    blobs.append(_load_json(z.read(i)))
                elif base.lower() == "users.json":
                    try:
                        users = json.loads(z.read(i))
                    except Exception:
                        users = None
        if not blobs:
            raise ImportError_("I could not find conversations.json in that zip. Use the export from ChatGPT or Claude.")
    else:
        import os
        if os.path.getsize(path) > MAX_JSON:
            raise ImportError_("That file is too large.")
        with open(path, "rb") as f:
            blobs.append(_load_json(f.read()))
    convs = [c for b in blobs if isinstance(b, list) for c in b if isinstance(c, dict)]
    if any("mapping" in c for c in convs[:50]):
        source, conv_fn = "ChatGPT", from_chatgpt
    elif any("chat_messages" in c for c in convs[:50]):
        source, conv_fn = "Claude", from_claude
    else:
        raise ImportError_("That does not look like a ChatGPT or Claude export.")
    chats = []
    for c in convs:
        r = conv_fn(c)
        if r:
            chats.append(r)
    chats.sort(key=lambda c: -c["time"])
    out, total = [], 0
    for c in chats[:MAX_CHATS]:
        msgs = c["msgs"][-MAX_MSGS:]
        for m in msgs:
            m["content"] = m["content"][:MAX_TEXT]
            total += len(m["content"])
        if total > MAX_TOTAL:
            break
        c["msgs"] = msgs
        c["title"] = " ".join(c["title"].split())[:80] or " ".join(msgs[0]["content"].split())[:48]
        out.append(c)
    name = ""
    if source == "Claude" and isinstance(users, list) and users and isinstance(users[0], dict):
        name = " ".join(_t(users[0].get("full_name")).split())[:40]
    return {"source": source, "chats": out, "name": name, "found": len(chats)}
