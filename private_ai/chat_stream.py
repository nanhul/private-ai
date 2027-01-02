"""Read Ollama's newline-delimited chat stream without exposing reasoning fields."""
import json

from private_ai.runtime_status import record_generation


def merge_call(calls, indexed, fragment):
    function = fragment.get("function") or {}
    index = fragment.get("index", function.get("index"))
    if index is None or index not in indexed:
        call = {"function": {}}
        calls.append(call)
        if index is not None:
            indexed[index] = call
    else:
        call = indexed[index]
    target = call["function"]
    name = function.get("name")
    if name and name != target.get("name"):
        target["name"] = target.get("name", "") + name
    args = function.get("arguments")
    if isinstance(args, dict):
        target["arguments"] = {**(target.get("arguments") or {}), **args}
    elif isinstance(args, str):
        target["arguments"] = (target.get("arguments") or "") + args


async def model_events(client, payload):
    """Yield visible text events and one assembled message for tool handling."""
    content, calls, indexed = [], [], {}
    done = False
    async with client.stream("POST", "/api/chat", json={**payload, "stream": True}) as response:
        response.raise_for_status()
        async for line in response.aiter_lines():
            if not line:
                continue
            chunk = json.loads(line)
            if chunk.get("done") is True:
                record_generation(payload.get("model"), chunk)
            if chunk.get("error"):
                raise RuntimeError("Das lokale Modell hat einen Fehler gemeldet.")
            done = done or chunk.get("done") is True
            message = chunk.get("message") or {}
            fragments = message.get("tool_calls") or []
            if fragments and not calls:
                yield {"type": "reset"}
                yield {"type": "status", "message": "Werkzeuge werden verarbeitet …"}
            for fragment in fragments:
                merge_call(calls, indexed, fragment)
            text = message.get("content") or ""
            content.append(text)
            if text and not calls:
                yield {"type": "delta", "text": text}
    if not done:
        raise RuntimeError("Die Antwort des lokalen Modells wurde unterbrochen.")
    assembled = {"role": "assistant", "content": "".join(content)}
    if calls:
        assembled["tool_calls"] = calls
    yield {"type": "message", "message": assembled}
