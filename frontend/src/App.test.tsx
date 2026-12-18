import { act, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import type { ConnectionOptions } from "./api/connection";
import type { Command, JarvisEvent } from "./api/protocol";
import { App } from "./App";
import type { ConnectionFactory } from "./state/useJarvis";

const READY: JarvisEvent = {
  type: "ready",
  voice_input: true,
  voice_output: true,
  model: "qwen3:4b-instruct",
  input_device: "Headset (Redragon)",
  output_device: "Alto-falantes",
  stt_model: "large-v3-turbo (cuda)",
  voice: "pt_BR-cadu-medium",
  warnings: [],
};

function fakeServer() {
  const sent: Command[] = [];
  let handlers: Pick<ConnectionOptions, "onEvent" | "onStatus"> | null = null;
  const connect: ConnectionFactory = (h) => {
    handlers = h;
    return {
      start: () => h.onStatus("open"),
      stop: vi.fn(),
      send: (command) => {
        sent.push(command);
        return true;
      },
    };
  };
  const emit = (...events: JarvisEvent[]) =>
    act(() => {
      for (const event of events) handlers?.onEvent(event);
    });
  return { connect, sent, emit };
}

const gpuFetch = (async () =>
  new Response(
    JSON.stringify({
      gpus: [
        { name: "RTX 3060 Laptop", memory_used_mib: 4710, memory_total_mib: 6144, utilization_percent: 41 },
      ],
    }),
  )) as typeof fetch;

async function renderReady(server = fakeServer()) {
  render(<App connect={server.connect} fetchImpl={gpuFetch} />);
  server.emit({ type: "state", state: "idle" }, READY);
  await screen.findByText("VRAM 4,6 de 6,0 GB · uso 41%");
  return server;
}

describe("App", () => {
  it("shows what was loaded and the real GPU usage", async () => {
    await renderReady();
    expect(screen.getByRole("status")).toHaveTextContent("Pronto");
    expect(screen.getByText("qwen3:4b-instruct")).toBeInTheDocument();
    expect(screen.getByText("Headset (Redragon)")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Falar/ })).toBeEnabled();
  });

  it("sends a typed question and shows the streamed answer", async () => {
    const server = await renderReady();
    const user = userEvent.setup();
    await user.type(screen.getByLabelText("Pergunta escrita"), "  Que horas são?  {Enter}");
    expect(server.sent).toEqual([{ type: "ask", text: "Que horas são?" }]);
    expect(screen.getByLabelText("Pergunta escrita")).toHaveValue("");

    server.emit(
      { type: "question", text: "Que horas são?", source: "text" },
      { type: "state", state: "thinking" },
      { type: "state", state: "speaking" },
      { type: "answer_delta", text: "São dez " },
    );
    expect(screen.getByRole("button", { name: "Cancelar" })).toBeEnabled();
    expect(screen.getByText("São dez")).toBeInTheDocument();
    server.emit({
      type: "answer",
      text: "São dez horas.",
      first_word_seconds: 0.07,
      tokens_per_second: 90,
      first_audio_seconds: 0.41,
      total_seconds: 3,
      interrupted: false,
    });
    const conversation = screen.getByRole("list", { name: "Conversa" });
    expect(within(conversation).getByText("São dez horas.")).toBeInTheDocument();
    expect(within(conversation).getByText(/primeira fala 0,41 s/)).toBeInTheDocument();
  });

  it("renders model output as text, never as HTML", async () => {
    const server = await renderReady();
    server.emit(
      { type: "question", text: "<b>oi</b>", source: "text" },
      { type: "answer_delta", text: '<img src=x onerror="alert(1)">' },
    );
    expect(document.querySelector("img")).toBeNull();
    expect(document.querySelector("b")).toBeNull();
    expect(screen.getByText('<img src=x onerror="alert(1)">')).toBeInTheDocument();
  });

  it("shows the live microphone level while listening", async () => {
    const server = await renderReady();
    server.emit({ type: "state", state: "listening" }, { type: "level", rms_dbfs: -30, peak_dbfs: -18 });
    expect(screen.getByRole("meter", { name: "Nível do microfone" })).toHaveAttribute("aria-valuenow", "50");
    expect(screen.getByText("-30.0 dBFS (pico -18.0)")).toBeInTheDocument();
    server.emit({ type: "state", state: "transcribing" });
    expect(screen.getByRole("meter", { name: "Nível do microfone" })).toHaveAttribute("aria-valuenow", "0");
  });

  it("explains problems and disables voice without a microphone", async () => {
    const server = await renderReady();
    server.emit(
      { ...READY, voice_input: false, input_device: null } as JarvisEvent,
      { type: "error", code: "no_speech", message: "Não entendi o que foi dito. Pode repetir?" },
    );
    expect(screen.getByRole("alert")).toHaveTextContent("Não entendi");
    expect(screen.getByRole("button", { name: /Falar/ })).toBeDisabled();
    expect(screen.getByText("Sem microfone disponível: escreva suas perguntas.")).toBeInTheDocument();
  });

  it("disables everything while disconnected", () => {
    const offline: ConnectionFactory = (h) => ({
      start: () => h.onStatus("closed"),
      stop: vi.fn(),
      send: () => false,
    });
    render(<App connect={offline} fetchImpl={gpuFetch} />);
    expect(screen.getByRole("status")).toHaveTextContent("Desconectado");
    expect(screen.getByLabelText("Pergunta escrita")).toBeDisabled();
    expect(screen.getByRole("button", { name: /Falar/ })).toBeDisabled();
  });

  it("forgets the conversation on request", async () => {
    const server = await renderReady();
    server.emit({ type: "question", text: "Oi", source: "text" });
    await userEvent.setup().click(screen.getByRole("button", { name: "Esquecer conversa" }));
    expect(server.sent).toContainEqual({ type: "clear" });
  });
});
