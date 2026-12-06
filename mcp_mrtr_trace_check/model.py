import json
from typing import Any, Dict, List, NamedTuple, Optional, Tuple

from . import rules


class Obj(dict):
    """A JSON object that remembers keys that appeared more than once."""

    def __init__(self) -> None:
        super().__init__()
        self.dups: List[str] = []


class Entry(NamedTuple):
    n: int
    side: str
    msg: Obj
    headers: Optional[Obj]


class Pair(NamedTuple):
    request: Entry
    response: Entry


def hook(pairs: List[Tuple[str, Any]]) -> Obj:
    out = Obj()
    for key, value in pairs:
        if key in out:
            out.dups.append(key)
        out[key] = value
    return out


def show(text: str, limit: int = 40) -> str:
    out = "".join(c if " " <= c <= "~" else "?" for c in text)
    return out if len(out) <= limit else out[:limit] + "..."


def dig(value: Any, *path: str) -> Any:
    for key in path:
        if not isinstance(value, dict) or key not in value:
            return None
        value = value[key]
    return value


def idkey(value: Any) -> Tuple[str, Any]:
    return type(value).__name__, value


def parse_entries(blob: bytes) -> Tuple[Optional[List[Entry]], Optional[str]]:
    if len(blob) > rules.MAX_BYTES:
        return None, "input is too large (limit is %d bytes)" % rules.MAX_BYTES
    try:
        doc = json.loads(blob.decode("utf-8"), object_pairs_hook=hook)
    except (ValueError, RecursionError):
        return None, "not JSON"
    if not isinstance(doc, list):
        return None, "the top level must be a JSON array of entries"
    entries: List[Entry] = []
    for n, item in enumerate(doc, 1):
        if not isinstance(item, Obj) or item.get("from") not in ("client", "server") or not isinstance(item.get("message"), Obj):
            return None, 'entry %d must be an object with "from" ("client" or "server") and a "message" object' % n
        headers = item.get("headers")
        if headers is not None and not isinstance(headers, Obj):
            return None, 'entry %d: "headers" must be an object' % n
        entries.append(Entry(n, item["from"], item["message"], headers))
    return entries, None


def pair_up(entries: List[Entry]) -> List[Pair]:
    """Match each server response to the nearest earlier unanswered client request with the same id."""
    pending: List[Entry] = []
    pairs: List[Pair] = []
    for entry in entries:
        msg = entry.msg
        if entry.side == "client" and "method" in msg and "id" in msg:
            pending.append(entry)
        elif entry.side == "server" and "id" in msg and ("result" in msg or "error" in msg):
            for i in range(len(pending) - 1, -1, -1):
                if idkey(pending[i].msg["id"]) == idkey(msg["id"]):
                    pairs.append(Pair(pending.pop(i), entry))
                    break
    return pairs


def declared_versions(entries: List[Entry]) -> List[Any]:
    found: List[Any] = []
    for entry in entries:
        if entry.side == "client" and "method" in entry.msg:
            version = dig(entry.msg, "params", "_meta", rules.VERSION_KEY)
            if version is not None:
                found.append(version)
    return found


def capabilities(request: Entry) -> Dict[str, Any]:
    caps = dig(request.msg, "params", "_meta", rules.CAPS_KEY)
    return caps if isinstance(caps, dict) else {}
