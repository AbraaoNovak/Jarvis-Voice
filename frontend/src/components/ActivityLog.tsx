import type { Activity } from "../state/jarvis";

const TIME = new Intl.DateTimeFormat("pt-BR", {
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
});

export function ActivityLog({ items }: { items: Activity[] }) {
  return (
    <section className="panel panel--activity" aria-labelledby="activity-title">
      <h2 id="activity-title">Atividade</h2>
      <ol className="activity">
        {[...items].reverse().map((item) => (
          <li key={item.id} className={`activity__item activity__item--${item.kind}`}>
            <time dateTime={new Date(item.time).toISOString()}>{TIME.format(item.time)}</time>
            <span>{item.text}</span>
          </li>
        ))}
      </ol>
    </section>
  );
}
