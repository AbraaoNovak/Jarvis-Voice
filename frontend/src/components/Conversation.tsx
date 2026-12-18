import { useEffect, useRef } from "react";

import { describeStats, type Turn } from "../state/jarvis";

// Follow new text only when the reader is already near the end (not while reading back).
const FOLLOW_DISTANCE_PX = 120;

const STATUS_NOTES: Partial<Record<Turn["status"], string>> = {
  interrupted: "Interrompida",
  failed: "Não concluída",
};

/** Questions and answers. Text is rendered as text: never as HTML. */
export function Conversation({ turns }: { turns: Turn[] }) {
  const scroller = useRef<HTMLDivElement>(null);
  const latest = turns.at(-1);

  useEffect(() => {
    const element = scroller.current;
    if (element === null) return;
    const distance = element.scrollHeight - element.scrollTop - element.clientHeight;
    if (distance < FOLLOW_DISTANCE_PX + element.clientHeight / 2) {
      element.scrollTop = element.scrollHeight;
    }
  }, [turns.length, latest?.answer]);

  if (turns.length === 0) {
    return (
      <div className="conversation conversation--empty">
        <p>Aperte <kbd>Espaço</kbd> ou o botão Falar e faça uma pergunta.</p>
        <p className="muted">Você também pode escrever logo abaixo.</p>
      </div>
    );
  }
  return (
    <div className="conversation" ref={scroller}>
      <ol className="turns" aria-label="Conversa">
        {turns.map((turn) => (
          <li key={turn.id} className="turn">
            <p className="bubble bubble--you">
              <span className="bubble__who">Você{turn.source === "voice" ? " (voz)" : ""}</span>
              {turn.question}
            </p>
            <div className={`bubble bubble--jarvis bubble--${turn.status}`}>
              <span className="bubble__who">Jarvis</span>
              {turn.answer === "" && turn.status === "pending" ? (
                <span className="typing" aria-label="Pensando" />
              ) : (
                <p>{turn.answer || "(sem resposta)"}</p>
              )}
              {STATUS_NOTES[turn.status] && (
                <span className="bubble__note">{STATUS_NOTES[turn.status]}</span>
              )}
              {turn.stats && <span className="bubble__stats">{describeStats(turn.stats)}</span>}
            </div>
          </li>
        ))}
      </ol>
      {/* Screen readers hear finished answers only, not every streamed word. */}
      <p className="visually-hidden" aria-live="polite">
        {latest?.status === "done" ? `Jarvis: ${latest.answer}` : ""}
      </p>
    </div>
  );
}
