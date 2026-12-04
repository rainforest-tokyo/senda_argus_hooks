# Senda-Argus Hooks

Senda-Argus Hooks is a hook-based observability SDK for AI Agents, LLM SDKs, MCP, agent frameworks, and RAG workflows.

It collects normalized execution events from runtime hooks, monkey patches, callback integrations, and framework wrappers without requiring application-level audit calls or business-logic changes in Agent applications. The events can be exported to Senda-Argus for analysis, correlation, risk scoring, alerting, and visualization.

> **Patent Notice**  
> Certain concepts and techniques related to Senda-Argus, including AI Agent execution trace collection, decision trace reconstruction, and runtime audit event correlation, are patent pending in Japan. This notice does not change the Apache License 2.0 terms applicable to this repository.

## Highlights

- Python and Node.js / TypeScript Hook support
- Existing Python Agent auto-hook / zero-code deployment
- Existing Node Agent zero-code preload
- Hook-enabled Docker Runtime images
- OpenAI / Anthropic / LiteLLM / Ollama hooks
- MCP lifecycle hooks
- OpenAI Agents, LangChain, LangGraph, LlamaIndex / RAG integrations
- JSONL / stdout / Parquet / Argus exporters
- Redaction and capture controls
- Senda Argus Agent Studio for Runtime, Trace, Logs, and Multi-Agent Workflow management

## Repository layout

```text
senda-argus-hooks/
├─ python/          # Python SDK and integrations
├─ js/              # Node.js / TypeScript SDK and integrations
├─ browser/         # Browser hook package
├─ docker/          # Hook-enabled Python / Node runtimes
├─ agent-studio/    # Senda Argus Agent Studio WebUI / control plane
├─ tools/           # Zero-code deployment tools
├─ scripts/         # Docker install / status / runtime-create helpers
├─ README.md
├─ DEPLOYMENT.md
├─ CHANGELOG.md
└─ LICENSE
```

## Supported hook targets

| Target | Status | Typical events |
|---|---|---|
| OpenAI SDK | Experimental | `llm.request`, `llm.error` |
| Anthropic SDK | Experimental | `llm.request`, `llm.error` |
| LiteLLM | Experimental | `llm.request`, `llm.error` |
| Ollama Python SDK | Experimental | `llm.request`, `llm.error` |
| MCP Python SDK | Experimental | `mcp.tool_call.requested`, `mcp.tool_call.completed`, `mcp.tool_call.failed` |
| OpenAI Agents SDK | Experimental | `agent.run.*`, `agent.step.*`, `tool_call.*`, `llm.*` |
| LangChain | Experimental | `llm.*`, `tool_call.*`, `agent.step.*`, `agent.decision` |
| LangGraph | Experimental | `agent.run.*`, `agent.step.*` |
| LlamaIndex / RAG | Experimental | `retrieval.*`, `embedding.*`, `rag.query.*` |
| Node.js provider / MCP hooks | Experimental | `llm.*`, `mcp.tool_call.*` |

## Event model

Common fields include:

```text
schema_version
 event_id
 trace_id
 span_id
 parent_span_id
 timestamp
 project
 environment
 event_type
 source
 actor
 data
 security
 status
 latency_ms
 error
```

Typical event families:

```text
llm.*
mcp.tool_call.*
tool_call.*
agent.run.*
agent.step.*
agent.decision
retrieval.*
embedding.*
rag.query.*
workflow.*
supervisor.*
orchestrator.*
```

## Senda Argus Agent Studio

`agent-studio/` provides the Docker-based control plane and observability UI.

Current capabilities through **v0.5.4**:

### Runtime management

- Runtime list and dedicated Runtime registration view
- **Register only** / **Register & Run** lifecycle
- Start / Stop / Restart / Delete
- Docker restart policy selection: `no`, `on-failure`, `always`, `unless-stopped`
- Maximum retry count for `on-failure`
- Generic host Agent directory mount into a shared Hook-enabled Runtime
- Per-Runtime Trace accordion
- Per-Runtime Docker Logs accordion
- Global Live Hook Events

### Multi-Agent Workflow control plane

- Built-in `senda-supervisor`
- Supervisor modes: `llm`, `jev`, `deterministic`
- Agent Registry metadata for routing:
  - Description
  - Capabilities
  - Tags
  - Input / Output JSON Schema
  - Risk level
  - Approval requirement
  - Allowed callers
- Goal-based Agent selection
- `Allowed Agents` as a candidate set; list order does not define execution order
- One-shot child Agent execution with `restart=no`
- Structured Agent result contract using `[senda-agent-result] {...}`
- Persistent Workflow and Step state
- Human approval gate
- Workflow Start / Stop / Delete / re-run
- Workflow **Register only** / **Register & Run** lifecycle
- Separate **Workflows** and **Workflow registration** views
- Per-Workflow Trace and Logs panels
- Step-based Workflow Trace selection
- Workflow Execution Details accordion for Steps and Final Result

### Jev / TypeSafe integration

Jev is available as an optional Supervisor decision backend in Agent Studio.

- `typesafe-sdk` is installed only in Agent Studio, not in worker Agent images
- Agent choice, confidence, and choice probabilities are recorded when available
- Jev telemetry can be forwarded to Senda-Argus together with other Studio events
- Optional confidence threshold and LLM fallback

Relevant event families include:

```text
supervisor.decision.*
orchestrator.jev.*
orchestrator.llm.*
workflow.*
```

### i18n

The WebUI supports Japanese and English.

Technical terms and Senda product names remain in English when translating them would reduce clarity. The selected language is stored in browser `localStorage`.

See [`agent-studio/README.md`](./agent-studio/README.md) for detailed usage and control-plane behavior.

## Quick setup

```bash
./scripts/install.sh
```

This builds the common Python Hook Runtime and starts Agent Studio.

To build the Node Runtime too:

```bash
./scripts/install.sh --with-node
```

Create a Runtime from an existing host Agent directory:

```bash
./scripts/runtime-create.sh \
  --name my-agent \
  --host-path /path/to/my-agent
```

See [DEPLOYMENT.md](./DEPLOYMENT.md) for deployment and operational details.

### Save Claude Code model API logs locally

Claude Code can save Anthropic Messages API request and response bodies to disk using its built-in telemetry settings. The following setup was verified with Claude Code 2.1.336 on macOS and uses local files without an Argus server.

1. Create a private log directory.

   ```bash
   mkdir -p -m 700 "$HOME/tmp/ai/claude-api"
   ```

2. Merge these entries into the `env` object in `~/.claude/settings.json`. Replace `/Users/your-name` with the absolute path to your home directory.

   ```json
   {
     "env": {
       "CLAUDE_CODE_ENABLE_TELEMETRY": "1",
       "OTEL_LOGS_EXPORTER": "none",
       "OTEL_METRICS_EXPORTER": "none",
       "OTEL_TRACES_EXPORTER": "none",
       "OTEL_LOG_RAW_API_BODIES": "file:/Users/your-name/tmp/ai/claude-api"
     }
   }
   ```

3. Start `claude` and send a message. A model request produces a `*.request.json` file. A successful response produces a `*.response.json` file and an `index.jsonl` entry linking the pair.

The API bodies can contain conversation history and tool results. Keep the directory private. To turn off file capture, remove `OTEL_LOG_RAW_API_BODIES` from the user settings and restart Claude Code. If you changed the other telemetry settings solely for this setup, restore their previous values.

See [Claude Code’s API body logging documentation](https://code.claude.com/docs/en/monitoring-usage#api-request-body-event).

### Save Claude Desktop Code logs locally

Apply the same [Claude Code logging settings](#save-claude-code-model-api-logs-locally) in `~/.claude/settings.json`. In Claude Desktop, open **Code → Local**, start a new session, and send a message. The API request and response bodies are written to the directory in `OTEL_LOG_RAW_API_BODIES`, which is `~/tmp/ai/claude-api` in the example. Use the same removal steps to disable logging. [Claude Desktop local session settings](https://code.claude.com/docs/en/desktop#set-environment-variables-for-local-sessions)

### Capture Codex CLI model API bodies with Senda-Argus

1. Sign in to Codex using ChatGPT. The launcher uses `codex` from your `PATH` or the CLI bundled with the macOS Codex app in `/Applications` or `~/Applications`.
2. From the repository root, start a capture session.

   ```bash
   PYTHONPATH="$PWD/python/src" python3 -m senda_argus_hooks.cli.main codex-capture
   ```

3. In the interactive Codex session, send a message such as `Reply with OK`. The launcher saves the model API traffic in `~/tmp/ai/codex-api`.
4. Exit that Codex session to stop capture. Capture is scoped to the launched session.

To keep a capture in a separate directory, pass `--log-dir`. An existing directory must be private and owned by your user.

```bash
PYTHONPATH="$PWD/python/src" python3 -m senda_argus_hooks.cli.main codex-capture \
  --log-dir "$HOME/tmp/ai/codex-api-test"
```

| File | Contents |
|---|---|
| `*.request.json` | Model API request body |
| `*.response.sse` or `*.response.json` | Streaming response or JSON response body |
| `index.jsonl` | One Senda-Argus event per captured attempt, with filenames, HTTP status, and any error type |

Count attempts from `index.jsonl`. A successful call usually saves two body files. Tool calls can lead to additional model requests, and retries each get their own index entry. A connection failure can leave one request file and an index entry with `http_status` set to `null`. Inspect the latest entries to distinguish these cases.

```bash
wc -l "$HOME/tmp/ai/codex-api/index.jsonl"
tail -n 3 "$HOME/tmp/ai/codex-api/index.jsonl"
```

If the index reports `SSLCertVerificationError`, check any `SSL_CERT_FILE` or `SSL_CERT_DIR` overrides and relaunch. On macOS, the launcher uses `/etc/ssl/cert.pem` when Python has no configured CA bundle or directory.

The body files can include conversation history and tool outputs. Keep the capture directory private. The local gateway forwards the ChatGPT credential on the model connection and stores the API bodies without the HTTP authentication headers. [Codex gateway sign-in documentation](https://learn.chatgpt.com/docs/enterprise/connect-to-a-gateway#enable-chatgpt-sign-in)

### Capture Codex Desktop model API bodies with Senda-Argus

Local Codex sessions that select **Senda-Argus Desktop** send model requests through the gateway at `127.0.0.1:8765`. It saves the request body, forwards the request to `https://chatgpt.com/backend-api/codex`, and records the response body as it streams back to Codex.

1. From the repository root, start the standalone gateway and keep the terminal open.

   ```bash
   PYTHONPATH="$PWD/python/src" python3 -m senda_argus_hooks.cli.main codex-capture --serve-only
   ```

2. Add the TOML block printed by the gateway to `~/.codex/config.toml`. If you previously added the `model_providers.senda-argus-desktop` tables, replace them with the printed block. It uses a temporary local credential file, so the app can connect when launched from the Dock.
3. Restart the Codex app and sign in using ChatGPT. In **Settings → Model Providers** (also labeled **Model Providers & Gateways**), open **Senda-Argus Desktop** and choose **Switch provider** if available. If the menu is missing, set `model_provider = "senda-argus-desktop"` at the top level of `~/.codex/config.toml`, before the table headers, and restart the app. This file is shared with the CLI.
4. Start a new local chat and send a message. The gateway appends the model request and response bodies and `index.jsonl` to the same `~/tmp/ai/codex-api` directory used by the CLI.
5. To stop capture, switch back to your usual provider in the app or restore the previous `model_provider` setting. Then press **Ctrl+C** in the gateway terminal. The saved logs remain available.

The gateway listens on `127.0.0.1:8765` by default. If the port is in use, pass `--port` with an available port and use the new TOML block. [Codex Desktop gateway configuration](https://learn.chatgpt.com/docs/enterprise/connect-to-a-gateway#configure-the-macos-app)

## Privacy and security defaults

Production deployments should keep raw content capture disabled unless explicitly required.

```text
SENDA_ARGUS_CAPTURE_PROMPT=false
SENDA_ARGUS_CAPTURE_RESPONSE=false
SENDA_ARGUS_CAPTURE_ARGUMENTS=false
SENDA_ARGUS_CAPTURE_RESULT=false
SENDA_ARGUS_SCAN_RESULT=true
SENDA_ARGUS_SCAN_ARGUMENTS=true
SENDA_ARGUS_SCAN_INPUT=true
SENDA_ARGUS_CAPTURE_HASH=true
SENDA_ARGUS_REDACT=true
```

`SENDA_ARGUS_SCAN_RESULT` is separate from result capture. It sends a redacted scan text of each MCP and generic tool result and of retrieved documents, capped at 32768 characters with the head and tail kept, so that Argus can detect instructions embedded in tool results. Argus uses it for detection only and does not store it. Set it to `false` to stop sending it; Argus then cannot detect instructions in tool results on the agent-run path.

`SENDA_ARGUS_SCAN_ARGUMENTS` is on by default and separate from argument capture. It sends a redacted scan text of the arguments of each MCP and generic tool call, capped at 32768 characters with the head and tail kept, so that the argument rules (shell commands, credential files, sandbox escapes, cloud discovery, system prompt probing) can fire when argument bodies are not captured. Secrets are redacted before the text is built, but the text still carries the argument strings, which can include file contents and message bodies. Argus uses it for detection only and does not store it. Local exporters write the event as built, so the scan text also appears in their output. Set it to `false` to stop sending it; the argument rules then only see the tool name.

`SENDA_ARGUS_ENFORCE_PRECHECK` is off by default. When enabled, MCP and LangChain tool calls ask Argus before running, and a denied or pending call raises `ToolCallBlocked` and does not run the tool. The API key must be bound to the agent; a key without a bound agent is judged at the strictest tier. `SENDA_ARGUS_PRECHECK_FAIL_OPEN` decides whether a call runs when Argus cannot be reached, and defaults to `true`.

`SENDA_ARGUS_SCAN_INPUT` does the same for the user side of a voice session: the transcript of each utterance is sent as a redacted scan text with the same cap, so that instructions spoken into the room reach the injection rules. Raw audio is never sent. Argus uses it for detection only and does not store it.

`SENDA_ARGUS_RUN_ENVIRONMENT` tags every event with the environment the agent runs in. Only `production`, `staging`, `test`, and `evaluation` are sent; other values are dropped. Argus alerts when a run tagged `test` or `evaluation` calls an external host. The tag comes only from this setting, never from the event body.

MCP tool calls always carry `egress_hosts` and `monitor_targets`, even when arguments are not captured. They hold only normalized host names and the names of monitoring components a call would rewrite, never the argument body. When an MCP server lists a tool with `readOnlyHint`, a body-less call to that tool is sent as a read of the resource it names.

Exported events, Workflow traces, and Runtime logs are security-sensitive data. Do not commit credentials or sensitive outputs to Git.

## Documentation

- [Deployment and operations](./DEPLOYMENT.md)
- [Release history](./CHANGELOG.md)
- `python/README.md` — Python SDK details
- `js/README.md` — Node.js / TypeScript SDK details
- `agent-studio/README.md` — Agent Studio usage
- `docker/README.md` — Runtime image details
- `TEST_AGENTS.md` — deterministic MCP / RAG validation workloads

## License

Apache License 2.0. See [LICENSE](./LICENSE).
