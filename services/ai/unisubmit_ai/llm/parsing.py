"""Reading a JSON object out of model output, tolerating Qwen's habits."""

import ast
import json
import re
from typing import Any


def parse_json_object(text: str) -> dict[str, Any] | None:
    raw = (text or "").strip()
    raw = re.sub(r"<think>.*?</think>", "", raw, flags=re.I | re.S).strip()
    raw = re.sub(r"^```(?:json)?\s*", "", raw, flags=re.I)
    raw = re.sub(r"\s*```$", "", raw)
    decoder = json.JSONDecoder()
    try:
        whole = json.loads(raw)
    except ValueError:
        whole = None
    else:
        return whole if isinstance(whole, dict) else None
    # Do not reinterpret a valid top-level array as its first nested object.
    if raw.startswith("["):
        return None
    for match in re.finditer(r"\{", raw):
        try:
            obj, _ = decoder.raw_decode(raw[match.start() :])
            if isinstance(obj, dict):
                return obj
        except ValueError:
            pass
    candidates = [raw]
    first = raw.find("{")
    last = raw.rfind("}")
    if first >= 0 and last > first:
        candidates.append(raw[first : last + 1])
    for cand in candidates:
        for variant in [cand, re.sub(r",\s*([}\]])", r"\1", cand)]:
            try:
                obj = json.loads(variant)
                if isinstance(obj, dict):
                    return obj
            except Exception:
                pass
            try:
                obj = ast.literal_eval(variant)
                if isinstance(obj, dict):
                    return obj
            except Exception:
                pass
    return None
