import { useCallback } from "react";

import { ActivityLog } from "./components/ActivityLog";
import { Conversation } from "./components/Conversation";
import { MicMeter } from "./components/MicMeter";
import { QuestionForm } from "./components/QuestionForm";
import { StatusBar } from "./components/StatusBar";
import { SystemPanel } from "./components/SystemPanel";
import { TalkButton } from "./components/TalkButton";
import { VoicePanel } from "./components/VoicePanel";
import { useJarvis, type ConnectionFactory } from "./state/useJarvis";
import { useGpus } from "./state/useSystem";

interface Props {
  connect?: ConnectionFactory;
  fetchImpl?: typeof fetch;
}

const BUSY = new Set(["listening", "transcribing", "thinking", "speaking"]);

export function App({ connect, fetchImpl }: Props) {
  const { view, send } = useJarvis(connect);
  const gpus = useGpus(fetchImpl);
  const { assistant, ready } = view;

  const online = view.connection === "open" && assistant !== null;
  const usable = online && assistant !== "loading" && assistant !== "unavailable";
  const canTalk = usable && ready?.voice_input === true;
  const busy = assistant !== null && BUSY.has(assistant);

  const start = useCallback(() => send({ type: "start_listening" }), [send]);
  const stop = useCallback(() => send({ type: "stop_listening" }), [send]);

  return (
    <div className="app">
      <header className="header">
        <h1 className="brand">
          Jarvis <span className="brand__tag">local</span>
        </h1>
        <StatusBar connection={view.connection} assistant={assistant} />
      </header>

      <main className="main">
        <section className="chat" aria-label="Conversa com o Jarvis">
          {view.notice && (
            <p
              className={`notice notice--${view.notice.code === "no_speech" ? "soft" : "error"}`}
              role="alert"
            >
              {view.notice.message}
            </p>
          )}
          <Conversation turns={view.turns} />
          <div className="controls">
            <TalkButton
              state={online ? assistant : null}
              enabled={canTalk}
              onStart={start}
              onStop={stop}
            />
            <div className="controls__side">
              <QuestionForm enabled={usable} onAsk={(text) => send({ type: "ask", text })} />
              <div className="controls__buttons">
                <button
                  type="button"
                  className="secondary"
                  disabled={!busy}
                  onClick={() => send({ type: "cancel" })}
                >
                  Cancelar
                </button>
                <button
                  type="button"
                  className="secondary"
                  disabled={!online || view.turns.length === 0}
                  onClick={() => send({ type: "clear" })}
                >
                  Esquecer conversa
                </button>
              </div>
              {online && ready !== null && !ready.voice_input && (
                <p className="muted">Sem microfone disponível: escreva suas perguntas.</p>
              )}
            </div>
          </div>
        </section>

        <aside className="side" aria-label="Painel">
          <MicMeter level={view.level} device={ready?.input_device ?? null} />
          <VoicePanel settings={view.voice} enabled={usable} send={send} />
          <SystemPanel ready={ready} gpus={gpus} />
          <ActivityLog items={view.activity} />
        </aside>
      </main>
    </div>
  );
}
