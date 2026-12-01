<div align="center">

<h1>
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/tess-core-dark.svg">
    <img src="docs/assets/tess-core-light.svg" alt="Tess Core" height="64">
  </picture>
</h1>

**The agent runtime for Python. Zero dependencies. Any model.**

Sessions, tools, permissions, sub-agents, MCP, scheduling and durable state, in one
pure-Python package you can read, audit and embed.

[Quickstart](#quickstart) · [What you get](#what-you-get) · [How it is built](#how-it-is-built) · [Documentation](https://continuityresearch.ai/tess-core/docs) · [Samples](https://github.com/drost-ai/tess-core-samples)

Python 3.12+ · macOS and Linux · Apache-2.0

</div>

---

```python
import asyncio
from tess_core import SessionOptions, start_runtime

async def main():
    runtime = await start_runtime(
        "~/.my-agent",                              # durable state lives here, as plain files
        provider_registry="providers.yaml",         # your models, declared once
        session_options=lambda session_id, reason: SessionOptions(provider="claude"),
    )
    session = await runtime.sessions.open()
    result = await session.run_turn("Find every TODO in this repo and group them by owner.")
    print(result["text"])
    await runtime.wait_until_idle()   # let any sub-agents finish and report
    await runtime.stop()

asyncio.run(main())
```

That is a full agent. It reads and edits files, runs shell commands under a permission
policy, searches the web, delegates to sub-agents, calls your MCP servers, compacts its own
context when the conversation gets long, and can be stopped and resumed tomorrow from the
same session.

## Why Tess Core

A useful agent holds a conversation for weeks, runs work in the background, wakes itself on
a schedule, asks for permission before it touches something that matters, and survives a
restart without losing its place. That takes a runtime: the part of an AI product that runs
conversations, executes tools, enforces permissions and keeps state.

Tess Core is that runtime as a Python library. The agent loop, tools, permissions,
sub-agents, scheduling and persistence are already here and already work together, and
your application stays in charge: you decide how each session is configured, and you
receive every event.

## Quickstart

**1. Create an environment and install.** With [uv](https://docs.astral.sh/uv/):

```sh
mkdir my-agent && cd my-agent
uv venv --python 3.12
uv pip install "tess-core @ git+https://github.com/drost-ai/tess-core.git"
```

**2. Put your credential in `.env`.** Your Codex sign-in file, or an API key for the
provider you use. You only need the one your profile names:

```sh
OPENAI_API_KEY=...
CODEX_AUTH_PATH=~/.codex/auth.json
```

**3. Declare your models in `providers.yaml`.** Credentials are named here, never written
down. Declare as many profiles as you like; only the one a session uses needs its key:

```yaml
schema_version: 1
providerProfiles:
  codex:
    kind: openai
    apiMode: codex
    defaultModel: gpt-6.1-sol
    reasoningEffort: xhigh
    auth:
      kind: openai_api_key_or_codex

  gpt:
    kind: openai
    apiMode: responses
    defaultModel: your-openai-model
    auth:
      kind: openai_api_key
      envVar: OPENAI_API_KEY

  claude:
    kind: anthropic
    defaultModel: claude-sonnet-5-5
    auth:
      kind: anthropic_api_key
      envVar: ANTHROPIC_API_KEY

  gemini:
    kind: google
    defaultModel: gemini-4-hydrogen
    auth:
      kind: google_api_key
      envVar: GEMINI_API_KEY

  local:                                   # llama.cpp, vLLM, Ollama: anything OpenAI-compatible
    kind: openai
    apiMode: chat_completions
    baseUrl: http://127.0.0.1:8080/v1
    defaultModel: your-local-model
    auth:
      kind: none
```

Working profiles for a Codex sign-in, Kimi and Z.ai are in the
[provider samples](docs/providers.md#provider-samples).

**4. Write `main.py`:**

```python
import asyncio
import os

from tess_core import SessionOptions, start_runtime


async def main():
    runtime = await start_runtime(
        "agent-home",                        # durable state lives here, as plain files
        provider_registry="providers.yaml",  # your models, declared once
        session_options=lambda session_id, reason: SessionOptions(
            provider="codex",
            provider_auth_path=os.environ["CODEX_AUTH_PATH"],
            permission_mode="bypassPermissions",
        ),
    )
    session = await runtime.sessions.open()
    result = await session.run_turn("Read the codebase here and orient yourself. What are we building here?")
    print(result["text"])
    await runtime.wait_until_idle()   # let any sub-agents finish and report
    await runtime.stop()


asyncio.run(main())
```

**5. Run it:**

```sh
uv run --env-file .env main.py
```

### Using an API key instead?

Choose a profile that names a key, and drop the sign-in file:

```python
        session_options=lambda session_id, reason: SessionOptions(
            provider="gpt",
            permission_mode="bypassPermissions",
        ),
```

### Or skip the code

```sh
uv run --env-file .env python -m tess_core run \
    -p "Read the codebase here and orient yourself. What are we building here?" \
    --provider-registry providers.yaml --provider codex \
    --provider-auth-path ~/.codex/auth.json \
    --permission-mode bypassPermissions --output-format stream-json
```

The [getting started guide](docs/getting-started.md) takes it from here: streaming events,
permissions, your own tools, and resuming a session.

Want something bigger than a script?
[coding-agent-minimal](https://github.com/drost-ai/tess-core-samples/tree/main/coding-agent-minimal)
is a terminal coding agent in one file.

## What you get

| | |
|---|---|
| **[Sessions that last](docs/storage.md)** | Open, close and reopen conversations by id. State is written after every turn and survives crashes and restarts. |
| **[The agent loop](docs/architecture.md#a-turn)** | Streaming turns, parallel tool calls, cancellation, per-turn limits, and a progress guard that stops an agent going in circles. |
| **[30 built-in tools, and yours](docs/tools.md)** | Files, shell, web, sub-agents, background tasks, MCP, scheduling and more. Your own tools run under the same permission rules. |
| **[Permissions](docs/security.md)** | Five modes from ask-for-everything to fully autonomous, allow and deny rules, path confinement, a shell command policy, and approval prompts your application answers. |
| **[Sub-agents](docs/sub-agents.md)** | Children work in the background with their own limits and permissions, message their parent, and deliver results even if the parent has gone idle. |
| **[MCP, contained](docs/mcp.md)** | stdio, HTTP and SSE servers with OAuth, bounded startup and frames, and guaranteed cleanup of server processes. |
| **[Context that manages itself](docs/context.md)** | Token accounting before every request, verified checkpoint compaction, prompt caching, and oversized tool results moved into retrievable artifacts. |
| **[A scheduler](docs/scheduler.md)** | Durable jobs in any time zone that fire as agent turns or as your own handlers. The agent can schedule its own follow-ups. |
| **[Background work](docs/background-tasks.md)** | A supervisor daemon runs long shell tasks, watches them and reports back while the conversation moves on. |
| **[Any model, per session](docs/providers.md)** | Anthropic, OpenAI Responses and Chat Completions, Google Gemini, any OpenAI-compatible endpoint, a model on your own hardware, or sign-in with a ChatGPT account. |
| **[Events for everything](docs/events.md)** | Every turn, tool call, permission decision and provider request is an event your host receives. |

## How it is built

- **A library, not a server.** It runs inside your process: no broker, queue, database or
  second service. Work that outlives a turn runs under a task daemon that the runtime
  starts and stops itself.
- **No dependencies.** `dependencies = []`. About 88,000 lines of Python written against
  the standard library: you can read all of it, and nothing else is in your supply chain.
  Optional extras (OS keychain, encrypted credential file) are opt-in.
- **The file system is the database.** State is plain JSON files under one directory you
  choose, written atomically. Nothing to operate, straightforward to back up.
- **Permissions are enforced in the runtime, not requested in the prompt.** Every tool call
  is checked against your rules and the session's mode, and a session with nobody to ask
  refuses instead of guessing. The quickstart runs in `bypassPermissions`, which is for a
  workspace you are willing to lose; the
  [production checklist](docs/security.md#a-checklist-for-production) covers the rest.
- **Nothing is ambient.** Credentials are named in the provider registry, never written
  there, and literal keys are rejected. With a registry nothing is discovered either: no
  implicit auth files, no provider guessed from a model name, no fallback you did not
  configure.
- **Every wait has a bound.** Startup, requests, tool output, retries and cleanup all have
  limits, tuned by [147 documented settings](docs/reference/settings.md).

### What it does not do

- **It runs on one host.** One process owns a runtime home and a second is refused. There
  is no cluster mode.
- **It has no workflow engine.** Orchestration is your Python code, sub-agents and the
  scheduler.
- **It is not a multi-tenant isolation boundary.** Everything in one runtime runs as one
  operating-system user.
- **It does not judge content.** Prompt injection can still ask the model to misuse the
  permissions a session has, so grant the least you can.

[Permissions and security](docs/security.md#what-tess-core-does-not-do) says more.

## Architecture

```
                 your application  (a web service, a CLI, a bot, a worker)
                        │   start_runtime()        ▲  events, permission requests
                        ▼                          │
┌──────────────────────────────────────────────────────────────────────────┐
│  Runtime            one per process and home directory                    │
│  ├─ Session manager   open · idle close · reopen · end                    │
│  │    └─ Session        turn queue ─▶ agent loop ─▶ tools ─▶ provider     │
│  ├─ Scheduler         durable jobs, time zones, agent or host handlers    │
│  ├─ Task daemon       background commands, monitors, health checks        │
│  └─ MCP               stdio · HTTP · SSE, contained child processes       │
├──────────────────────────────────────────────────────────────────────────┤
│  Authority    permission modes · rules · path confinement · hooks         │
│  Context      token accounting · compaction · prompt cache · artifacts    │
│  Providers    Anthropic · OpenAI · Chat Completions · Gemini · local      │
│  Storage      plain files under the runtime home, written atomically      │
└──────────────────────────────────────────────────────────────────────────┘
```

Read [the architecture guide](docs/architecture.md) for how the pieces fit.

## Documentation

The full documentation, with search, is at **[continuityresearch.ai/tess-core/docs](https://continuityresearch.ai/tess-core/docs)**.
The same pages live in [`docs/`](docs/README.md): start with
[Getting started](docs/getting-started.md), [Concepts](docs/concepts.md) and the
[Embedding guide](docs/embedding.md), and see [Samples](docs/samples.md) for complete
programs.

## Status

Tess Core is at version 0.1 and in daily use as the engine of a personal AI that runs for
months at a time. The names you may import are listed in a
[public API contract](docs/reference/api.md) enforced by the test suite, but there is no
1.0 stability promise yet: expect additions, and read the release notes before upgrading.
More than 1,600 tests cover crash recovery, concurrent writers, process cleanup and
provider failure modes. It is developed and tested on macOS and Linux.

## Support

Questions and bug reports go to
[GitHub issues](https://github.com/drost-ai/tess-core/issues).

## Contributing

Pull requests are welcome. Run the suite before you send one:

```sh
uv venv && uv pip install -e ".[dev,encrypted-credentials,chatgpt-account]" pyyaml
uv run pytest -q -n auto
```

The tests need no network and no API keys.

## Security

Report a vulnerability privately to [hello@drost.ai](mailto:hello@drost.ai) instead of
opening a public issue.

## License

Licensed under the [Apache License, Version 2.0](LICENSE). Any third-party material
retains its own license and notices.

Created by Migel Tissera at [Continuity Research](https://continuityresearch.ai).
