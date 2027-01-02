# Private AI framework plan

## Direction

Private AI is the local-first framework. It owns bootstrap, service lifecycle,
the companion GUI, model orchestration, MCP discovery, permissions and approvals.
Email is the first capability supplied by the Thunderbird integration.

Task knowledge comes from MCP tool descriptions and schemas or local `SKILL.md`
files. Keep the framework system prompt concise. Skills describe procedures,
examples and tool usage. They cannot grant permissions or execute commands.

## Implementation stages

1. Rename the MCP administration tab to **Admin**. Keep the existing settings
   and approval boundaries intact.
2. Store the editable system prompt in local application settings. Supply a
   default and a reset action. Include framework safety instructions separately
   so editing task guidance cannot remove authorization checks.
3. Discover local skills from a dedicated directory using a fixed `SKILL.md`
   convention. Define metadata for name and description. Validate paths and
   sizes, reject links outside the directory, and provide create, edit, enable,
   disable and delete controls in Admin. Keep private user edits outside Git.
4. Select relevant enabled skills for each task using their descriptions.
   Include selected instructions in the model context and show which skills
   were used. Avoid loading every skill into the context window.
5. Add an Admin tool tree grouped by MCP server and tool. Show descriptions,
   input schemas and current permissions. Refresh from discovery and retain
   server-side enforcement for every invocation and approval.
6. Test discovery, edits, persistence, invalid paths, permission changes and
   prompt assembly with synthetic tools and skills. Verify the GUI and local
   model integration before rollout.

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
