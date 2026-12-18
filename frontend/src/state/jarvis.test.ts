import { describe, expect, it } from "vitest";

import type { JarvisEvent } from "../api/protocol";
import { MAX_TURNS, initialView, reduce, type JarvisView } from "./jarvis";

const READY: JarvisEvent = {
  type: "ready",
  voice_input: true,
  voice_output: true,
  model: "qwen3:4b",
  input_device: "Headset",
  output_device: "Alto-falantes",
  stt_model: "large-v3-turbo (cuda)",
  warnings: ["Voz em teste"],
};

const VOICES: JarvisEvent = {
  type: "voice_settings",
  voice: "pt_BR-cadu-medium",
  pending: null,
  speed: 1,
  pause_seconds: 0.2,
  voices: [
    {
      id: "pt_BR-cadu-medium",
      name: "Cadu",
      accent: "Português do Brasil",
      quality: "média",
      installed: true,
      license: "CC0",
      download_mb: null,
    },
    {
      id: "pt_PT-tugão-medium",
      name: "Tugão",
      accent: "Português de Portugal",
      quality: "média",
      installed: false,
      license: "CC0",
      download_mb: 63,
    },
  ],
};

function play(...events: JarvisEvent[]): JarvisView {
  let view = reduce(initialView, { kind: "connection", status: "open", time: 0 });
  for (const event of events) view = reduce(view, { kind: "event", event, time: 1 });
  return view;
}

const answer = (text: string, interrupted = false): JarvisEvent => ({
  type: "answer",
  text,
  first_word_seconds: 0.07,
  tokens_per_second: 90.5,
  first_audio_seconds: 0.41,
  total_seconds: 7.2,
  interrupted,
});

describe("reduce", () => {
  it("builds a turn from question, deltas and the final answer", () => {
    const view = play(
      READY,
      { type: "state", state: "thinking" },
      { type: "question", text: "Que horas são?", source: "voice" },
      { type: "answer_delta", text: "São " },
      { type: "answer_delta", text: "dez." },
    );
    expect(view.turns[0]).toMatchObject({ answer: "São dez.", status: "streaming", source: "voice" });
    const done = reduce(view, { kind: "event", event: answer("São dez horas."), time: 2 });
    expect(done.turns[0]).toMatchObject({ answer: "São dez horas.", status: "done" });
    expect(done.turns[0]?.stats?.tokensPerSecond).toBe(90.5);
    expect(done.activity.at(-1)?.text).toBe(
      "Resposta: primeira palavra 0,07 s · 90,5 tokens/s · primeira fala 0,41 s · total 7,20 s",
    );
  });

  it("marks interrupted answers and keeps what was shown", () => {
    const view = play(
      { type: "question", text: "Conte uma história", source: "text" },
      { type: "answer_delta", text: "Era uma vez" },
      answer("Era uma vez", true),
    );
    expect(view.turns[0]).toMatchObject({ answer: "Era uma vez", status: "interrupted", stats: null });
  });

  it("a failure closes the open turn and shows a notice until the next question", () => {
    const failed = play(
      { type: "question", text: "Oi", source: "text" },
      { type: "error", code: "ai", message: "O Ollama não está rodando." },
    );
    expect(failed.turns[0]?.status).toBe("failed");
    expect(failed.notice).toEqual({ code: "ai", message: "O Ollama não está rodando." });
    expect(failed.activity.at(-1)).toMatchObject({ kind: "error" });
    const next = reduce(failed, {
      kind: "event",
      event: { type: "question", text: "De novo", source: "text" },
      time: 3,
    });
    expect(next.notice).toBeNull();
  });

  it("an answer without an open turn is ignored safely", () => {
    const view = play(answer("solto"));
    expect(view.turns).toEqual([]);
  });

  it("keeps the microphone level only while listening", () => {
    const level: JarvisEvent = { type: "level", rms_dbfs: -30, peak_dbfs: -18 };
    expect(play({ type: "state", state: "idle" }, level).level).toBeNull();
    const listening = play({ type: "state", state: "listening" }, level);
    expect(listening.level).toEqual({ rms: -30, peak: -18 });
    expect(reduce(listening, { kind: "event", event: { type: "state", state: "transcribing" }, time: 2 }).level).toBeNull();
  });

  it("logs ready warnings and clears the conversation", () => {
    const view = play(READY, { type: "question", text: "Oi", source: "text" }, { type: "cleared" });
    expect(view.turns).toEqual([]);
    expect(view.activity.map((a) => a.text)).toContain("Voz em teste");
    expect(view.activity.at(-1)?.text).toBe("Conversa esquecida");
  });

  it("losing the connection forgets the live state, without logging every retry", () => {
    let view = play({ type: "state", state: "speaking" });
    view = reduce(view, { kind: "connection", status: "closed", time: 5 });
    expect(view.assistant).toBeNull();
    const logged = view.activity.length;
    view = reduce(view, { kind: "connection", status: "connecting", time: 6 });
    view = reduce(view, { kind: "connection", status: "closed", time: 7 });
    expect(view.activity.length).toBe(logged);
  });

  it("bounds the conversation and the activity log", () => {
    const events: JarvisEvent[] = [];
    for (let i = 0; i < MAX_TURNS + 10; i++) {
      events.push({ type: "question", text: `P${i}`, source: "text" }, answer(`R${i}`));
    }
    const view = play(...events);
    expect(view.turns).toHaveLength(MAX_TURNS);
    expect(view.turns[0]?.question).toBe("P10");
    expect(view.activity.length).toBeLessThanOrEqual(80);
  });
  it("keeps the voice settings and logs loading and switching", () => {
    if (VOICES.type !== "voice_settings") throw new Error("fixture");
    const loading = { ...VOICES, pending: "pt_PT-tugão-medium" };
    const switched = { ...VOICES, voice: "pt_PT-tugão-medium" };
    const view = play(READY, VOICES, { ...VOICES, speed: 1.2 }, loading, switched);
    expect(view.voice).toEqual(switched);
    expect(view.activity.map((item) => item.text).slice(-2)).toEqual([
      "Carregando a voz Tugão…",
      "Voz trocada para Tugão",
    ]);
  });
});
