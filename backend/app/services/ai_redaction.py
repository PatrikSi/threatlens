"""Deployment-only redaction at the shared chat-completions boundary.

Match decoded JSON fields, never their escape sequences. Preserve the exact
framing, field order and whitespace of the original request for budget checks.
"""
from __future__ import annotations

import json
from collections.abc import Iterator
from dataclasses import dataclass

from app.services.bounded_regex import MAX_REGEX_TEXT_CHARS, redact_regex_texts
from app.services.report_prompt_budget import estimate_message_tokens


@dataclass(frozen=True, slots=True)
class _Field:
    start: int
    end: int
    text: str
    encoded: bool = False
    protected: bool = False


def _fields(content: str, *, system: bool) -> Iterator[_Field]:
    if system or not content.lstrip().startswith(("{", "[", '"')):
        yield _Field(0, len(content), content)
        return
    # Application prompts encode user data as JSON. Validate the structure
    # before walking complete string and number tokens. Decoding the first
    # quote advances past every nested escape, including escaped quotes.
    json.loads(content)
    decoder = json.JSONDecoder()
    offset = 0
    while offset < len(content):
        if content[offset] == '"':
            value, end = decoder.raw_decode(content, offset)
            following = end
            while following < len(content) and content[following].isspace():
                following += 1
            key = content[following:following + 1] == ":"
            yield _Field(offset, end, value, encoded=True, protected=key)
            offset = end
        elif content[offset] in "-0123456789":
            _, end = decoder.raw_decode(content, offset)
            yield _Field(offset, end, content[offset:end], protected=True)
            offset = end
        else:
            offset += 1


def _render(content: str, fields: list[_Field], masked: Iterator[str]) -> str:
    pieces: list[str] = []
    offset = 0
    for field in fields:
        replacement = next(masked)
        if replacement == field.text:
            continue
        if field.protected:
            raise ValueError("A redaction matched a structured field name or numeric literal.")
        if field.encoded:
            replacement = json.dumps(replacement, ensure_ascii=content[field.start:field.end].isascii())
        pieces.extend((content[offset:field.start], replacement))
        offset = field.end
    pieces.append(content[offset:])
    return "".join(pieces)


def redact_messages(messages: list[dict[str, str]], patterns: tuple[str, ...]) -> list[dict[str, str]]:
    """Mask a copy, never the originals used for authorization and grounding."""
    if not patterns:
        return messages
    if len(messages) > 256 or any(
        set(message) != {"role", "content"} or message["role"] not in ("system", "user", "assistant")
        or not isinstance(message["content"], str)
        for message in messages
    ):
        raise ValueError("Unsupported redaction message shape.")
    if sum(len(message["content"]) for message in messages) > MAX_REGEX_TEXT_CHARS:
        raise ValueError("Redaction exceeds input budget.")
    plans: list[list[_Field]] = []
    texts: list[str] = []
    for message in messages:
        fields = []
        for field in _fields(message["content"], system=message["role"] == "system"):
            if len(texts) >= 50_000:
                raise ValueError("Redaction exceeds field budget.")
            fields.append(field)
            texts.append(field.text)
        plans.append(fields)
    masked = iter(redact_regex_texts(patterns, texts))
    output = [
        {"role": message["role"], "content": _render(message["content"], fields, masked)}
        for message, fields in zip(messages, plans, strict=True)
    ]
    if estimate_message_tokens(output) > estimate_message_tokens(messages):
        raise ValueError("Masked input exceeds the original token reservation.")
    return output
