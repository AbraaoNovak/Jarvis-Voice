import type { ConnectionStatus } from "../api/connection";
import type { AssistantState } from "../api/protocol";
import { CONNECTION_LABELS, STATE_LABELS } from "../state/jarvis";

interface Props {
  connection: ConnectionStatus;
  assistant: AssistantState | null;
}

export function StatusBar({ connection, assistant }: Props) {
  const online = connection === "open";
  return (
    <div className="status" role="status">
      <span className={`dot dot--${online ? "online" : "offline"}`} aria-hidden="true" />
      <span className="visually-hidden">{CONNECTION_LABELS[connection]}. </span>
      <span className={`badge badge--${assistant ?? "offline"}`}>
        {online && assistant !== null ? STATE_LABELS[assistant] : "Desconectado"}
      </span>
    </div>
  );
}
