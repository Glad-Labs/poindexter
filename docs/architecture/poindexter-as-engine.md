# The engine and the things that use it

**Last Updated:** 2026-12-26

Poindexter is an engine. Everything you use to talk to it, such as the
command line, the operator console, a Telegram bot or an AI assistant like
Claude Code, is a client. You can add, replace or remove any client
without changing the engine.

## What belongs to the engine

- The database, which holds all content and settings
- The worker, the pipelines and the brain that watches them
- Plugins and modules
- The API, the MCP server and the login system (`POST /token`)

## How a client connects

| Way in         | Use it for               | Where                                                      |
| -------------- | ------------------------ | ---------------------------------------------------------- |
| **REST API**   | Scripts, web pages, bots | `http://localhost:8002` ([reference](../api/index.mdx))    |
| **MCP server** | AI assistants            | `mcp-server/` (stdio), or over HTTP on port 8004           |
| **CLI**        | You, at a terminal       | `poindexter` ([reference](../operations/cli-reference.md)) |

Each API or MCP client gets its own login:

1. Create one with `poindexter auth migrate-<client>`, for example
   `poindexter auth migrate-mcp`. `poindexter auth --help` lists them.
   For your own script, use `poindexter auth register-client`.
2. The client swaps its ID and secret for a short-lived token at `POST /token`.
3. Each token carries permissions: `api:read` and `api:write`, or `mcp:read` and
   `mcp:write`.
4. To cut a client off, revoke its login. Nothing else is affected.

## Rules

- **The engine never depends on a client.** If the pipeline can't run while one
  client is off, something is in the wrong place.
- **No client names in engine code.** A line like `if user == "claude"` is a bug.
- **Clients don't write to the database directly.** They go through the API or MCP,
  so the same checks apply to everyone. (The CLI and the brain are part of the engine
  and do connect directly.)
- **New abilities go in the engine**, as a [plugin](./plugin-architecture.md) or a
  [module](./module-v1.md), so every client gets them.

To decide where something belongs, ask: if this client disappeared tomorrow,
would the engine keep working? If yes, it is a client.
