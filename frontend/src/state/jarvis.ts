// What the interface shows, derived only from the server's events (the backend is
// the source of truth: nothing here guesses the assistant's state).

import type { ConnectionStatus } from "../api/connection";
import type {
  AnswerEvent,
  AssistantState,
  ErrorCode,
  JarvisEvent,
  ReadyEvent,
  VoiceSettingsEvent,
} from "../api/protocol";

export const MAX_TURNS = 50;
export const MAX_ACTIVITY = 80;

export type TurnStatus = "pending" | "streaming" | "done" | "interrupted" | "failed";

export interface Turn {
  id: number;
  question: string;
  source: "voice" | "text";
  answer: string;
  status: TurnStatus;
  stats: AnswerStats | null;
}

export interface AnswerStats {
  firstWordSeconds: number | null;
  tokensPerSecond: number | null;
  firstAudioSeconds: number | null;
  totalSeconds: number | null;
}

export type ActivityKind = "state" | "answer" | "notice" | "error";

export interface Activity {
  id: number;
  time: number; // epoch milliseconds
  kind: ActivityKind;
  text: string;
}

export interface Level {
  rms: number;
  peak: number;
}

export interface JarvisView {
  connection: ConnectionStatus;
  assistant: AssistantState | null;
  ready: ReadyEvent | null;
  voice: VoiceSettingsEvent | null; // null: no voice output (answers are only written)
  level: Level | null; // only while listening
  turns: Turn[];
  activity: Activity[];
  notice: { code: ErrorCode; message: string } | null; // the latest problem, until the next turn
  nextId: number;
}

export type Action =
  | { kind: "connection"; status: ConnectionStatus; time: number }
  | { kind: "event"; event: JarvisEvent; time: number };

export const initialView: JarvisView = {
  connection: "connecting",
  assistant: null,
  ready: null,
  voice: null,
  level: null,
  turns: [],
  activity: [],
  notice: null,
  nextId: 1,
};

export const STATE_LABELS: Record<AssistantState, string> = {
  loading: "Carregando",
  idle: "Pronto",
  listening: "Ouvindo",
  transcribing: "Transcrevendo",
  thinking: "Pensando",
  speaking: "Respondendo",
  unavailable: "Indisponível",
};

export const CONNECTION_LABELS: Record<ConnectionStatus, string> = {
  connecting: "Conectando ao Jarvis…",
  open: "Conectado ao Jarvis",
  closed: "Conexão perdida; tentando de novo…",
  rejected: "O Jarvis recusou a conexão; tentando de novo…",
};

export function formatSeconds(value: number): string {
  return `${value.toLocaleString("pt-BR", { minimumFractionDigits: 2, maximumFractionDigits: 2 })} s`;
}

export function describeStats(stats: AnswerStats): string {
  const parts: string[] = [];
  if (stats.firstWordSeconds !== null)
    parts.push(`primeira palavra ${formatSeconds(stats.firstWordSeconds)}`);
  if (stats.tokensPerSecond !== null)
    parts.push(`${stats.tokensPerSecond.toLocaleString("pt-BR")} tokens/s`);
  if (stats.firstAudioSeconds !== null)
    parts.push(`primeira fala ${formatSeconds(stats.firstAudioSeconds)}`);
  if (stats.totalSeconds !== null) parts.push(`total ${formatSeconds(stats.totalSeconds)}`);
  return parts.join(" · ");
}

/** The display name of a voice ("Faber"), or its id if it is not in the list. */
export function voiceName(settings: VoiceSettingsEvent, id: string): string {
  return settings.voices.find((voice) => voice.id === id)?.name ?? id;
}

function statsOf(answer: AnswerEvent): AnswerStats {
  return {
    firstWordSeconds: answer.first_word_seconds,
    tokensPerSecond: answer.tokens_per_second,
    firstAudioSeconds: answer.first_audio_seconds,
    totalSeconds: answer.total_seconds,
  };
}

function log(view: JarvisView, kind: ActivityKind, text: string, time: number): JarvisView {
  const entry: Activity = { id: view.nextId, time, kind, text };
  return {
    ...view,
    activity: [...view.activity, entry].slice(-MAX_ACTIVITY),
    nextId: view.nextId + 1,
  };
}

/** Replace the newest turn if it is still open (pending or streaming). */
function updateOpenTurn(view: JarvisView, change: (turn: Turn) => Turn): JarvisView {
  const last = view.turns.at(-1);
  if (last === undefined || (last.status !== "pending" && last.status !== "streaming")) return view;
  return { ...view, turns: [...view.turns.slice(0, -1), change(last)] };
}

function onEvent(view: JarvisView, event: JarvisEvent, time: number): JarvisView {
  switch (event.type) {
    case "state": {
      const next: JarvisView = {
        ...view,
        assistant: event.state,
        level: event.state === "listening" ? view.level : null,
        notice: event.state === "listening" ? null : view.notice,
      };
      return event.state === view.assistant
        ? next
        : log(next, "state", STATE_LABELS[event.state], time);
    }
    case "ready": {
      let next: JarvisView = { ...view, ready: event };
      for (const warning of event.warnings) next = log(next, "notice", warning, time);
      return next;
    }
    case "level":
      return view.assistant === "listening"
        ? { ...view, level: { rms: event.rms_dbfs, peak: event.peak_dbfs } }
        : view;
    case "question": {
      const turn: Turn = {
        id: view.nextId,
        question: event.text,
        source: event.source,
        answer: "",
        status: "pending",
        stats: null,
      };
      return {
        ...view,
        turns: [...view.turns, turn].slice(-MAX_TURNS),
        notice: null,
        nextId: view.nextId + 1,
      };
    }
    case "answer_delta":
      return updateOpenTurn(view, (turn) => ({
        ...turn,
        answer: turn.answer + event.text,
        status: "streaming",
      }));
    case "answer": {
      const stats = statsOf(event);
      const next = updateOpenTurn(view, (turn) => ({
        ...turn,
        answer: event.text, // authoritative: replaces what the deltas showed
        status: event.interrupted ? "interrupted" : "done",
        stats: event.interrupted ? null : stats,
      }));
      return event.interrupted
        ? log(next, "answer", "Resposta interrompida", time)
        : log(next, "answer", `Resposta: ${describeStats(stats)}`, time);
    }
    case "voice_settings": {
      const next: JarvisView = { ...view, voice: event };
      const previous = view.voice;
      if (event.pending !== null && event.pending !== previous?.pending)
        return log(next, "notice", `Carregando a voz ${voiceName(event, event.pending)}…`, time);
      if (previous !== null && event.voice !== previous.voice)
        return log(next, "notice", `Voz trocada para ${voiceName(event, event.voice)}`, time);
      return next;
    }
    case "cleared":
      return log({ ...view, turns: [] }, "notice", "Conversa esquecida", time);
    case "error": {
      const failed = updateOpenTurn(view, (turn) => ({ ...turn, status: "failed" }));
      const next = { ...failed, notice: { code: event.code, message: event.message } };
      return log(next, event.code === "no_speech" ? "notice" : "error", event.message, time);
    }
  }
}

export function reduce(view: JarvisView, action: Action): JarvisView {
  if (action.kind === "event") return onEvent(view, action.event, action.time);
  if (action.status === view.connection) return view;
  const next: JarvisView = {
    ...view,
    connection: action.status,
    // Without a connection, nothing shown about the assistant is current any more.
    ...(action.status === "open" ? {} : { assistant: null, level: null }),
  };
  // Log only connecting and losing the connection, not every retry.
  if (action.status === "open") return log(next, "notice", CONNECTION_LABELS.open, action.time);
  if (view.connection === "open")
    return log(next, "error", CONNECTION_LABELS[action.status], action.time);
  return next;
}
