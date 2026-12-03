# ADR 0002: Deny by default, enforce policy outside the model, and treat tool content as data

## Status
Accepted for this project.

## Context
A model chooses which tools to call, and tool metadata and results come from servers the platform does not
control. Prompt injection can arrive in a tool description (which the model reads before choosing) or in a
result (which the model reads before answering).

## Decision
1. **Deny by default.** A server exposes only the tool names in its `allow` list. Unknown names are denied
   as `TOOL_NOT_FOUND`.
2. **Policy at the final enforcement point.** `ToolGateway.execute` runs `policy.authorize` before every
   invocation. The model's proposal is never trusted, whatever it says.
3. **Quarantine on instruction-like descriptions.** A tool whose description matches an injection pattern is
   hidden from the model and denied as `TOOL_QUARANTINED`. The pattern scan is a signal, not the control.
4. **Schema validation of arguments.** Arguments are checked against the advertised input schema. Denials name
   the rule and field, not the value.
5. **Results are data.** Results are sanitized, capped, scanned, and wrapped in an `untrusted_tool_output`
   frame whose closing tag cannot be forged. The system prompt and the frame both tell the model the content
   cannot change instructions. Scan hits are reported in the trace.
6. **Tenant from the credential.** The run context carries the tenant and caller from the API key. The model
   never supplies them.

## Consequences
- A model that ignores its instructions still cannot call a denied tool or change the tenant.
- Injected text can still influence the model's wording. The fixture planner is deterministic, so it does not
  demonstrate that risk; the Azure planner would need evaluation against injected results before production use.
- Pattern matching misses paraphrases. The deny-by-default allowlist is the control that does not depend on
  recognising attacks.
