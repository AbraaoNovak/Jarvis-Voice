// Messages of the /api/ws WebSocket. Mirrors app/services/assistant/events.py:
// tests/unit/assistant/test_protocol_contract.py fails when the two drift apart.

export type AssistantState =
  | "loading"
  | "idle"
  | "listening"
  | "transcribing"
  | "thinking"
  | "speaking"
  | "unavailable";

export type ErrorCode =
  | "audio"
  | "stt"
  | "ai"
  | "tts"
  | "no_speech"
  | "not_ready"
  | "invalid"
  | "internal";

export interface StateEvent {
  type: "state";
  state: AssistantState;
}

export interface ReadyEvent {
  type: "ready";
  voice_input: boolean;
  voice_output: boolean;
  model: string | null;
  input_device: string | null;
  output_device: string | null;
  stt_model: string | null;
  warnings: string[];
}

export interface LevelEvent {
  type: "level";
  rms_dbfs: number;
  peak_dbfs: number;
}

export interface QuestionEvent {
  type: "question";
  text: string;
  source: "voice" | "text";
}

export interface AnswerDeltaEvent {
  type: "answer_delta";
  text: string;
}

export interface AnswerEvent {
  type: "answer";
  text: string;
  first_word_seconds: number | null;
  tokens_per_second: number | null;
  first_audio_seconds: number | null;
  total_seconds: number | null;
  interrupted: boolean;
}

export interface VoiceInfo {
  id: string;
  name: string;
  accent: string;
  quality: string;
  installed: boolean;
  license: string | null;
  download_mb: number | null;
}

export interface VoiceSettingsEvent {
  type: "voice_settings";
  voice: string;
  pending: string | null;
  speed: number;
  pause_seconds: number;
  voices: VoiceInfo[];
}

export interface ClearedEvent {
  type: "cleared";
}

export interface ErrorEvent {
  type: "error";
  code: ErrorCode;
  message: string;
}

export type JarvisEvent =
  | StateEvent
  | ReadyEvent
  | LevelEvent
  | QuestionEvent
  | AnswerDeltaEvent
  | AnswerEvent
  | VoiceSettingsEvent
  | ClearedEvent
  | ErrorEvent;

export const MAX_QUESTION_CHARACTERS = 2000;
export const MIN_SPEED = 0.5;
export const MAX_SPEED = 2.0;
export const MIN_PAUSE = 0.0;
export const MAX_PAUSE = 1.0;

export type Command =
  | { type: "start_listening" }
  | { type: "stop_listening" }
  | { type: "ask"; text: string }
  | { type: "cancel" }
  | { type: "clear" }
  | { type: "set_voice"; voice: string }
  | { type: "set_speech"; speed: number; pause_seconds: number }
  | { type: "preview_voice" };

export interface HelloMessage {
  type: "hello";
  token: string;
}

const EVENT_TYPES: ReadonlySet<string> = new Set([
  "state",
  "ready",
  "level",
  "question",
  "answer_delta",
  "answer",
  "voice_settings",
  "cleared",
  "error",
]);

/** Parse one message from the server. Unknown or malformed messages yield null. */
export function parseEvent(raw: unknown): JarvisEvent | null {
  if (typeof raw !== "string" || raw.length > 1_000_000) return null;
  let data: unknown;
  try {
    data = JSON.parse(raw);
  } catch {
    return null;
  }
  if (typeof data !== "object" || data === null) return null;
  const type = (data as { type?: unknown }).type;
  return typeof type === "string" && EVENT_TYPES.has(type) ? (data as JarvisEvent) : null;
}
