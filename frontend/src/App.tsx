import { useCallback, useEffect, useState } from "react";
import type { FormEvent } from "react";
import {
  Activity, BookOpen, Braces, ChevronRight, CircleHelp, Code2, Database, ExternalLink, FileText, Layers,
  LogOut, Play, Plug, ShieldCheck, Square, X,
} from "lucide-react";
import type { LucideIcon } from "lucide-react";
import Knowledge from "./Knowledge";
import Quiz from "./Quiz";
import BookLink from "./BookLink";
import RunTrace from "./RunTrace";
import {
  canCancel, catalogSummary, formatStatus, isTerminal, MAX_STEP_CHOICES, SCENARIOS, validateRunInput,
} from "./logic";
import type { ApiOperation, AuditEvent, Run, RunDetail, Session, ToolCatalog, ToolView } from "./types";

const KNOWLEDGE_PAGES: { label: string; icon: LucideIcon }[] = [
  { label: "About this Project", icon: FileText },
  { label: "From the Book", icon: BookOpen },
  { label: "Code Explained", icon: Code2 },
  { label: "Tools & Frameworks", icon: Layers },
  { label: "Term Glossary", icon: BookOpen },
  { label: "API Explorer", icon: Braces },
];
const WORKSPACE_PAGES = ["Tool Catalog", "Agent Run", "Audit Log"];

function catalogCards(summary: { total: number; offered: number; denied: number; quarantined: number }): [string, string, string][] {
  const pad = (value: number) => String(value).padStart(2, "0");
  return [
    ["DISCOVERED", pad(summary.total), "Across in-scope servers"],
    ["OFFERED", pad(summary.offered), "Visible to the model"],
    ["DENIED", pad(summary.denied), "Not on the allowlist"],
    ["QUARANTINED", pad(summary.quarantined), "Instruction-like metadata"],
  ];
}

const message = (failure: unknown, fallback: string) => (failure instanceof Error ? failure.message : fallback);

function Badge({ status }: { status: string }) {
  return <span className={`status status-${status}`}><span />{formatStatus(status)}</span>;
}

function ToolCard({ tool }: { tool: ToolView }) {
  const access = tool.quarantined ? "quarantined" : tool.allowed ? "offered" : "denied";
  return <article className="card tool-row">
    <div className="card-heading">
      <div><span className="eyebrow">{tool.server}</span><h2><code>{tool.name}</code></h2></div>
      <div className="tool-badges">
        <span className={`status status-${access === "offered" ? "completed" : access === "denied" ? "unknown_outcome" : "failed"}`}><span />{access}</span>
        <span className="tag">{tool.read_only ? "read-only" : "side effects"}</span>
      </div>
    </div>
    <p className="tool-description">{tool.description || "No description."}</p>
    <small className="muted">Description is untrusted server text, shown here as data.</small>
    {tool.reasons.length > 0 && <ul className="reason-list">{tool.reasons.map((reason) => <li key={reason}>{reason}</li>)}</ul>}
  </article>;
}

export default function App() {
  const [page, setPage] = useState("Tool Catalog");
  const [key, setKey] = useState("");
  const [keyDraft, setKeyDraft] = useState("");
  const [session, setSession] = useState<Session | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [catalog, setCatalog] = useState<ToolCatalog | null>(null);
  const [runs, setRuns] = useState<Run[]>([]);
  const [selectedRunId, setSelectedRunId] = useState("");
  const [runDetail, setRunDetail] = useState<RunDetail | null>(null);
  const [goal, setGoal] = useState(SCENARIOS[0].goal);
  const [purpose, setPurpose] = useState("Answer a policy question with a cited tool result");
  const [selectedServers, setSelectedServers] = useState<string[]>([]);
  const [maxSteps, setMaxSteps] = useState(4);
  const [audit, setAudit] = useState<AuditEvent[]>([]);
  const [module, setModule] = useState("runs");
  const [source, setSource] = useState("");
  const [operations, setOperations] = useState<ApiOperation[]>([]);
  const [swagger, setSwagger] = useState(false);

  const api = useCallback(async <T,>(path: string, init?: RequestInit): Promise<T> => {
    const response = await fetch(path, {
      ...init,
      headers: { "Content-Type": "application/json", "X-API-Key": key, ...init?.headers },
    });
    const data = response.status === 204 ? null : await response.json();
    if (!response.ok) throw new Error(`${data?.error?.code || response.status}: ${data?.error?.message || "Request failed"}`);
    return data as T;
  }, [key]);

  const apiText = useCallback(async (path: string): Promise<string> => {
    const response = await fetch(path, { headers: { "X-API-Key": key } });
    if (!response.ok) throw new Error(`Request failed with status ${response.status}`);
    return response.text();
  }, [key]);

  const loadCatalog = useCallback(async () => {
    setBusy(true);
    try {
      setCatalog(await api<ToolCatalog>("/api/v1/tools"));
    } catch (failure) {
      setError(message(failure, "Tool discovery failed"));
    } finally {
      setBusy(false);
    }
  }, [api]);

  const refreshRuns = useCallback(async () => {
    try {
      setRuns(await api<Run[]>("/api/v1/runs?limit=20"));
    } catch (failure) {
      setError(message(failure, "Run list failed"));
    }
  }, [api]);

  useEffect(() => {
    if (session && page === "Tool Catalog") void loadCatalog();
  }, [session, page, loadCatalog]);

  useEffect(() => {
    if (session && page === "Agent Run") void refreshRuns();
  }, [session, page, refreshRuns]);

  // The live run: poll the persisted run resource until it reaches a terminal state.
  useEffect(() => {
    if (!session || !selectedRunId) { setRunDetail(null); return; }
    let disposed = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const poll = async () => {
      try {
        const detail = await api<RunDetail>(`/api/v1/runs/${selectedRunId}`);
        if (disposed) return;
        setRunDetail(detail);
        if (isTerminal(detail.status)) void refreshRuns();
        else timer = setTimeout(() => { void poll(); }, 400);
      } catch (failure) {
        if (!disposed) setError(message(failure, "Run refresh failed"));
      }
    };
    void poll();
    return () => { disposed = true; clearTimeout(timer); };
  }, [api, refreshRuns, selectedRunId, session]);

  useEffect(() => {
    if (!session || page !== "Audit Log") return;
    let disposed = false;
    api<AuditEvent[]>("/api/v1/audit?limit=100").then((events) => {
      if (!disposed) setAudit(events);
    }).catch((failure: unknown) => {
      if (!disposed) setError(message(failure, "Audit load failed"));
    });
    return () => { disposed = true; };
  }, [api, page, session]);

  useEffect(() => {
    if (page !== "Code Explained" || !session) return;
    let disposed = false;
    setSource("");
    apiText(`/api/v1/code/${module}`).then((text) => {
      if (!disposed) setSource(text);
    }).catch((failure: unknown) => {
      if (!disposed) setError(message(failure, "Source loading failed"));
    });
    return () => { disposed = true; };
  }, [apiText, module, page, session]);

  useEffect(() => {
    if (page !== "API Explorer") return;
    let disposed = false;
    fetch("/openapi.json").then((response) => response.json()).then((schema: { paths: Record<string, Record<string, { summary?: string }>> }) => {
      if (!disposed) setOperations(Object.entries(schema.paths).flatMap(([path, methods]) =>
        Object.entries(methods).filter(([method]) => ["get", "post"].includes(method))
          .map(([method, operation]) => ({ path, method, summary: operation.summary || path }))));
    }).catch((failure: unknown) => {
      if (!disposed) setError(message(failure, "OpenAPI loading failed"));
    });
    return () => { disposed = true; };
  }, [page]);

  const connect = async (event: FormEvent) => {
    event.preventDefault(); setBusy(true); setError("");
    try {
      const response = await fetch("/api/v1/session", { headers: { "X-API-Key": keyDraft } });
      const result = await response.json();
      if (!response.ok) throw new Error(result.error?.message || "Connection failed");
      setKey(keyDraft); setKeyDraft(""); setSession(result as Session);
      setSelectedServers([]);
    } catch (failure) { setError(message(failure, "Connection failed")); }
    finally { setBusy(false); }
  };

  const startRun = async (event: FormEvent) => {
    event.preventDefault();
    const problem = validateRunInput(goal, purpose);
    if (problem) { setError(problem); return; }
    setBusy(true); setError("");
    try {
      const created = await api<Run>("/api/v1/runs", {
        method: "POST",
        headers: { "Idempotency-Key": crypto.randomUUID() },
        body: JSON.stringify({ goal, purpose, servers: selectedServers, max_steps: maxSteps, deadline_seconds: 20 }),
      });
      setRunDetail(null);
      setSelectedRunId(created.id);
      setRuns((previous) => [created, ...previous.filter((run) => run.id !== created.id)]);
    } catch (failure) { setError(message(failure, "Run could not start")); }
    finally { setBusy(false); }
  };

  const cancelRun = async (id: string) => {
    try {
      await api<Run>(`/api/v1/runs/${id}/cancel`, { method: "POST" });
    } catch (failure) { setError(message(failure, "Cancellation failed")); }
  };

  const toggleServer = (name: string) => {
    setSelectedServers((previous) => previous.includes(name) ? previous.filter((item) => item !== name) : [...previous, name]);
  };

  const summary = catalogSummary(catalog?.tools ?? []);
  const nav = (label: string, Icon: LucideIcon, sub = false) => <button key={label}
    className={`nav-item ${page === label ? "active" : ""} ${sub ? "sub" : ""}`}
    aria-current={page === label ? "page" : undefined} onClick={() => setPage(label)}>
    <Icon size={17} /><span>{label}</span>{page === label && <span className="nav-indicator" />}</button>;
  const workspaceIcons: LucideIcon[] = [Plug, Play, ShieldCheck];

  return <div className="app-shell">
    <aside className="sidebar">
      <div className="brand"><div className="brand-icon"><Database size={23} /></div><div>AGENT<span>ENGINEERING LABS</span></div></div>
      <div className="project-switch"><span className="project-icon">21</span><div>MCP Client<small>Volume 05 / Project 21</small></div><ChevronRight size={15} /></div>
      <nav aria-label="Main navigation">
        <span className="nav-label">WORKSPACE</span>
        {WORKSPACE_PAGES.map((label, index) => nav(label, workspaceIcons[index]))}
        <span className="nav-label knowledge-label"><BookOpen size={13} /> KNOWLEDGE BASE</span>
        {KNOWLEDGE_PAGES.map(({ label, icon }) => nav(label, icon, true))}
      </nav>
      <div className="sidebar-bottom">
        {nav("Check My Understanding", CircleHelp)}
        <div className="environment"><span className={`connection-dot ${session ? "online" : ""}`} />
          <div>{session ? "Connected workspace" : "Workspace disconnected"}<small>{session ? `${session.tenant_id} / ${session.role}` : "Connect with your API key"}</small></div>
          {session && <button className="icon-button" aria-label="Disconnect" onClick={() => {
            setKey(""); setSession(null); setCatalog(null); setRuns([]); setSelectedRunId(""); setRunDetail(null); setAudit([]);
          }}><LogOut size={15} /></button>}</div>
      </div>
    </aside>
    <div className="main-shell">
      <header className="topbar"><div>Projects <ChevronRight size={13} /> <span>P21</span><ChevronRight size={13} /><strong>{page}</strong></div>
        <span className="top-label"><ShieldCheck size={14} /> Deny by default. Untrusted by design.</span></header>
      <main>
        {error && <div className="error-banner" role="alert">{error}<button aria-label="Dismiss error" onClick={() => setError("")}><X size={16} /></button></div>}
        {!session && <form className="connection-card card" onSubmit={(event) => { void connect(event); }}>
          <div><strong>Connect to your learning workspace</strong><p>Use P21_API_KEY from your local .env. The key stays in memory and is cleared on refresh.</p></div>
          <label className="sr-only" htmlFor="api-key">API key</label>
          <input id="api-key" type="password" autoComplete="off" placeholder="Enter your API key" value={keyDraft} onChange={(event) => setKeyDraft(event.target.value)} required />
          <button className="primary" disabled={busy}>{busy ? "Connecting..." : "Connect"}</button>
        </form>}

        {page === "Tool Catalog" && <section className="fade-in">
          <div className="page-title"><div><span className="eyebrow">CAPABILITY DISCOVERY / tools/list</span>
            <h1>Discovered tools and their policy</h1>
            <p>Each connected server is asked for its tools. Only allowlisted tools without instruction-like descriptions can be offered to the model.</p></div>
            <button className="secondary" disabled={!session || busy} onClick={() => { void loadCatalog(); }}><Activity size={14} /> Refresh catalog</button></div>
          <div className="stat-grid">
            {catalogCards(summary).map(([label, value, caption]) =>
              <article className="stat-card" key={label}><span>{label}</span><strong>{value}</strong><small>{caption}</small></article>)}
          </div>
          {catalog?.server_errors.map((item) => <div className="notice" key={item.server}>
            {item.server}: {item.message} ({item.code}). Other servers are unaffected.</div>)}
          {!catalog && <div className="empty card"><Plug /><h3>{session ? "Loading the catalog" : "Connect to discover tools"}</h3></div>}
          <div className="tool-list">{catalog?.tools.map((tool) => <ToolCard key={`${tool.server}-${tool.name}`} tool={tool} />)}</div>
        </section>}

        {page === "Agent Run" && <section className="fade-in">
          <div className="page-title"><div><span className="eyebrow">LIVE AGENT RUN / LANGGRAPH</span>
            <h1>Ask the agent. Watch every tool decision.</h1>
            <p>The model proposes tool calls. The gateway checks policy, invokes with a deadline, and records each step below.</p></div>
            <span className="chapter-tag"><ShieldCheck size={14} /> {session?.policy_version ?? "p21-policy-v1"}</span></div>
          <div className="lab-grid">
            <form className="card configuration" onSubmit={(event) => { void startRun(event); }}>
              <span className="eyebrow">SCENARIOS</span>
              <div className="scenario-grid">{SCENARIOS.map((scenario) => <button type="button" key={scenario.label}
                className="secondary small" title={scenario.note} onClick={() => setGoal(scenario.goal)}>{scenario.label}</button>)}</div>
              <label className="purpose-label">Goal<textarea aria-label="Goal" value={goal} maxLength={500} rows={3} onChange={(event) => setGoal(event.target.value)} /></label>
              <label className="purpose-label">Purpose<input aria-label="Purpose" value={purpose} maxLength={200} onChange={(event) => setPurpose(event.target.value)} /></label>
              <fieldset className="server-picker"><legend>Servers in scope</legend>
                {(session?.servers ?? []).map((name) => <label key={name} className="check-row">
                  <input type="checkbox" checked={selectedServers.includes(name)} onChange={() => toggleServer(name)} />{name}</label>)}
                {selectedServers.length === 0 && <small className="muted">None selected: every configured server is in scope.</small>}
              </fieldset>
              <label className="purpose-label">Max steps<select aria-label="Max steps" value={maxSteps} onChange={(event) => setMaxSteps(Number(event.target.value))}>
                {MAX_STEP_CHOICES.map((value) => <option key={value} value={value}>{value}</option>)}</select></label>
              <button className="primary" disabled={!session || busy}><Play size={14} /> Start run</button>
            </form>
            <div className="card run-panel">
              {!runDetail && <div className="empty"><Activity /><h3>No run selected</h3><p>Start a run, or choose one below to see its trace.</p></div>}
              {runDetail && <>
                <div className="card-heading"><div><span className="eyebrow">RUN {runDetail.id.slice(0, 8)}</span><h2>{runDetail.goal}</h2></div><Badge status={runDetail.status} /></div>
                <div className="mini-metrics">
                  <div><strong>{runDetail.steps} / {runDetail.max_steps}</strong><span>steps used</span></div>
                  <div><strong>{runDetail.events.filter((event) => event.kind === "tool_call_finished").length}</strong><span>tool calls</span></div>
                  <div><strong>{runDetail.error_code ?? "none"}</strong><span>error code</span></div>
                </div>
                {runDetail.final_answer && <p className="final-answer"><strong>Answer:</strong> {runDetail.final_answer}</p>}
                {canCancel(runDetail.status) && <button className="danger small" onClick={() => { void cancelRun(runDetail.id); }}><Square size={12} /> Cancel run</button>}
                <RunTrace events={runDetail.events} />
              </>}
            </div>
          </div>
          <div className="section-subheading"><div><span className="eyebrow">RECENT RUNS</span><h2>This tenant</h2></div></div>
          <div className="run-list">{runs.length === 0 && <p className="muted">No runs yet.</p>}
            {runs.map((run) => <button key={run.id} className={`card run-row ${selectedRunId === run.id ? "selected-row" : ""}`}
              onClick={() => setSelectedRunId(run.id)}><span>{run.goal}</span><Badge status={run.status} /></button>)}</div>
        </section>}

        {page === "Audit Log" && <section className="fade-in">
          <div className="page-title"><div><span className="eyebrow">AUDIT / TENANT-SCOPED</span><h1>Audit events</h1>
            <p>Run creation, policy decisions, tool calls and run completion. Only this tenant's events are listed.</p></div></div>
          <div className="card audit-table">{audit.length === 0 && <p className="muted">No audit events yet.</p>}
            {audit.map((event) => <div className="audit-row" key={event.id}>
              <code>{event.action}</code><span>{event.resource.slice(0, 40)}</span><Badge status={event.outcome === "denied" ? "unknown_outcome" : event.outcome} />
              <small>{new Date(event.created_at).toLocaleTimeString()}</small></div>)}</div>
        </section>}

        {page === "API Explorer" && <section className="fade-in">
          <div className="page-title"><div><span className="eyebrow">VERSIONED CONTRACTS / OPENAPI 3.1</span><h1>API Explorer</h1><p>Every operation below is loaded from the running backend's OpenAPI schema.</p></div>
            <a className="secondary" href="/docs" target="_blank" rel="noreferrer">Open Swagger <ExternalLink size={14} /></a></div>
          <div className="notice">Send X-API-Key on protected routes. Swagger authorization is separate and is not persisted.</div>
          <div className="api-list">{operations.map((operation) => <article className="card api-row" key={`${operation.method}${operation.path}`}>
            <span className={`http-method ${operation.method}`}>{operation.method.toUpperCase()}</span><div><code>{operation.path}</code><p>{operation.summary}</p></div><Braces size={18} className="muted" />
          </article>)}</div>
          <button className="primary" onClick={() => setSwagger(!swagger)}>{swagger ? "Hide" : "Show"} interactive Swagger</button>
          {swagger && <iframe className="swagger-frame" title="Interactive Swagger API documentation" src="/docs" />}
          <div className="knowledge-grid api-examples"><article className="card"><h2>Start a run</h2><pre>{JSON.stringify({
            goal: "What does the leave policy say about carry-over?", purpose: "Answer a policy question", servers: [], max_steps: 3, deadline_seconds: 20,
          }, null, 2)}</pre></article><article className="card"><h2>Actionable failure codes</h2>
            <p><b>401</b> AUTHENTICATION_REQUIRED</p><p><b>403</b> ROLE_REQUIRED / IDENTITY_MISMATCH</p>
            <p><b>404</b> RUN_NOT_FOUND</p><p><b>409</b> IDEMPOTENCY_CONFLICT / RUN_NOT_CANCELLABLE</p>
            <p><b>422</b> VALIDATION_FAILED / SERVER_NOT_CONFIGURED</p><p><b>429</b> RATE_LIMITED</p>
            <p><b>503</b> DEPENDENCY_UNAVAILABLE</p></article></div>
        </section>}

        {KNOWLEDGE_PAGES.some(({ label }) => label === page) && page !== "API Explorer" && <Knowledge page={page} module={module} setModule={setModule} source={source} />}
        {page === "From the Book" && <BookLink />}
        {page === "Check My Understanding" && <Quiz />}
        <footer><span>P21 / MCP Client</span><span>Learning project. Fixture servers by default. No production certification.</span></footer>
      </main>
    </div>
  </div>;
}
