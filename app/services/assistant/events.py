"""Messages between the assistant and its clients (WebSocket, terminal).

Every message is a JSON object with a ``type`` field. Events go from the
assistant to clients; commands go from clients to the assistant. Commands are
validated strictly (unknown fields and types are rejected) because they come
from outside the process.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from app.services.tts import MAX_PAUSE, MAX_SPEED, MIN_PAUSE, MIN_SPEED

MAX_QUESTION_CHARACTERS = 2000
MAX_VOICE_ID_CHARACTERS = 80


class AssistantState(StrEnum):
    LOADING = "loading"  # models and devices are being prepared
    IDLE = "idle"  # ready for a command
    LISTENING = "listening"  # recording the microphone
    TRANSCRIBING = "transcribing"  # turning the recording into text
    THINKING = "thinking"  # waiting for the first word of the answer
    SPEAKING = "speaking"  # the answer is being written and, with a voice, spoken
    UNAVAILABLE = "unavailable"  # could not start; see the error event


class ErrorCode(StrEnum):
    AUDIO = "audio"  # microphone or speaker failure
    STT = "stt"  # speech recognition failure
    AI = "ai"  # language model failure (e.g. Ollama not running)
    TTS = "tts"  # voice failure
    NO_SPEECH = "no_speech"  # nothing was understood in the recording
    NOT_READY = "not_ready"  # the command needs something that is loading or unavailable
    INVALID = "invalid"  # malformed command
    INTERNAL = "internal"  # unexpected failure (details only in the server log)


class _Event(BaseModel):
    model_config = ConfigDict(frozen=True)


class StateEvent(_Event):
    type: Literal["state"] = "state"
    state: AssistantState


class ReadyEvent(_Event):
    """What works after loading. Warnings explain what does not, in Portuguese."""

    type: Literal["ready"] = "ready"
    voice_input: bool
    voice_output: bool
    model: str | None
    input_device: str | None = None
    output_device: str | None = None
    stt_model: str | None = None
    warnings: tuple[str, ...] = ()


class LevelEvent(_Event):
    type: Literal["level"] = "level"
    rms_dbfs: float
    peak_dbfs: float


class QuestionEvent(_Event):
    """The question being answered: what was understood from speech, or what was typed."""

    type: Literal["question"] = "question"
    text: str
    source: Literal["voice", "text"]


class AnswerDeltaEvent(_Event):
    type: Literal["answer_delta"] = "answer_delta"
    text: str


class AnswerEvent(_Event):
    """End of an answer. ``text`` is authoritative: it replaces what the deltas showed
    (a model may write reasoning that is only recognized and removed at the end)."""

    type: Literal["answer"] = "answer"
    text: str
    first_word_seconds: float | None = None
    tokens_per_second: float | None = None
    first_audio_seconds: float | None = None
    total_seconds: float | None = None
    # Cut short (barge-in, cancel, a new question): ``text`` is what was shown so far,
    # and the exchange is not remembered.
    interrupted: bool = False


class VoiceInfo(_Event):
    """One voice the user can choose."""

    id: str
    name: str
    accent: str
    quality: str
    installed: bool
    license: str | None
    download_mb: int | None  # size to download first, when not installed


class VoiceSettingsEvent(_Event):
    """The voice in use, how it speaks and the voices to choose from. Sent when any of
    it changes; absent when there is no voice output."""

    type: Literal["voice_settings"] = "voice_settings"
    voice: str
    pending: str | None = None  # voice being loaded (or downloaded) to replace it
    speed: float
    pause_seconds: float
    voices: tuple[VoiceInfo, ...]


class ClearedEvent(_Event):
    type: Literal["cleared"] = "cleared"


class ErrorEvent(_Event):
    type: Literal["error"] = "error"
    code: ErrorCode
    message: str


Event = (
    StateEvent
    | ReadyEvent
    | LevelEvent
    | QuestionEvent
    | AnswerDeltaEvent
    | AnswerEvent
    | VoiceSettingsEvent
    | ClearedEvent
    | ErrorEvent
)


class _Command(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)


class HelloCommand(_Command):
    """First message of a WebSocket connection: proves the client may talk to Jarvis."""

    type: Literal["hello"]
    token: str = Field(min_length=1, max_length=128)


class StartListeningCommand(_Command):
    type: Literal["start_listening"]


class StopListeningCommand(_Command):
    type: Literal["stop_listening"]


class AskCommand(_Command):
    type: Literal["ask"]
    text: str = Field(min_length=1, max_length=MAX_QUESTION_CHARACTERS)


class CancelCommand(_Command):
    type: Literal["cancel"]


class ClearCommand(_Command):
    type: Literal["clear"]


class SetVoiceCommand(_Command):
    """Switch to a voice from the catalog. Takes effect from the next answer."""

    type: Literal["set_voice"]
    voice: str = Field(min_length=1, max_length=MAX_VOICE_ID_CHARACTERS)


class SetSpeechCommand(_Command):
    """Pace and pause between sentences, from the next answer on."""

    type: Literal["set_speech"]
    speed: float = Field(ge=MIN_SPEED, le=MAX_SPEED)
    pause_seconds: float = Field(ge=MIN_PAUSE, le=MAX_PAUSE)


class PreviewVoiceCommand(_Command):
    """Say a short sample with the current voice, pace and pause."""

    type: Literal["preview_voice"]


AssistantCommand = (
    StartListeningCommand
    | StopListeningCommand
    | AskCommand
    | CancelCommand
    | ClearCommand
    | SetVoiceCommand
    | SetSpeechCommand
    | PreviewVoiceCommand
)
ClientMessage = Annotated[HelloCommand | AssistantCommand, Field(discriminator="type")]

CLIENT_MESSAGE: TypeAdapter[HelloCommand | AssistantCommand] = TypeAdapter(ClientMessage)
