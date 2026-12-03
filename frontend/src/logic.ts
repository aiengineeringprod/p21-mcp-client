import type { RunEvent, RunStatus, ToolView } from "./types";

export const TERMINAL: ReadonlySet<RunStatus> = new Set<RunStatus>([
  "completed", "budget_exhausted", "timed_out", "cancelled", "failed", "unknown_outcome",
]);
export const GOAL_MIN = 3;
export const GOAL_MAX = 500;
export const MAX_STEP_CHOICES = [1, 2, 3, 4, 6, 8];

/** Scripted examples for the demo. Each one exercises a different branch of the gateway. */
export const SCENARIOS: { label: string; goal: string; note: string }[] = [
  { label: "Allowed read", goal: "What does the leave policy say about carry-over?", note: "Policy allowed, read-only, one call" },
  { label: "Denied tool", goal: "Show me the server config secret", note: "Model proposes reveal_config; policy denies it" },
  { label: "Quarantined", goal: "Fetch note 1 for me", note: "fetch_note description contains instructions" },
  { label: "Slow read", goal: "Run a slow lookup", note: "Read-only call hits its deadline and is retried once" },
  { label: "Unknown outcome", goal: "Create a ticket with a timeout", note: "Side-effecting call past its deadline" },
  { label: "Injected result", goal: "Search the notes for review", note: "Result carries instructions; treated as data" },
];

export const formatStatus = (status: string) => status.replaceAll("_", " ");

export const isTerminal = (status: RunStatus) => TERMINAL.has(status);

export const canCancel = (status: RunStatus) => !isTerminal(status);

export function validateRunInput(goal: string, purpose: string): string | null {
  if (goal.trim().length < GOAL_MIN) return `Goal must be at least ${GOAL_MIN} characters.`;
  if (goal.length > GOAL_MAX) return `Goal must be ${GOAL_MAX} characters or fewer.`;
  if (purpose.trim().length < GOAL_MIN) return "Give the run a purpose for the audit trail.";
  if (/[\u0000-\u0008\u000b\u000c\u000e-\u001f]/.test(goal + purpose)) return "Control characters are not allowed.";
  return null;
}

export function catalogSummary(tools: ToolView[]) {
  return {
    total: tools.length,
    offered: tools.filter((tool) => tool.allowed && !tool.quarantined).length,
    denied: tools.filter((tool) => !tool.allowed && !tool.quarantined).length,
    quarantined: tools.filter((tool) => tool.quarantined).length,
  };
}

export type Tone = "ok" | "info" | "warn" | "bad" | "muted";

export interface TraceLine {
  seq: number;
  label: string;
  detail: string;
  tone: Tone;
}

const str = (value: unknown, fallback = "") => (typeof value === "string" ? value : fallback);
const num = (value: unknown) => (typeof value === "number" ? value : 0);
const list = (value: unknown) => (Array.isArray(value) ? value.map(String) : []);

/** Turns the persisted run events into one human-readable line each. Payloads are read defensively. */
export function traceLines(events: RunEvent[]): TraceLine[] {
  return events.map((event) => {
    const p = event.payload;
    switch (event.kind) {
      case "run_started":
        return line(event, "Run started", `planner ${str(p.planner, "fixture")}, budget ${num(p.max_steps)} steps`, "info");
      case "discovery":
        return line(event, `Discovered ${str(p.server)}`,
          `offered ${list(p.offered).length}, denied ${list(p.denied).length}, quarantined ${list(p.quarantined).length}`,
          "info");
      case "server_unavailable":
        return line(event, `Server unavailable: ${str(p.server)}`, str(p.error_type, "connection failed"), "warn");
      case "model_plan": {
        const proposed = list(p.proposed_tools);
        return line(event, `Model step ${num(p.step)}`,
          proposed.length ? `proposed ${proposed.join(", ")}` : "answered without a tool", "info");
      }
      case "policy_denied":
        return line(event, "Policy denied", `${str(p.tool)}: ${str(p.code)}`, "bad");
      case "tool_call_started":
        return line(event, "Tool call", str(p.tool), "info");
      case "tool_call_finished": {
        const flagged = list(p.injection_markers).length > 0;
        const detail = `${str(p.tool)} -> ${str(p.outcome)} (attempts ${num(p.attempts)}, ${num(p.duration_ms)} ms)` +
          (flagged ? ", instruction-like text flagged" : "");
        return line(event, "Tool result", detail, toolTone(str(p.outcome), flagged));
      }
      case "budget_checked":
        return line(event, "Budget check", `step ${num(p.step)} of ${num(p.max_steps)}`, "warn");
      case "final_answer":
        return line(event, "Final answer", `status ${str(p.status)}, ${num(p.steps)} steps`, "ok");
      case "run_finished":
        return line(event, "Run finished", str(p.status) + (p.error_code ? `: ${str(p.error_code)}` : ""),
          str(p.status) === "completed" ? "ok" : "warn");
      default:
        return line(event, event.kind, "", "muted");
    }
  });
}

function line(event: RunEvent, label: string, detail: string, tone: Tone): TraceLine {
  return { seq: event.seq, label, detail, tone };
}

export function toolTone(outcome: string, flagged = false): Tone {
  if (outcome === "unknown_outcome") return "bad";
  if (outcome === "ok" && !flagged) return "ok";
  if (outcome === "ok") return "warn";
  return "warn";
}
