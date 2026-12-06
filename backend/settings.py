"""Settings for LifeCall.

Adapted from AgentHire's `backend/settings.py`. Product rules come from config.yaml;
secrets and deployment values come from the environment (.env on a laptop, Secret
Manager on the VM). Nothing else in the code base reads either; everything asks for
`get_settings()`.
"""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Literal

import yaml
from dotenv import load_dotenv
from pydantic import BaseModel, Field, model_validator

ROOT = Path(__file__).resolve().parent.parent


class CallRules(BaseModel):
    time_cap_s: int
    wrap_up_s: int
    ring_timeout_s: int
    retry_after_s: int
    agent_join_timeout_s: int
    room_margin_s: int = 60  # a call's room lives time_cap_s + this (backend/calls.py)
    max_per_request: int = 8  # calls one request may place, retries included (backend/guardrails.py)


class VoiceOption(BaseModel):
    provider: str
    name: str = ""
    gender: Literal["male", "female"]


class VoiceSettings(BaseModel):
    default_language: str = "te"
    thinking_level: str = "LOW"
    voices: dict[str, VoiceOption]
    language_voice: dict[str, str]
    # Gemini Live voice by gender, used when a language's voice names none.
    live_fallback: dict[Literal["male", "female"], str]
    # Noise filter on the other side's audio before Gemini hears it (LiveKit's Krisp-based
    # BVCTelephony, as in AgentHire and SevaMitra). Phone calls only.
    noise_cancellation: Literal["telephony", "none"] = "telephony"
    # Gemini Live voices for simulated blood banks, by the persona's gender (voice/facility_worker.py).
    simulated_voices: dict[Literal["male", "female"], str] = Field(default_factory=lambda: {"female": "Kore",
                                                                                          "male": "Charon"})
    # How Gemini Live runs tools (voice/worker.py live_model).
    live_tool_behaviour: Literal["non_blocking", "blocking"] = "non_blocking"

    @model_validator(mode="after")
    def _every_language_has_a_known_voice(self) -> "VoiceSettings":
        for language, name in self.language_voice.items():
            if name not in self.voices:
                raise ValueError(f"language {language!r} uses voice {name!r}, which is not in voice.voices")
        return self

    def voice_for(self, language: str) -> tuple[str, VoiceOption]:
        name = self.language_voice[language]
        return name, self.voices[name]

    def gender_for(self, language: str) -> str:
        return self.voice_for(language)[1].gender


class PhoneTurnTaking(BaseModel):
    min_endpointing_seconds: float
    max_endpointing_seconds: float
    min_interruption_seconds: float
    min_interruption_words: int
    greeting_delay_seconds: float


class LiveCallTimings(BaseModel):
    """When the Gemini Live caller does things on a phone call (config.yaml turn_taking.live)."""

    join_wait_s: float
    answer_wait_s: float
    hello_wait_s: float
    opening_self_start_s: float
    quote_wait_s: float
    quote_poll_s: float
    end_quiet_s: float
    end_max_wait_s: float
    goodbye_wait_s: float
    last_words_s: float
    session_close_s: float
    goodbye_word_wait_s: float
    unanswered_wait_s: float
    no_reply_s: float
    goodbye_hang_up_s: float


class TurnTaking(BaseModel):
    phone: PhoneTurnTaking
    live: LiveCallTimings
    unclear_turns_before_ending: int
    dead_air_seconds: float
    silence_seconds: float
    silence_prompts_before_ending: int


class Models(BaseModel):
    """Gemini model IDs and the Vertex location that serves each (TECH_STACK.md, section 4)."""

    project: str = ""
    conversation: str = "gemini-3.8-flash"
    writer: str = "gemini-3.8-flash"
    orchestrator: str = "gemini-3.8-flash"
    live: str = "gemini-3.8-live"
    transcribe: str = "gemini-3.5-transcribe-live"
    lite: str = "gemini-3.5-flash-lite"
    flash_location: str = "global"
    lite_location: str = "asia-south1"
    live_location: str = "asia-south1"
    transcribe_location: str = "global"

    def location_for(self, model: str) -> str:
        """Where a model is served. Probed on 4 Dec: Flash and transcribe-live only on
        global; Live and Flash-Lite in asia-south1."""
        if model == self.live:
            return self.live_location
        if model == self.transcribe:
            return self.transcribe_location
        if "flash-lite" in model:
            return self.lite_location
        return self.flash_location


class Secrets(BaseModel):
    """Keys and deployment-specific values, all from the environment."""

    livekit_url: str = ""
    livekit_api_key: str = ""
    livekit_api_secret: str = ""
    livekit_sip_outbound_trunk_id: str = ""
    twilio_account_sid: str = ""
    twilio_auth_token: str = ""
    twilio_phone_number: str = ""
    google_maps_api_key: str = ""
    eka_client_id: str = ""
    eka_client_secret: str = ""
    sarvam_api_key: str = ""
    # Shared secrets for the workers and the deployed agent. Empty means no check,
    # which is fine on a laptop; the VM always sets them.
    internal_api_token: str = ""
    agent_api_token: str = ""


class Settings(BaseModel):
    calls: CallRules
    voice: VoiceSettings
    turn_taking: TurnTaking
    models: Models
    secrets: Secrets
    raw: dict = Field(default_factory=dict, description="The rest of config.yaml, read by each module")
    voice_mode: Literal["live", "cascade"] = "live"
    agent_runtime: Literal["local", "agent_engine"] = "local"
    agent_name: str = "lifecall-caller-dev"
    facility_agent_name: str = "lifecall-facility-dev"
    intake_agent_name: str = "lifecall-intake-dev"
    test_mode: bool = True
    # Unlocks the test-mode switch in the console. Empty means the switch is locked.
    test_mode_pin: str = ""
    allowed_numbers: list[str] = Field(default_factory=list)
    demo_route_phone: str = ""
    # Where the workers post call.line / call.fact events (the API on the same VM).
    internal_api_url: str = "http://127.0.0.1:8000"


def _env_flag(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None or value.strip() == "":
        return default
    return value.strip().lower() in ("1", "true", "yes", "on")


def _env(name: str, default: str) -> str:
    value = os.getenv(name, "").split("#", 1)[0].strip()
    return value or default


def load_settings(config_path: Path | None = None, env_path: Path | None = None) -> Settings:
    """Build settings from config.yaml and the environment. Tests pass their own paths."""
    load_dotenv(env_path or ROOT / ".env")
    rules = yaml.safe_load((config_path or ROOT / "config.yaml").read_text(encoding="utf-8"))

    secrets = Secrets(**{name: _env(name.upper(), "") for name in Secrets.model_fields})
    defaults = Models()
    models = Models(
        project=_env("GOOGLE_CLOUD_PROJECT", ""),
        conversation=_env("LLM_MODEL_CONVERSATION", defaults.conversation),
        writer=_env("LLM_MODEL_WRITER", defaults.writer),
        orchestrator=_env("LLM_MODEL_ORCHESTRATOR", defaults.orchestrator),
        live=_env("LIVE_MODEL", defaults.live),
        transcribe=_env("TRANSCRIBE_MODEL", defaults.transcribe),
        lite=_env("LITE_MODEL", defaults.lite),
        flash_location=_env("FLASH_LOCATION", defaults.flash_location),
        lite_location=_env("LITE_LOCATION", defaults.lite_location),
        live_location=_env("LIVE_LOCATION", defaults.live_location),
        transcribe_location=_env("TRANSCRIBE_LOCATION", defaults.transcribe_location),
    )
    allowed = [n.strip() for n in _env("ALLOWED_NUMBERS", "").split(",") if n.strip()]

    return Settings(
        calls=rules["calls"],
        voice=rules["voice"],
        turn_taking=rules["turn_taking"],
        models=models,
        secrets=secrets,
        raw=rules,
        voice_mode=_env("VOICE_MODE", "live"),
        agent_runtime=_env("AGENT_RUNTIME", "local"),
        # A laptop and the VM register their workers under different names, so they never
        # take each other's calls (AgentHire pattern).
        agent_name=_env("AGENT_NAME", "lifecall-caller-dev"),
        facility_agent_name=_env("FACILITY_AGENT_NAME", "lifecall-facility-dev"),
        intake_agent_name=_env("INTAKE_AGENT_NAME", "lifecall-intake-dev"),
        # Test mode is on unless switched off explicitly, so a missing setting can never
        # lead to dialling a real facility.
        test_mode=_env_flag("TEST_MODE", default=True),
        test_mode_pin=_env("TEST_MODE_PIN", ""),
        allowed_numbers=allowed,
        demo_route_phone=_env("DEMO_ROUTE_PHONE", ""),
        internal_api_url=_env("INTERNAL_API_URL", "http://127.0.0.1:8000"),
    )


@lru_cache
def get_settings() -> Settings:
    return load_settings()
