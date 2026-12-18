import type { ReadyEvent } from "../api/protocol";
import type { GpuInfo } from "../state/useSystem";

function Row({ term, value }: { term: string; value: string }) {
  return (
    <div className="row">
      <dt>{term}</dt>
      <dd>{value}</dd>
    </div>
  );
}

const gigabytes = (value: number) =>
  value.toLocaleString("pt-BR", { minimumFractionDigits: 1, maximumFractionDigits: 1 });

function Gpu({ gpu }: { gpu: GpuInfo }) {
  const used = gpu.memory_used_mib / 1024;
  const total = gpu.memory_total_mib / 1024;
  const percent = total > 0 ? Math.round((used / total) * 100) : 0;
  return (
    <div className="gpu">
      <p className="panel__value">{gpu.name}</p>
      <div
        className="bar"
        role="meter"
        aria-label={`Memória de vídeo da ${gpu.name}`}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={percent}
      >
        <div className="bar__fill" style={{ transform: `scaleX(${percent / 100})` }} />
      </div>
      <p className="panel__hint">
        VRAM {gigabytes(used)} de {gigabytes(total)} GB
        {gpu.utilization_percent !== null ? ` · uso ${gpu.utilization_percent}%` : ""}
      </p>
    </div>
  );
}

export function SystemPanel({ ready, gpus }: { ready: ReadyEvent | null; gpus: GpuInfo[] | null }) {
  return (
    <section className="panel" aria-labelledby="system-title">
      <h2 id="system-title">Sistema</h2>
      <dl className="rows">
        <Row term="Modelo de IA" value={ready?.model ?? "Indisponível"} />
        <Row term="Reconhecimento" value={ready?.stt_model ?? "Indisponível"} />
        <Row term="Voz" value={ready?.voice ?? "Sem voz (só texto)"} />
        <Row term="Saída de áudio" value={ready?.output_device ?? "Indisponível"} />
      </dl>
      {gpus === null ? null : gpus.length === 0 ? (
        <p className="panel__hint">Sem GPU NVIDIA: IA e fala rodam na CPU.</p>
      ) : (
        gpus.map((gpu) => <Gpu key={gpu.name} gpu={gpu} />)
      )}
    </section>
  );
}
