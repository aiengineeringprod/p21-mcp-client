import { traceLines } from "./logic";
import type { RunEvent } from "./types";

/** Ordered message trace for one run. The newest step is last; each line states what policy or a tool did. */
export default function RunTrace({ events }: { events: RunEvent[] }) {
  const lines = traceLines(events);
  if (lines.length === 0) {
    return <p className="muted">No steps yet. The trace fills in as the run progresses.</p>;
  }
  return <ol className="trace" aria-label="Run message trace">
    {lines.map((line) => <li key={line.seq} className={`trace-item tone-${line.tone}`} data-kind={events.find((event) => event.seq === line.seq)?.kind}>
      <span className="trace-seq">{String(line.seq).padStart(2, "0")}</span>
      <div><strong>{line.label}</strong>{line.detail && <small>{line.detail}</small>}</div>
    </li>)}
  </ol>;
}
