"""Small Valve KeyValues/VDF reader.

This intentionally implements only the subset needed for Steam metadata:
quoted strings, nested objects, duplicate keys, and // comments.  It has no
write support because this project never modifies Steam's configuration.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any


class VDFError(ValueError):
    pass


_OPEN = object()
_CLOSE = object()


def _tokens(text: str):
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch.isspace():
            i += 1
            continue
        if ch == "/" and i + 1 < n and text[i + 1] == "/":
            end = text.find("\n", i + 2)
            i = n if end < 0 else end + 1
            continue
        if ch in "{}":
            yield _OPEN if ch == "{" else _CLOSE
            i += 1
            continue
        if ch == '"':
            i += 1
            out: list[str] = []
            while i < n:
                ch = text[i]
                if ch == "\\" and i + 1 < n:
                    # Steam paths commonly contain escaped backslashes.  VDF does
                    # not use C-style expansion for ordinary characters, so keep
                    # the escaped character itself.
                    out.append(text[i + 1])
                    i += 2
                    continue
                if ch == '"':
                    i += 1
                    break
                out.append(ch)
                i += 1
            else:
                raise VDFError("unterminated quoted string")
            yield "".join(out)
            continue

        start = i
        while i < n and not text[i].isspace() and text[i] not in "{}":
            i += 1
        yield text[start:i]


def _add_key(obj: dict[str, Any], key: str, value: Any) -> None:
    if key not in obj:
        obj[key] = value
        return
    old = obj[key]
    if isinstance(old, list):
        old.append(value)
    else:
        obj[key] = [old, value]


def loads(text: str) -> dict[str, Any]:
    tokens = list(_tokens(text))

    def parse_object(index: int, nested: bool) -> tuple[dict[str, Any], int]:
        result: dict[str, Any] = {}
        while index < len(tokens):
            token = tokens[index]
            if token is _CLOSE:
                if not nested:
                    raise VDFError("unexpected closing brace")
                return result, index + 1
            if token is _OPEN:
                raise VDFError("unexpected opening brace")
            key = token
            index += 1
            if index >= len(tokens):
                raise VDFError(f"missing value for key {key!r}")
            if tokens[index] is _OPEN:
                value, index = parse_object(index + 1, True)
            else:
                value = tokens[index]
                if value is _OPEN or value is _CLOSE:
                    raise VDFError(f"missing value for key {key!r}")
                index += 1
            _add_key(result, key, value)
        if nested:
            raise VDFError("unterminated object")
        return result, index

    parsed, end = parse_object(0, False)
    if end != len(tokens):
        raise VDFError("trailing tokens")
    return parsed


def load(path: str | Path) -> dict[str, Any]:
    return loads(Path(path).read_text(encoding="utf-8", errors="replace"))


def get_ci(mapping: dict[str, Any], key: str, default: Any = None) -> Any:
    """Case-insensitive single-level lookup for Steam's inconsistent casing."""
    if key in mapping:
        return mapping[key]
    folded = key.casefold()
    for current, value in mapping.items():
        if current.casefold() == folded:
            return value
    return default


def find_key_ci(mapping: dict[str, Any], wanted: str) -> Any:
    """Recursively find the first value for a case-insensitive key name."""
    direct = get_ci(mapping, wanted, None)
    if direct is not None:
        return direct
    for value in mapping.values():
        if isinstance(value, dict):
            found = find_key_ci(value, wanted)
            if found is not None:
                return found
        elif isinstance(value, list):
            for item in value:
                if isinstance(item, dict):
                    found = find_key_ci(item, wanted)
                    if found is not None:
                        return found
    return None
