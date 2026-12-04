"""Gemini on Vertex AI: the one place LifeCall talks to a text model.

Replaces AgentHire's OpenAI calls (TextConversation._complete, the opening check and
the writers). Two kinds of call:

  stream_turn  one conversation turn, streamed, with function calling; returns the
               spoken text, the tool calls and the model's raw parts (Gemini 3 needs its
               thought signatures sent back with later turns, so the parts are kept as is)
  json         structured output against a JSON schema (opening check, verifier, parser)

The conversation history stays as chat-style dicts (system / user / assistant / tool),
the format the engine and evals use; `to_gemini` converts it per request.
"""

from __future__ import annotations

import json
import threading
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any

from backend.settings import Settings, get_settings

NOTE_PREFIX = "[Note for you only, never to be read aloud]\n"


@dataclass
class ToolCall:
    """A tool call in the shape the turn loop reads: id, function.name, function.arguments."""

    id: str
    name: str
    arguments: str

    @property
    def function(self) -> SimpleNamespace:
        return SimpleNamespace(name=self.name, arguments=self.arguments)


@dataclass
class TurnResult:
    content: str | None
    tool_calls: list[ToolCall] | None
    raw_parts: list[Any] = field(default_factory=list)
    usage: dict[str, int] = field(default_factory=dict)


# --- conversion ----------------------------------------------------------------

def _strip_unsupported(schema: Any) -> Any:
    """Drop JSON-schema keys Vertex function declarations do not need (OpenAI's `strict`
    style `additionalProperties: false`)."""
    if isinstance(schema, dict):
        return {k: _strip_unsupported(v) for k, v in schema.items() if k not in ("additionalProperties", "strict")}
    if isinstance(schema, list):
        return [_strip_unsupported(v) for v in schema]
    return schema


def function_declarations(tool_specs: Iterable[dict[str, Any]]) -> list[Any]:
    """OpenAI-style tool specs (from voice/engine/tools.py) as Gemini function declarations."""
    from google.genai import types

    declarations = []
    for spec in tool_specs:
        fn = spec.get("function", spec)
        declarations.append(types.FunctionDeclaration(
            name=fn["name"], description=fn.get("description", ""),
            parameters_json_schema=_strip_unsupported(fn.get("parameters") or {"type": "object", "properties": {}}),
        ))
    return declarations


def to_gemini(messages: list[dict[str, Any]]) -> tuple[str, list[Any]]:
    """Chat messages as (system_instruction, contents).

    The first system message becomes the system instruction. Later system messages
    (status notes, cues) become user text marked as a private note, because Gemini has
    no mid-conversation system role. Assistant turns are sent back with their raw parts
    when present, so thought signatures survive. Tool results become function responses.
    Consecutive plain-text user turns are merged into one."""
    from google.genai import types

    system, contents = "", []

    def add_user_text(text: str) -> None:
        last = contents[-1] if contents else None
        if last is not None and last.role == "user" and all(p.text is not None for p in last.parts):
            last.parts.append(types.Part(text=text))
        else:
            contents.append(types.Content(role="user", parts=[types.Part(text=text)]))

    for i, m in enumerate(messages):
        role = m["role"]
        if role == "system" and i == 0:
            system = m["content"]
        elif role == "system":
            add_user_text(NOTE_PREFIX + m["content"])
        elif role == "user":
            add_user_text(m["content"])
        elif role == "assistant":
            parts = list(m.get("_gemini_parts") or [])
            if not parts:
                if m.get("content"):
                    parts.append(types.Part(text=m["content"]))
                for call in m.get("tool_calls") or []:
                    parts.append(types.Part(function_call=types.FunctionCall(
                        id=call["id"], name=call["function"]["name"],
                        args=_parse(call["function"]["arguments"]))))
            if parts:
                contents.append(types.Content(role="model", parts=parts))
        elif role == "tool":
            part = types.Part(function_response=types.FunctionResponse(
                id=m.get("tool_call_id"), name=m.get("name", ""), response={"result": m["content"]}))
            last = contents[-1] if contents else None
            if last is not None and last.role == "user" and all(p.function_response for p in last.parts):
                last.parts.append(part)
            else:
                contents.append(types.Content(role="user", parts=[part]))
    return system, contents


def _parse(arguments: str | dict | None) -> dict[str, Any]:
    if isinstance(arguments, dict):
        return arguments
    try:
        return json.loads(arguments or "{}")
    except json.JSONDecodeError:
        return {}


# --- client --------------------------------------------------------------------

_CLIENTS: dict[tuple[str, str], Any] = {}
_CLIENTS_LOCK = threading.Lock()


def _client(project: str, location: str) -> Any:
    """One client per (project, location), shared by all threads. Built under a lock: with a
    bare lru_cache, threads starting together built duplicates, and a discarded duplicate
    closed the connection the others were using (regression run, 4 Dec)."""
    with _CLIENTS_LOCK:
        key = (project, location)
        if key not in _CLIENTS:
            from google import genai
            from google.genai import types

            # Retries: venue and phone-hotspot networks drop connections (AgentHire lesson).
            _CLIENTS[key] = genai.Client(
                vertexai=True, project=project or None, location=location,
                http_options=types.HttpOptions(retry_options=types.HttpRetryOptions(attempts=4)))
        return _CLIENTS[key]


class Gemini:
    """Gemini text models on Vertex AI, routed to the location that serves each model."""

    def __init__(self, settings: Settings | None = None):
        self.settings = settings or get_settings()

    def client_for(self, model: str) -> Any:
        return _client(self.settings.models.project, self.settings.models.location_for(model))

    def stream_turn(self, *, model: str, messages: list[dict[str, Any]], tools: list[dict[str, Any]],
                    on_text: Callable[[str], None] | None = None, thinking_level: str | None = None) -> TurnResult:
        """One streamed conversation turn with function calling (no automatic execution:
        the engine runs every tool itself, so its guards always apply)."""
        from google.genai import types

        system, contents = to_gemini(messages)
        config = types.GenerateContentConfig(
            system_instruction=system or None,
            tools=[types.Tool(function_declarations=function_declarations(tools))] if tools else None,
            tool_config=types.ToolConfig(function_calling_config=types.FunctionCallingConfig(mode="AUTO"))
            if tools else None,
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
            thinking_config=types.ThinkingConfig(thinking_level=thinking_level or self.settings.voice.thinking_level),
        )
        text: list[str] = []
        raw: list[Any] = []
        calls: list[ToolCall] = []
        usage: dict[str, int] = {}
        for chunk in self.client_for(model).models.generate_content_stream(model=model, contents=contents,
                                                                           config=config):
            if chunk.usage_metadata:
                usage = {k: v for k, v in chunk.usage_metadata.model_dump(exclude_none=True).items()
                         if isinstance(v, int)}
            for candidate in chunk.candidates or []:
                for part in (candidate.content.parts if candidate.content and candidate.content.parts else []):
                    raw.append(part)
                    if part.function_call:
                        fc = part.function_call
                        calls.append(ToolCall(id=fc.id or f"call_{len(calls) + 1}", name=fc.name or "",
                                              arguments=json.dumps(fc.args or {}, ensure_ascii=False)))
                    elif part.text and not part.thought:
                        text.append(part.text)
                        if on_text:
                            on_text(part.text)
        return TurnResult(content="".join(text) or None, tool_calls=calls or None, raw_parts=raw, usage=usage)

    def json(self, *, model: str, system: str, user: str | list[Any], schema: dict[str, Any] | type,
             thinking_level: str = "LOW") -> dict[str, Any]:
        """Structured output: a JSON object matching `schema` (a JSON schema dict or a
        Pydantic model class)."""
        from google.genai import types

        if isinstance(schema, dict):
            schema_kwargs = {"response_json_schema": _strip_unsupported(schema)}
        else:
            schema_kwargs = {"response_schema": schema}
        config = types.GenerateContentConfig(
            system_instruction=system, response_mime_type="application/json",
            thinking_config=types.ThinkingConfig(thinking_level=thinking_level), **schema_kwargs)
        response = self.client_for(model).models.generate_content(model=model, contents=user, config=config)
        return json.loads(response.text or "{}")
