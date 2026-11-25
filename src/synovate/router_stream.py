import json
import re

from .gateway import ProviderError


class RouterStream:
    def __init__(self):
        self.buffer = bytearray()
        self.data_lines = []
        self.text = []
        self.usage = {}
        self.generation_id = ""
        self.finish_reason = None
        self.refused = False
        self.error = None
        self.done = False
        self.model = ""
        self.provider = ""

    def feed(self, chunk):
        self.buffer.extend(chunk)
        while (end := self.buffer.find(b"\n")) >= 0:
            line = bytes(self.buffer[:end]).rstrip(b"\r")
            del self.buffer[: end + 1]
            if line.startswith(b"data:"):
                self.data_lines.append(line[5:].removeprefix(b" "))
            elif not line and self.data_lines:
                self.event(b"\n".join(self.data_lines))
                self.data_lines.clear()
                if self.done or self.error:
                    return

    def event(self, raw):
        if raw.strip() == b"[DONE]":
            self.done = True
            return
        try:
            event = json.loads(raw)
        except (ValueError, UnicodeError):
            raise self.interrupted("The response stream sent invalid JSON.") from None
        if not isinstance(event, dict):
            raise self.interrupted("The response stream sent an invalid event.")
        identifier = event.get("id")
        for field in ("model", "provider"):
            if isinstance(event.get(field), str):
                setattr(self, field, event[field])
        if isinstance(identifier, str) and re.fullmatch(r"gen-[A-Za-z0-9_-]{1,120}", identifier):
            self.generation_id = identifier
        if isinstance(event.get("usage"), dict):
            self.usage.update(event["usage"])
        if event.get("error"):
            self.error = event["error"]
            return
        choices = event.get("choices", [])
        if choices is None:
            choices = []
        if not isinstance(choices, list):
            raise self.interrupted("OpenRouter sent an invalid choices event.")
        for choice in choices:
            if not isinstance(choice, dict):
                raise self.interrupted("OpenRouter sent an invalid choice.")
            delta = choice.get("delta")
            finish = choice.get("finish_reason")
            if (delta is not None and not isinstance(delta, dict)) or (
                finish is not None and not isinstance(finish, str)
            ):
                raise self.interrupted("OpenRouter sent an invalid generation event.")
            delta = delta or {}
            content = delta.get("content")
            if content is not None and not isinstance(content, str):
                raise self.interrupted("OpenRouter sent an invalid content chunk.")
            if content:
                self.text.append(content)
            self.refused |= bool(delta.get("refusal"))
            self.finish_reason = finish or self.finish_reason

    def interrupted(self, detail):
        if self.generation_id:
            detail += f" OpenRouter generation ID {self.generation_id}."
        return ProviderError("transport_timeout", detail=detail)

    def result(self):
        if self.error:
            return {"error": self.error, "usage": self.usage}
        if not self.done or not self.finish_reason:
            raise self.interrupted("OpenRouter closed the response before generation finished.")
        return {
            "id": self.generation_id,
            "model": self.model,
            "provider": self.provider,
            "usage": self.usage,
            "choices": [
                {
                    "finish_reason": self.finish_reason,
                    "message": {"content": "".join(self.text), "refusal": self.refused},
                }
            ],
        }
