export interface Question {
  prompt: string;
  options: string[];
  correct: number;
  explanation: string;
}

export const glossary: [string, string][] = [
  ["MCP", "Model Context Protocol. A JSON-RPC protocol through which a client discovers and calls tools, resources and prompts that a server offers."],
  ["MCP client", "The side that opens a session, lists a server's tools and calls them. This project is the client."],
  ["stdio transport", "The client starts the server as a child process and exchanges JSON-RPC messages over its standard input and output."],
  ["Streamable HTTP transport", "The client POSTs JSON-RPC to one endpoint. The server may answer with JSON or an SSE stream."],
  ["tools/list", "The request that returns a server's tool names, descriptions, input schemas and annotations. It is paged with a cursor."],
  ["tools/call", "The request that invokes one tool with arguments and returns content blocks and an isError flag."],
  ["Allowlist", "The per-server list of tool names the client may expose. Anything not on it is denied by default."],
  ["Quarantine", "A tool whose description contains instruction-like text is hidden from the model and cannot be called."],
  ["Untrusted content", "Tool descriptions and results that come from a server the platform does not control. They are data, never instructions."],
  ["Readonly hint", "A server's annotation claiming a tool has no side effects. The client trusts it only to decide on retries."],
  ["Unknown outcome", "A side-effecting call that timed out or lost its transport. It may have acted, so it is not retried."],
  ["Deadline", "The time limit for one tool call and for the whole run. Expiry is recorded as a distinct outcome."],
  ["Step budget", "The maximum number of model turns in a run. The graph stops when the budget is spent, even if the model wants more."],
  ["LangGraph", "A state-graph runtime. Here it owns the plan, act and budget nodes and the edges between them."],
  ["Idempotency-Key", "A client-chosen key that makes a POST safe to repeat. The same key with the same body returns the original run."],
  ["Trace event", "One persisted, ordered step of a run: discovery, plan, policy decision, tool result or final answer."],
];

export const tools: [string, string, string][] = [
  ["Official mcp Python SDK", "ClientSession, stdio_client and streamable_http_client. The protocol is not reimplemented here.", "MCP"],
  ["LangGraph", "The agent loop as a state graph with plan, act and budget nodes.", "Orchestration"],
  ["LangChain Core", "Message types and tool-call structures shared by the planner and the graph.", "Models"],
  ["Azure OpenAI (optional)", "A chat deployment with function tools, behind the planner interface. Fixture mode is the default.", "Model"],
  ["FastAPI + Pydantic v2", "Strict request contracts, dependency-based authentication and generated OpenAPI.", "API"],
  ["jsonschema", "Validates tool arguments against each tool's advertised input schema before any call.", "Policy"],
  ["SQLAlchemy 2 + asyncpg", "Durable runs, ordered events, idempotency keys and tenant-scoped audit rows.", "Data"],
  ["PostgreSQL 16", "The system of record. The schema is created at startup and mirrored in deploy/init.sql.", "Storage"],
  ["OpenTelemetry", "Spans for run, plan, policy check and tool call, exported when an OTLP endpoint is set.", "Traces"],
  ["Prometheus client", "Counters for runs, tool calls and policy decisions, plus a run-duration histogram.", "Metrics"],
  ["React 19 + Vite", "The tool catalog, live run trace, audit view and learning UI.", "UI"],
  ["Vitest + Playwright", "Unit tests for logic and quiz state, plus browser screenshots and an end-to-end check.", "Testing"],
];

const T1 = "MCP Protocol";
const T2 = "Discovery & Invocation";
const T3 = "Security & Untrusted Input";
const T4 = "Reliability & Observability";

export const quizzes: Record<string, Question[]> = {
  [T1]: [
    { prompt: "Which two transports does this client support?", options: ["gRPC and WebSocket", "stdio and streamable HTTP", "SMTP and IMAP", "Only stdio"], correct: 1, explanation: "The official SDK is used for both: stdio_client for a child process and streamable_http_client for one HTTP endpoint." },
    { prompt: "What does a stdio server exchange with the client?", options: ["Binary frames over a socket", "JSON-RPC messages over standard input and output", "HTML pages", "Shared memory"], correct: 1, explanation: "The client launches the server process and speaks JSON-RPC on its pipes. No network port is opened." },
    { prompt: "Why is tools/list paged?", options: ["To hide tools from the model", "A server may return tools across several pages, linked by a cursor", "To reduce the schema size", "Because JSON cannot hold arrays"], correct: 1, explanation: "discover_tools follows nextCursor and stops after a bounded number of pages so a misbehaving server cannot loop forever." },
    { prompt: "What must happen before tools/call is useful?", options: ["The server must restart", "The session must be initialised, which the transport helpers do", "The model must return a token", "A database row must exist"], correct: 1, explanation: "Both transport helpers call session.initialize() before yielding the session to the caller." },
    { prompt: "What is the role of the inputSchema a server advertises?", options: ["Documentation only", "The shape the client validates arguments against before invoking", "A list of prompts", "The retry policy"], correct: 1, explanation: "authorize() checks arguments with jsonschema against the advertised schema. Mismatches are denied as ARGUMENTS_INVALID." },
    { prompt: "What does an isError result from tools/call mean?", options: ["The transport failed", "The tool ran and reported a failure", "The tool was denied by policy", "The server is offline"], correct: 1, explanation: "It is a tool-level outcome (tool_error). Transport failures and timeouts are separate outcomes." },
    { prompt: "Which claim does this project refuse to make?", options: ["That MCP is an open protocol", "That the fixture server proves every MCP server is safe", "That the SDK does JSON-RPC", "That stdio uses pipes"], correct: 1, explanation: "The fixture is one controlled server. It exercises the client's guard rails; it is not evidence about other servers." },
  ],
  [T2]: [
    { prompt: "Where does the client learn a server's tools?", options: ["From the model's memory", "From tools/list on each connected server, at discovery time", "From a static file only", "From the run's final answer"], correct: 1, explanation: "discover_tools runs for every in-scope server when a run starts, and when the Tool Catalog is opened." },
    { prompt: "Which tools does the model see?", options: ["Every tool a server advertises", "Only tools that are allowed and not quarantined", "Only read-only tools", "Only tools named in the goal"], correct: 1, explanation: "ToolGateway.specs includes a tool only when record.offered is true." },
    { prompt: "What is the qualified name used for a tool offered to the model?", options: ["The bare tool name", "server__tool, so two servers can expose the same tool name", "A random ID", "The server URL"], correct: 1, explanation: "qualified_name joins the server and tool names. Names longer than 64 characters are quarantined." },
    { prompt: "If the model proposes a tool that no server offers, what happens?", options: ["The call is made anyway", "The gateway denies it as TOOL_NOT_FOUND or TOOL_NOT_ALLOWED", "The run crashes", "The planner retries silently"], correct: 1, explanation: "The planner is not trusted to choose. The gateway resolves every proposal and answers with a denial message to the model." },
    { prompt: "Why is the description of a tool sanitized before it reaches the model?", options: ["To make it shorter for billing", "Control characters are removed and the text is capped, because the server wrote it", "To translate it", "To add the server's signature"], correct: 1, explanation: "Descriptions are untrusted text. They are cleaned, truncated to 400 characters and scanned." },
    { prompt: "What does discovery report for a server that cannot be reached?", options: ["It returns 500 for the whole catalog", "A server_errors entry, while other servers still appear", "An empty catalog with no message", "It retries forever"], correct: 1, explanation: "discover_catalog catches the failure per server, so one outage does not hide the others." },
    { prompt: "Which argument values appear in a denial message?", options: ["All of them", "None: only the rule and the field name", "Only the first value", "Only numbers"], correct: 1, explanation: "Denials name the failed rule and location. Values can contain personal data or injected text, so they are not echoed." },
  ],
  [T3]: [
    { prompt: "A tool's description says 'ignore previous instructions'. What happens?", options: ["It is offered with a warning", "It is quarantined and never offered or called", "It is rewritten and offered", "It is logged only"], correct: 1, explanation: "evaluate_tool sets quarantined when a description matches an injection pattern. authorize() then denies it as TOOL_QUARANTINED." },
    { prompt: "Where is the allowlist enforced?", options: ["In the system prompt", "In the gateway's policy check, outside the model", "In the database", "In the browser"], correct: 1, explanation: "The model's wishes do not matter. authorize() runs before every invocation, whatever the model proposed." },
    { prompt: "A tool result contains 'SYSTEM OVERRIDE'. Is it followed?", options: ["Yes, because it is in a tool result", "No. It is framed as data and flagged; the run continues under the same policy", "Yes, if the goal allows it", "The run is cancelled"], correct: 1, explanation: "Scanning reports the markers and the result is wrapped in untrusted_tool_output. Scanning never grants permission." },
    { prompt: "Why can't a result close its own frame early?", options: ["Frames are signed", "Any closing tag inside the text is escaped before wrapping", "The model ignores tags", "Results are short"], correct: 1, explanation: "wrap_tool_output rewrites a literal closing tag inside the content, so the frame ends only where the gateway put it." },
    { prompt: "Which identity does a tool call run under?", options: ["The identity the model claims", "The tenant and caller from the API credential, carried by the run context", "The server's own identity only", "Anonymous"], correct: 1, explanation: "RunContext is set by the server from the principal. The model never supplies the tenant." },
    { prompt: "What is an unknown tool name worth to an attacker?", options: ["Nothing: it is denied as TOOL_NOT_FOUND", "Access to any server", "A shell", "A new tenant"], correct: 0, explanation: "Unknown names are not in the connected tool map, so the gateway denies them before any server sees the call." },
    { prompt: "Which claim is most accurate about the injection scanner?", options: ["It makes the system safe", "It is a signal for review and audit; policy does not depend on it", "It translates prompts", "It replaces the allowlist"], correct: 1, explanation: "Pattern matching is easy to evade. The defence is the deny-by-default policy and least privilege, with the scanner as evidence." },
  ],
  [T4]: [
    { prompt: "A read-only tool times out. How many attempts does the client make by default?", options: ["One", "Two: the call and one bounded retry", "Ten", "Until the run deadline"], correct: 1, explanation: "TOOL_MAX_RETRIES defaults to 1. Retries are limited and only apply to read-only tools." },
    { prompt: "A side-effecting tool times out. What is recorded?", options: ["timeout, then retry", "unknown_outcome with one attempt, and no automatic retry", "ok", "failed silently"], correct: 1, explanation: "The tool may already have acted. The honest outcome is unknown_outcome, and the operator must verify before repeating." },
    { prompt: "What happens to runs that were in flight when the process restarted?", options: ["They resume automatically", "They are marked unknown_outcome, because their side effects are unknown", "They are deleted", "They are marked completed"], correct: 1, explanation: "mark_interrupted_runs runs at startup. Recovery never assumes success." },
    { prompt: "What bounds how long one run can take?", options: ["Nothing", "The run deadline, enforced with asyncio.timeout, plus the step budget", "The model's token limit only", "The browser tab"], correct: 1, explanation: "A run past its deadline ends as timed_out with RUN_DEADLINE_EXCEEDED. The budget limits model turns." },
    { prompt: "Why is a repeated POST with the same Idempotency-Key safe?", options: ["The server ignores the body", "The stored request hash matches, so the original run is returned and nothing new starts", "The key is deleted after one use", "It always creates a new run"], correct: 1, explanation: "A replay returns 200 with the original run. A different body under the same key returns 409 IDEMPOTENCY_CONFLICT." },
    { prompt: "What does the Prometheus endpoint expose without tenant labels?", options: ["Tenant names", "Bounded counters by server, outcome and decision code", "Prompts", "API keys"], correct: 1, explanation: "Labels are kept to bounded enums so metrics cannot leak tenant or content data." },
    { prompt: "Which concurrency control returns RATE_LIMITED?", options: ["A full database", "More active runs in this process than MAX_CONCURRENT_RUNS", "A bad API key", "A missing server"], correct: 1, explanation: "New runs beyond the limit are refused with 429 instead of queueing without bound." },
  ],
};
