import { useEffect, useId, useRef, useState } from "react";

import {
  MAX_PAUSE,
  MAX_SPEED,
  MIN_PAUSE,
  MIN_SPEED,
  type Command,
  type VoiceInfo,
  type VoiceSettingsEvent,
} from "../api/protocol";
import { voiceName } from "../state/jarvis";

/** Sliders send their value once the hand stops moving (each change is saved to disk). */
export const SEND_DELAY_MS = 300;
const STEP = 0.05;

const decimal = (value: number) =>
  value.toLocaleString("pt-BR", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

function optionLabel(voice: VoiceInfo): string {
  const download =
    voice.installed || voice.download_mb === null ? "" : ` · baixar ~${voice.download_mb} MB`;
  return `${voice.name} (qualidade ${voice.quality})${download}`;
}

/** Voices grouped by accent, in the server's order. */
function byAccent(voices: VoiceInfo[]): [string, VoiceInfo[]][] {
  const groups = new Map<string, VoiceInfo[]>();
  for (const voice of voices) groups.set(voice.accent, [...(groups.get(voice.accent) ?? []), voice]);
  return [...groups];
}

interface Style {
  speed: number;
  pause: number;
  base: VoiceSettingsEvent; // the server state this change was made on
}

interface Props {
  settings: VoiceSettingsEvent | null;
  enabled: boolean;
  send: (command: Command) => boolean;
}

/** Voice, pace and pause. Every change goes to the server, which confirms it. */
export function VoicePanel({ settings, enabled, send }: Props) {
  const ids = useId();
  const [draft, setDraft] = useState<Style | null>(null);
  const timer = useRef<number | undefined>(undefined);
  useEffect(() => () => window.clearTimeout(timer.current), []);

  if (settings === null) {
    return (
      <section className="panel" aria-labelledby="voice-title">
        <h2 id="voice-title">Voz</h2>
        <p className="panel__hint">Sem voz: as respostas são só escritas.</p>
      </section>
    );
  }

  // A draft lasts until the server sends new settings (normally, the confirmation).
  const style = draft !== null && draft.base === settings ? draft : null;
  const speed = style?.speed ?? settings.speed;
  const pause = style?.pause ?? settings.pause_seconds;
  const selected = settings.pending ?? settings.voice;
  const current = settings.voices.find((voice) => voice.id === settings.voice);
  const pending = settings.voices.find((voice) => voice.id === settings.pending);

  const changeStyle = (next: { speed: number; pause: number }) => {
    setDraft({ ...next, base: settings });
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => {
      send({ type: "set_speech", speed: next.speed, pause_seconds: next.pause });
    }, SEND_DELAY_MS);
  };

  return (
    <section className="panel voice" aria-labelledby="voice-title">
      <h2 id="voice-title">Voz</h2>
      <div className="field">
        <label className="field__label" htmlFor={`${ids}-voice`}>
          Voz do Jarvis
        </label>
        <select
          id={`${ids}-voice`}
          value={selected}
          disabled={!enabled}
          onChange={(event) => send({ type: "set_voice", voice: event.target.value })}
        >
          {byAccent(settings.voices).map(([accent, voices]) => (
            <optgroup key={accent} label={accent}>
              {voices.map((voice) => (
                <option key={voice.id} value={voice.id}>
                  {optionLabel(voice)}
                </option>
              ))}
            </optgroup>
          ))}
        </select>
      </div>
      <p className="panel__hint" aria-live="polite">
        {settings.pending !== null
          ? `${pending?.installed === false ? "Baixando" : "Carregando"} a voz ${voiceName(settings, settings.pending)}… a atual continua até lá.`
          : current !== undefined
            ? [current.accent, current.license && `licença dos dados: ${current.license}`]
                .filter(Boolean)
                .join(" · ")
            : ""}
      </p>

      <div className="field">
        <label className="field__label" htmlFor={`${ids}-speed`}>
          Velocidade <span className="field__value">{decimal(speed)}×</span>
        </label>
        <input
          id={`${ids}-speed`}
          type="range"
          min={MIN_SPEED}
          max={MAX_SPEED}
          step={STEP}
          value={speed}
          aria-valuetext={`${decimal(speed)} vezes`}
          disabled={!enabled}
          onChange={(event) => changeStyle({ speed: Number(event.target.value), pause })}
        />
      </div>
      <div className="field">
        <label className="field__label" htmlFor={`${ids}-pause`}>
          Pausa entre frases <span className="field__value">{decimal(pause)} s</span>
        </label>
        <input
          id={`${ids}-pause`}
          type="range"
          min={MIN_PAUSE}
          max={MAX_PAUSE}
          step={STEP}
          value={pause}
          aria-valuetext={`${decimal(pause)} segundos`}
          disabled={!enabled}
          onChange={(event) => changeStyle({ speed, pause: Number(event.target.value) })}
        />
      </div>
      <button
        type="button"
        className="secondary"
        disabled={!enabled}
        onClick={() => send({ type: "preview_voice" })}
      >
        Ouvir exemplo
      </button>
    </section>
  );
}
