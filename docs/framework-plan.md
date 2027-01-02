# Private AI framework plan

## Direction

Private AI is the local-first framework. It owns bootstrap, service lifecycle,
the Admin and approval GUI, MCP discovery, permissions and approvals.
Email is the first capability supplied by the Thunderbird integration.
Evaluate Open WebUI as the primary chat frontend and model interaction layer.
Keep the companion chat available during evaluation and as a fallback.

Task knowledge comes from MCP tool descriptions and schemas or local `SKILL.md`
files. Keep the framework system prompt concise. Skills describe procedures,
examples and tool usage. They cannot grant permissions or execute commands.

## Ownership

| Responsibility | Owner |
|---|---|
| Chat interface and local conversation history | Open WebUI, subject to evaluation |
| Model inference | Ollama |
| Bootstrap and service lifecycle | Private AI |
| MCP tools and discovery | Private AI |
| Permissions and approvals | Private AI |
| System prompt and skills | Private AI Admin |
| Thunderbird integration | Private AI bridge |

## Implementation stages

1. Evaluate the pinned Open WebUI version with synthetic mail. Verify local-only
   operation, MCP authentication, tool results and streaming, conversation
   history, automatic scrolling with tool details open, and per-message copy.
   Check its license and extension options before considering a fork.
2. Rename the companion MCP administration tab to **Admin**. Keep approvals
   and permissions in Private AI. Link users to Admin from the chat workflow.
   Prefer upstream configuration and supported integrations over custom UI.
3. Store the editable system prompt in local application settings. Supply a
   default and a reset action. Include framework safety instructions separately
   so editing task guidance cannot remove authorization checks.
4. Discover local skills from a dedicated directory using a fixed `SKILL.md`
   convention. Define metadata for name and description. Validate paths and
   sizes, reject links outside the directory, and provide create, edit, enable,
   disable and delete controls in Admin. Keep private user edits outside Git.
5. Select relevant enabled skills for each task using their descriptions.
   Include selected instructions in the model context and show which skills
   were used. Avoid loading every skill into the context window.
   Start with email search, subscription review, spam review and categorization.
6. Add an Admin tool tree grouped by MCP server and tool. Show descriptions,
   input schemas and current permissions. Refresh from discovery and retain
   server-side enforcement for every invocation and approval.
7. Test discovery, edits, persistence, invalid paths, permission changes and
   prompt assembly with synthetic tools and skills. Verify the GUI and local
   model integration before rollout.
8. If the evaluation passes, make Open WebUI the default chat entry point.
   Keep the companion for Admin and approvals. Retire duplicate chat features
   only after checking feature parity and retaining a rollback path. If an
   upstream feature is missing, evaluate contribution or a supported extension
   before maintaining a local fork.

The first milestone is the Open WebUI compatibility assessment in step 1.
Exercise synthetic search and reading, stage a tag change, and review it in
Private AI. Verify tool timeouts, pagination, context usage, approval enforcement
and local-only operation. Record gaps and the decision before switching defaults.

## Frontend integration

Open WebUI is currently optional and connects to the authenticated MCP endpoint.
Verify how its system prompts and skills reach the model before choosing a
single source of truth. If Admin-managed instructions cannot be applied through
supported interfaces, document the gap and keep the companion workflow until
it is resolved. Avoid exposing approval credentials or enabling execution tools
that bypass Private AI permissions. Keep chat history and inference local.

## Boundaries

All instruction files and model requests stay local. Treat tool results and
emails as untrusted data. Tool authorization remains enforced in Python and
the MCP server. Editing instructions never approves a pending action.

## Mail integration assessment

The local Qwen model reports intermittent search connection errors and working
folder listing, message reading, tag staging and action inspection. Treat this
as a diagnostic lead. Model self-reports do not establish service health or
the underlying cause of an error.

- Reproduce search failures with synthetic mail and record safe error codes,
  timeouts, cursor progress and bridge connectivity. Check live search and
  explicit snapshot searches separately. Avoid logging message contents.
- Surface useful tool descriptions and failure reasons in discovery and chat.
  Include pagination and search coverage guidance in the mail skill.
- Keep approval in the companion. Staging and execution are separate by design,
  and the model must never approve its own actions. Explain this in tool
  descriptions and the Admin tree.
- Subscription review can identify evidence in mail. Cancellation, charge
  changes and payment-provider access remain outside the current scope.
  Any future integration requires a separate permission and privacy design.
