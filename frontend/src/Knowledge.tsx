import { ArrowRight, BookOpen, CheckCircle2, Code2, Layers, ShieldCheck } from "lucide-react";
import { glossary, tools } from "./knowledge-data";

export const CODE_TABS: [string, string][] = [
  ["runs", "Run lifecycle, deadlines, cancellation"],
  ["gateway", "Policy gate, invocation and trace events"],
  ["graph", "LangGraph plan, act and budget loop"],
  ["planner", "Fixture and Azure planners"],
  ["policy", "Allowlist, quarantine and argument checks"],
  ["untrusted", "Sanitizing and framing untrusted text"],
  ["discovery", "tools/list paging and classification"],
  ["invocation", "Deadlines, retries and unknown outcomes"],
  ["stdio", "stdio transport"],
  ["http", "Streamable HTTP transport"],
  ["fixture", "In-repo MCP fixture server"],
  ["api", "HTTP routes, roles and idempotency"],
];

/** Inline SVG: the three MCP calls a client makes, animated left to right (static under reduced motion). */
export function HandshakeInfographic() {
  const steps = [
    ["initialize", "capabilities agreed"],
    ["tools/list", "paged, classified"],
    ["tools/call", "deadline applied"],
  ];
  return <figure className="infographic" aria-label="MCP client session: initialize, list tools, call a tool">
    <svg viewBox="0 0 900 200" role="img" aria-labelledby="handshake-title">
      <title id="handshake-title">Client and MCP server exchange JSON-RPC messages</title>
      <rect x={40} y={30} width={170} height={120} rx={12} />
      <text x={125} y={80} textAnchor="middle">MCP client</text>
      <text x={125} y={102} textAnchor="middle" className="infographic-caption">policy + gateway</text>
      <rect x={690} y={30} width={170} height={120} rx={12} />
      <text x={775} y={80} textAnchor="middle">MCP server</text>
      <text x={775} y={102} textAnchor="middle" className="infographic-caption">stdio or HTTP</text>
      {steps.map(([label, caption], index) => {
        const y = 52 + index * 30;
        return <g key={label} className="infographic-node" style={{ animationDelay: `${index * 0.15}s` }}>
          <line x1={210} y1={y} x2={690} y2={y} className="infographic-link" />
          <text x={450} y={y - 6} textAnchor="middle">{label}</text>
          <text x={450} y={y + 12} textAnchor="middle" className="infographic-caption">{caption}</text>
        </g>;
      })}
      <circle r={6} className="infographic-dot"><animateMotion dur="4s" repeatCount="indefinite" path="M 210 52 L 690 52" /></circle>
      <text x={450} y={185} textAnchor="middle" className="infographic-caption">
        Every message is JSON-RPC. The client never trusts a tool it has not classified.</text>
    </svg>
  </figure>;
}

/** Inline SVG: the agent loop with the policy gate between proposal and invocation. */
export function AgentLoopInfographic() {
  const nodes = ["Model plans", "Policy gate", "Invoke with deadline", "Frame as data", "Budget check"];
  return <figure className="infographic" aria-label="Agent loop: plan, policy gate, invoke, frame, budget">
    <svg viewBox="0 0 900 190" role="img" aria-labelledby="loop-title">
      <title id="loop-title">Plan, gate, invoke, frame and budget</title>
      {nodes.map((label, index) => {
        const x = 10 + index * 178;
        return <g key={label} className="infographic-node" style={{ animationDelay: `${index * 0.12}s` }}>
          <rect x={x} y={44} width={150} height={60} rx={12} />
          <text x={x + 75} y={80} textAnchor="middle">{label}</text>
          {index < nodes.length - 1 && <line x1={x + 150} y1={74} x2={x + 178} y2={74} className="infographic-link" />}
        </g>;
      })}
      <path d="M 790 104 C 790 160, 85 160, 85 104" className="infographic-return" />
      <text x={440} y={170} textAnchor="middle" className="infographic-caption">
        Loop until the model answers or the step budget is spent. The model proposes; only the gate disposes.</text>
      <circle r={6} className="infographic-dot"><animateMotion dur="6s" repeatCount="indefinite" path="M 85 74 L 813 74" /></circle>
    </svg>
  </figure>;
}

/** Inline SVG: what happens to a call that fails, split by whether the tool declared itself read-only. */
export function RetryInfographic() {
  return <figure className="infographic" aria-label="Retry rule: read-only tools retry once, side-effecting tools report unknown outcome">
    <svg viewBox="0 0 900 180" role="img" aria-labelledby="retry-title">
      <title id="retry-title">Retry and unknown-outcome rule</title>
      <rect x={20} y={20} width={260} height={56} rx={10} className="chunk-box" />
      <text x={150} y={45} textAnchor="middle">Read-only tool times out</text>
      <text x={150} y={63} textAnchor="middle" className="infographic-caption">retry once, then timeout</text>
      <rect x={20} y={100} width={260} height={56} rx={10} className="overlap-box" />
      <text x={150} y={125} textAnchor="middle">Side-effecting tool times out</text>
      <text x={150} y={143} textAnchor="middle" className="infographic-caption">no retry, unknown_outcome</text>
      <text x={330} y={50} className="infographic-caption">Repeating a side effect can create a second ticket.</text>
      <text x={330} y={70} className="infographic-caption">A timeout is not proof that nothing happened.</text>
      <text x={330} y={130} className="infographic-caption">Operators verify with the server, then decide.</text>
    </svg>
  </figure>;
}

/** Inline SVG: content crosses the trust boundary only as sanitized, framed data. */
export function TrustInfographic() {
  return <figure className="infographic" aria-label="Trust boundary: sanitize, scan, quarantine, frame, gate">
    <svg viewBox="0 0 900 150" role="img" aria-labelledby="trust-title">
      <title id="trust-title">Untrusted text is sanitized, scanned and framed</title>
      {["Strip control chars", "Cap length", "Scan for instructions", "Quarantine if unsafe", "Frame as data"].map((label, index) => {
        const x = 10 + index * 178;
        return <g key={label} className="infographic-node" style={{ animationDelay: `${index * 0.1}s` }}>
          <rect x={x} y={40} width={150} height={60} rx={12} />
          <text x={x + 75} y={70} textAnchor="middle">{label}</text>
        </g>;
      })}
      <text x={450} y={130} textAnchor="middle" className="infographic-caption">
        The scan informs review; the deny-by-default allowlist decides. Neither depends on the model behaving.</text>
    </svg>
  </figure>;
}

export function Architecture() {
  return <div className="architecture" aria-label="Discover, gate, invoke, record">
    {[["01", "Discover", "tools/list per server"], ["02", "Classify", "allowlist, quarantine"],
      ["03", "Gate", "schema check, deny by default"], ["04", "Invoke", "deadline, bounded retry"]].map(
      ([number, title, caption], index) => <div className="arch-pair" key={number}>
        <div className={`arch-node node-${index}`}><span>{number}</span><strong>{title}</strong><small>{caption}</small></div>
        {index < 3 && <ArrowRight className="flow-arrow" size={18} />}
      </div>)}
  </div>;
}

export default function Knowledge({ page, module, setModule, source }: {
  page: string; module: string; setModule: (module: string) => void; source: string;
}) {
  return <section className="fade-in">
    <div className="section-heading"><span className="eyebrow">KNOWLEDGE BASE / P21</span>
      <h1>{page}</h1><p>MCP client design, the trust decisions behind it, and what is deliberately out of scope.</p></div>
    {page === "About this Project" && <>
      <article className="hero knowledge-hero"><div><span className="pill">THEME / MCP</span>
        <h2>Discover tools. Gate every call.<br />Treat what comes back as data.</h2>
        <p>A Model Context Protocol client built on the official Python SDK. It connects over stdio and streamable HTTP, classifies each server's tools against an allowlist, and runs a LangGraph agent that can only call what policy permits.</p></div>
        <ShieldCheck size={100} strokeWidth={1} /></article>
      <HandshakeInfographic />
      <div className="knowledge-grid">
        <article className="card"><BookOpen className="teal" /><h2>Capability discovery</h2>
          <p>Each server is asked for tools/list at run start. Every tool is classified as allowed or denied, and quarantined if its description contains instructions.</p></article>
        <article className="card"><Layers className="teal" /><h2>Deadlines and retries</h2>
          <p>Each tool call has a deadline. Only tools that declare themselves read-only are retried, once by default. A side effect that times out is reported as unknown.</p></article>
        <article className="card"><ShieldCheck className="teal" /><h2>Untrusted input</h2>
          <p>Descriptions and results are sanitized, capped, scanned and framed as data. The allowlist is enforced outside the model, so injected text cannot widen what the agent may call.</p></article>
        <article className="card"><CheckCircle2 className="teal" /><h2>Honest limits</h2>
          <p>One fixture server is used for tests. Azure chat was not called in this verification. No OAuth, no sampling, no resources or prompts, and no production certification.</p></article>
      </div>
      <AgentLoopInfographic />
      <TrustInfographic />
      <RetryInfographic />
      <Architecture />
    </>}
    {page === "Term Glossary" && <div className="glossary-grid">{glossary.map(([term, definition], index) =>
      <article className="card" key={term}><span className="term-number">{String(index + 1).padStart(2, "0")}</span>
        <h2>{term}</h2><p>{definition}</p></article>)}</div>}
    {page === "Tools & Frameworks" && <div className="tools-grid">{tools.map(([name, description, tag]) =>
      <article className="card tool-card" key={name}><span className="tag">{tag}</span><Layers size={24} className="teal" />
        <h2>{name}</h2><p>{description}</p></article>)}</div>}
    {page === "Code Explained" && <>
      <div className="card code-intro"><Code2 className="teal" /><div><h2>Read the code that is actually running</h2>
        <p>These are allowlisted backend source files, read from the API container. Configuration and secrets are never exposed.</p></div></div>
      <div className="tabs" role="tablist">{CODE_TABS.map(([name]) =>
        <button key={name} className={module === name ? "selected" : ""} onClick={() => setModule(name)}>{name}.py</button>)}</div>
      <div className="code-caption">{CODE_TABS.find(([name]) => name === module)?.[1]}</div>
      <pre className="source-code"><code>{source || "Connect to the API to load source."}</code></pre>
    </>}
  </section>;
}
