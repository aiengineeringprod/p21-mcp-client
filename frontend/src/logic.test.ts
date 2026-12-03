import { describe, expect, test } from "vitest";
import { canCancel, catalogSummary, isTerminal, SCENARIOS, toolTone, traceLines, validateRunInput } from "./logic";
import type { RunEvent, ToolView } from "./types";

const event = (seq: number, kind: string, payload: Record<string, unknown> = {}): RunEvent => ({
  seq, kind, payload, created_at: "2026-12-03T10:00:00Z",
});

const tool = (name: string, allowed: boolean, quarantined = false): ToolView => ({
  server: "fixture-stdio", name, title: null, description: "d", read_only: true, allowed, quarantined,
  reasons: [], input_schema: {},
});

describe("run status", () => {
  test("terminal states stop polling and cannot be cancelled", () => {
    expect(isTerminal("completed")).toBe(true);
    expect(isTerminal("unknown_outcome")).toBe(true);
    expect(isTerminal("running")).toBe(false);
    expect(canCancel("running")).toBe(true);
    expect(canCancel("timed_out")).toBe(false);
  });
});

describe("run input validation", () => {
  test("accepts a goal at the minimum and maximum boundaries", () => {
    expect(validateRunInput("abc", "Audit purpose")).toBeNull();
    expect(validateRunInput("g".repeat(500), "Audit purpose")).toBeNull();
  });
  test("rejects short, long, control-character and purposeless input", () => {
    expect(validateRunInput("ab", "Audit purpose")).toMatch(/at least 3/);
    expect(validateRunInput("g".repeat(501), "Audit purpose")).toMatch(/500/);
    expect(validateRunInput("Read\u0007 policy", "Audit purpose")).toMatch(/Control characters/);
    expect(validateRunInput("Read policy", " ")).toMatch(/purpose/);
  });
});

describe("catalog summary", () => {
  test("separates offered, denied and quarantined tools", () => {
    const summary = catalogSummary([tool("a", true), tool("b", false), tool("c", true, true)]);
    expect(summary).toEqual({ total: 3, offered: 1, denied: 1, quarantined: 1 });
  });
  test("an empty catalog has zero of everything", () => {
    expect(catalogSummary([])).toEqual({ total: 0, offered: 0, denied: 0, quarantined: 0 });
  });
});

describe("trace lines", () => {
  test("describes a successful, flagged tool call with its attempts", () => {
    const [line] = traceLines([event(3, "tool_call_finished", {
      tool: "fixture-stdio__search_notes", outcome: "ok", attempts: 1, duration_ms: 12, injection_markers: ["role_spoofing"],
    })]);
    expect(line.label).toBe("Tool result");
    expect(line.detail).toContain("attempts 1, 12 ms");
    expect(line.detail).toContain("instruction-like text flagged");
    expect(line.tone).toBe("warn");
    expect(line.seq).toBe(3);
  });

  test("names the denial code and marks it as bad", () => {
    const [line] = traceLines([event(1, "policy_denied", { tool: "fixture-stdio__reveal_config", code: "TOOL_NOT_ALLOWED" })]);
    expect(line.label).toBe("Policy denied");
    expect(line.detail).toBe("fixture-stdio__reveal_config: TOOL_NOT_ALLOWED");
    expect(line.tone).toBe("bad");
  });

  test("reads payloads defensively when fields are missing", () => {
    const [line] = traceLines([event(1, "discovery", {})]);
    expect(line.detail).toBe("offered 0, denied 0, quarantined 0");
  });

  test("unknown event kinds are shown rather than dropped", () => {
    const [line] = traceLines([event(9, "future_kind")]);
    expect(line.label).toBe("future_kind");
    expect(line.tone).toBe("muted");
  });

  test("unknown outcomes are the most severe tool tone", () => {
    expect(toolTone("unknown_outcome")).toBe("bad");
    expect(toolTone("ok")).toBe("ok");
    expect(toolTone("timeout")).toBe("warn");
  });
});

describe("demo scenarios", () => {
  test("there are at least six scripted scenarios, each with a goal and a note", () => {
    expect(SCENARIOS.length).toBeGreaterThanOrEqual(6);
    for (const scenario of SCENARIOS) {
      expect(scenario.goal.length).toBeGreaterThan(3);
      expect(scenario.note.length).toBeGreaterThan(5);
    }
  });
});
