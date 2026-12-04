"""No-network tests for the Gemini layer: message conversion, tool declarations, routing."""

from __future__ import annotations

from google.genai import types

from backend.llm import NOTE_PREFIX, function_declarations, to_gemini
from backend.settings import Models, load_settings


def test_first_system_message_becomes_the_instruction_and_later_ones_private_notes() -> None:
    system, contents = to_gemini([
        {"role": "system", "content": "You are an AI assistant."},
        {"role": "user", "content": "hello, blood bank"},
        {"role": "system", "content": "Status: still to find out units."},
    ])
    assert system == "You are an AI assistant."
    assert len(contents) == 1 and contents[0].role == "user"
    texts = [p.text for p in contents[0].parts]
    assert texts == ["hello, blood bank", NOTE_PREFIX + "Status: still to find out units."]


def test_assistant_raw_parts_are_sent_back_as_is() -> None:
    raw = [types.Part(text="Do you have O negative?", thought_signature=b"sig")]
    _, contents = to_gemini([
        {"role": "system", "content": "x"},
        {"role": "user", "content": "hello"},
        {"role": "assistant", "content": "ignored when raw parts exist", "_gemini_parts": raw},
    ])
    assert contents[-1].role == "model" and contents[-1].parts == raw


def test_tool_calls_and_results_round_trip() -> None:
    _, contents = to_gemini([
        {"role": "system", "content": "x"},
        {"role": "user", "content": "yes, three units"},
        {"role": "assistant", "content": "", "tool_calls": [
            {"id": "c1", "function": {"name": "record_fact", "arguments": '{"name": "units", "value": "3"}'}},
            {"id": "c2", "function": {"name": "set_outcome", "arguments": '{"outcome": "available"}'}}]},
        {"role": "tool", "tool_call_id": "c1", "name": "record_fact", "content": "Recorded units."},
        {"role": "tool", "tool_call_id": "c2", "name": "set_outcome", "content": "Outcome set to available."},
    ])
    model, results = contents[-2], contents[-1]
    assert [p.function_call.name for p in model.parts] == ["record_fact", "set_outcome"]
    assert model.parts[0].function_call.args == {"name": "units", "value": "3"}
    assert results.role == "user" and len(results.parts) == 2
    assert results.parts[1].function_response.response == {"result": "Outcome set to available."}


def test_tool_specs_become_declarations_without_openai_only_keys() -> None:
    spec = {"type": "function", "function": {"name": "end_conversation", "strict": True, "description": "End.",
            "parameters": {"type": "object", "properties": {"reason": {"type": "string"}},
                           "required": ["reason"], "additionalProperties": False}}}
    (declaration,) = function_declarations([spec])
    assert declaration.name == "end_conversation"
    assert "additionalProperties" not in declaration.parameters_json_schema


def test_each_model_goes_to_the_region_that_serves_it() -> None:
    models = Models()
    assert models.location_for("gemini-3.8-flash") == "global"
    assert models.location_for("gemini-3.8-live") == "asia-south1"
    assert models.location_for("gemini-3.5-flash-lite") == "asia-south1"
    assert models.location_for("gemini-3.5-transcribe-live") == "global"


def test_settings_default_to_test_mode_and_dev_agent_names(tmp_path, monkeypatch) -> None:
    for name in ("TEST_MODE", "AGENT_NAME", "VOICE_MODE"):
        monkeypatch.delenv(name, raising=False)
    settings = load_settings(env_path=tmp_path / "missing.env")
    assert settings.test_mode is True
    assert settings.agent_name == "lifecall-caller-dev"
    assert settings.voice.gender_for("te") == "female"
    assert settings.calls.time_cap_s == 180
