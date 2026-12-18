import type { Level } from "../state/jarvis";

const FLOOR_DBFS = -60;

/** 0 (silence) to 100 (full scale), from dBFS. */
export function meterPercent(dbfs: number): number {
  const percent = (1 - dbfs / FLOOR_DBFS) * 100;
  return Math.round(Math.min(100, Math.max(0, percent)));
}

interface Props {
  level: Level | null;
  device: string | null;
}

/** The real microphone level, measured by the server while it listens. */
export function MicMeter({ level, device }: Props) {
  const value = level === null ? 0 : meterPercent(level.rms);
  const peak = level === null ? 0 : meterPercent(level.peak);
  return (
    <section className="panel" aria-labelledby="mic-title">
      <h2 id="mic-title">Microfone</h2>
      <p className="panel__value">{device ?? "Indisponível"}</p>
      <div
        className="meter"
        role="meter"
        aria-label="Nível do microfone"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={value}
        aria-valuetext={level === null ? "sem captura" : `${level.rms.toFixed(1)} dBFS`}
      >
        <div className="meter__fill" style={{ transform: `scaleX(${value / 100})` }} />
        <div className="meter__peak" style={{ left: `${peak}%` }} hidden={level === null} />
      </div>
      <p className="panel__hint">
        {level === null
          ? "O nível aparece enquanto o Jarvis ouve."
          : `${level.rms.toFixed(1)} dBFS (pico ${level.peak.toFixed(1)})`}
      </p>
    </section>
  );
}
