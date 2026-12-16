"""Google Gemini REST API adapter (with mock_llm support for test_end_to_end.py)."""
import json
import os
import urllib.error
import urllib.request
import uuid

from . import config

_CACHED_MODELS = None


class LLMError(Exception):
    pass


def _is_mock():
    return (config.LLM_API_KEY or "").strip() == "test"


def _api_key():
    if _is_mock():
        return "test"
    key = os.environ.get("GEMINI_API_KEY", "").strip().strip('"').strip("'")
    if key:
        return key
    alt = (config.LLM_API_KEY or "").strip().strip('"').strip("'")
    return alt if alt.startswith(("AIza", "AQ.")) else ""


def available():
    return bool(_api_key())


def _get_models(key):
    global _CACHED_MODELS
    if _CACHED_MODELS:
        return _CACHED_MODELS
    preferred = ["gemini-flash-latest", "gemini-flash-lite-latest", "gemini-3.8-flash", "gemini-3.5-flash-lite"]
    try:
        url = f"https://generativelanguage.googleapis.com/v1beta/models?key={key}"
        with urllib.request.urlopen(url, timeout=15) as r:
            data = json.loads(r.read().decode("utf-8"))
        avail = [
            m["name"].replace("models/", "")
            for m in data.get("models", [])
            if "generateContent" in m.get("supportedGenerationMethods", [])
            and "gemini" in m["name"].lower()
            and "image" not in m["name"].lower()
            and "tts" not in m["name"].lower()
            and "2.5" not in m["name"].lower()
        ]
        ordered = [m for m in preferred if m in avail] + [m for m in avail if m not in preferred]
        if ordered:
            _CACHED_MODELS = ordered
            return _CACHED_MODELS
    except Exception:
        pass
    return preferred


def _clean_schema(schema):
    if not isinstance(schema, dict):
        return {"type": "OBJECT"}
    out = {}
    for k, v in schema.items():
        if k in ("$schema", "additionalProperties", "default"):
            continue
        if k == "type" and isinstance(v, str):
            out[k] = v.upper()
        elif k == "properties" and isinstance(v, dict):
            out[k] = {pk: _clean_schema(pv) for pk, pv in v.items()}
        elif k == "items" and isinstance(v, dict):
            out[k] = _clean_schema(v)
        else:
            out[k] = v
    return out


def _to_gemini_contents(msgs):
    contents = []
    id_to_name = {}
    for m in msgs:
        role = "model" if m.get("role") == "assistant" else "user"
        raw_content = m.get("content", "")
        parts = []
        if isinstance(raw_content, str):
            if raw_content:
                parts.append({"text": raw_content})
        elif isinstance(raw_content, list):
            for block in raw_content:
                btype = block.get("type")
                if btype == "text" and block.get("text"):
                    parts.append({"text": block["text"]})
                elif btype == "tool_use":
                    id_to_name[block.get("id", "")] = block.get("name", "")
                    fc_part = {
                        "functionCall": {
                            "name": block.get("name", ""),
                            "args": block.get("input", {})
                        }
                    }
                    if block.get("thought_signature"):
                        fc_part["thoughtSignature"] = block["thought_signature"]
                    parts.append(fc_part)
                elif btype == "tool_result":
                    fname = id_to_name.get(block.get("tool_use_id", ""), "tool_fn")
                    res_val = block.get("content", "")
                    if not isinstance(res_val, str):
                        res_val = json.dumps(res_val)
                    parts.append({
                        "functionResponse": {
                            "name": fname,
                            "response": {"result": res_val}
                        }
                    })
        if parts:
            contents.append({"role": role, "parts": parts})
    return contents


def messages(system, msgs, tools=None, max_tokens=2500):
    """Calls local mock_llm during tests, or live Google Gemini generateContent in production."""
    if _is_mock():
        body = {"model": config.LLM_MODEL, "max_tokens": max_tokens, "system": system, "messages": msgs}
        if tools:
            body["tools"] = tools
        req = urllib.request.Request(
            config.LLM_BASE_URL + "/v1/messages", data=json.dumps(body).encode(), method="POST",
            headers={"content-type": "application/json", "x-api-key": "test", "anthropic-version": "2023-06-01"}
        )
        with urllib.request.urlopen(req, timeout=config.LLM_TIMEOUT) as r:
            return json.loads(r.read().decode())

    key = _api_key()
    if not key:
        raise LLMError("GEMINI_API_KEY is not set in .env")

    body = {
        "contents": _to_gemini_contents(msgs),
        "generationConfig": {"maxOutputTokens": max_tokens},
    }
    if system:
        body["systemInstruction"] = {"parts": [{"text": system}]}
    if tools:
        decls = []
        for t in tools:
            decls.append({
                "name": t["name"],
                "description": t.get("description", ""),
                "parameters": _clean_schema(t.get("input_schema", {"type": "object", "properties": {}}))
            })
        body["tools"] = [{"functionDeclarations": decls}]

    errors = []
    for model_name in _get_models(key)[:4]:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent?key={key}"
        req = urllib.request.Request(
            url, data=json.dumps(body).encode("utf-8"), method="POST",
            headers={"content-type": "application/json"}
        )
        try:
            with urllib.request.urlopen(req, timeout=config.LLM_TIMEOUT) as r:
                data = json.loads(r.read().decode("utf-8"))
            cand = (data.get("candidates") or [{}])[0]
            parts = (cand.get("content") or {}).get("parts") or []
            out_blocks = []
            stop_reason = "end_turn"
            for p in parts:
                if "text" in p:
                    out_blocks.append({"type": "text", "text": p["text"]})
                elif "functionCall" in p:
                    fc = p["functionCall"]
                    stop_reason = "tool_use"
                    tb = {
                        "type": "tool_use",
                        "id": f"toolu_{uuid.uuid4().hex[:12]}",
                        "name": fc.get("name", ""),
                        "input": fc.get("args") or {}
                    }
                    sig = p.get("thoughtSignature") or p.get("thought_signature")
                    if sig:
                        tb["thought_signature"] = sig
                    out_blocks.append(tb)
            return {"content": out_blocks, "stop_reason": stop_reason}
        except urllib.error.HTTPError as e:
            detail = e.read().decode(errors="replace")[:250]
            errors.append(f"{model_name} ({e.code}): {detail}")
            if e.code in (404, 429, 500, 503):
                continue
            raise LLMError(errors[-1])
        except Exception as e:
            errors.append(f"{model_name}: {e}")
            continue

    raise LLMError("Gemini failed: " + " | ".join(errors))


def text_of(resp):
    return "".join(b.get("text", "") for b in resp.get("content", []) if b.get("type") == "text").strip()


def json_complete(system, user, max_tokens=3000):
    """Ask for a JSON object and parse it (tolerates code fences / stray prose)."""
    resp = messages(system, [{"role": "user", "content": user}], max_tokens=max_tokens)
    raw = text_of(resp)
    start, end = raw.find("{"), raw.rfind("}")
    if start < 0 or end <= start:
        raise LLMError("Model did not return JSON")
    try:
        return json.loads(raw[start:end + 1])
    except json.JSONDecodeError as e:
        raise LLMError(f"Model returned invalid JSON: {e}")




