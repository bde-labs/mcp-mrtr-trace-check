# mcp-mrtr-trace-check

Checks saved MCP traces for retry and task protocol rules.

[![Checks](https://github.com/bde-labs/mcp-mrtr-trace-check/actions/workflows/checks.yml/badge.svg)](https://github.com/bde-labs/mcp-mrtr-trace-check/actions/workflows/checks.yml) ![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue) ![Dependencies](https://img.shields.io/badge/dependencies-zero-green) ![License](https://img.shields.io/badge/license-MIT-blue)

## Quickstart

Run these commands from a clone of this repository to use its sample:

```sh
uvx --from git+https://github.com/bde-labs/mcp-mrtr-trace-check mcp-mrtr-trace-check samples/clean_form.json
pipx install git+https://github.com/bde-labs/mcp-mrtr-trace-check
mcp-mrtr-trace-check samples/clean_form.json
python3 -B -m mcp_mrtr_trace_check samples/clean_form.json
```

Example output includes:

```text
entries: 4, findings: 0
```

A small offline tool that reads a saved log of MCP messages (a JSON file listing each request and reply in wire order) and checks it against the "ask the user and retry" rules of MCP protocol revision 2026-07-28, and against the message shapes of the Tasks extension. It reads one file. It never connects to a server, never runs a client and never writes a file.

## Run

From this folder: `python3 -B -m mcp_mrtr_trace_check TRACE_JSON_FILE` (use `-` to read standard input). `bash check` runs the unit tests and the committed samples, offline.

## Input

A JSON array of entries, each `{"from": "client" or "server", "message": <JSON-RPC message>}`, optionally with `"headers": {...}` for HTTP transcripts. Requests carry `params._meta` keys `io.modelcontextprotocol/protocolVersion` and `io.modelcontextprotocol/clientCapabilities`. The file is at most 1,000,000 bytes. It is parsed so that a repeated key inside one object is seen. A server response is matched to the nearest earlier unanswered client request with the same JSON-RPC id (the type counts: 1 is not "1"). Responses that are errors are not judged.

Only a transcript whose requests all declare version 2026-07-28 (and at least one does) is checked. Any other transcript prints one `skipped-version` line and exits 0.

## Output and exit codes

One line per finding, `CHECK-ID entry N: detail`, sorted by entry number, then `entries: N, findings: F`. Exit 1 if there is any finding, 0 if none (also for a skipped version), 2 for unreadable input (one stderr line, nothing on stdout) or bad usage.

## Rules

- Result type: every non-error result has a string `resultType` that is `complete`, `input_required` or `task`. A missing one is `result-type-missing`. Any other value is `result-type-unknown`; the schema allows any string here, so this is a stricter choice of this tool. `task` needs `io.modelcontextprotocol/tasks` under `extensions` in the request's capabilities (`task-without-capability`) and a `task` object with a string `taskId` (`task-result-shape`).
- Input required: allowed only for `prompts/get`, `resources/read` and `tools/call` (`input-required-method`); one of `inputRequests` or `requestState` must be present (`input-required-empty`); `inputRequests` must be an object (`input-requests-shape`) without a repeated key (`input-requests-duplicate`); each value's `method` must be `elicitation/create`, `sampling/createMessage` or `roots/list` (`input-request-method`) and the matching capability `elicitation`, `sampling` or `roots` must have been declared (`input-request-capability`). For elicitation, mode `url` needs `elicitation.url`; mode `form` or no mode needs `elicitation.form` or an empty `elicitation` object; any other mode is wrong (`elicitation-mode`).
- Retry: the retry of an `input_required` result is the next later client request with the same method and the same `params.name` (`tools/call`, `prompts/get`) or `params.uri` (`resources/read`). It must not reuse the first request's id (`retry-same-id`); its `params.requestState` must equal the result's string exactly, and must be absent when the result had none (`retry-state-changed`, `retry-state-unexpected`); its `params.inputResponses` must have every key of `inputRequests` (`retry-missing-responses`). The `requestState` string is only compared, never decoded or judged.
- Tasks: a `tasks/get` result needs `status` of `working`, `input_required`, `completed`, `cancelled` or `failed` (`task-status`); `input_required` needs `inputRequests` (`task-input-required`); `completed` needs `result`, and a `result` with `isError` true is fine (`task-completed-no-result`); `failed` needs an `error` object with `code` and `message` (`failed-no-error`); `ttlMs` must be present as a number or null (`task-ttl`); `resultType` must be `complete` (`task-result-type`). An `inputRequests` key already answered by an earlier `tasks/update` for the same task is `key-reused`. For `tasks/get`, `tasks/update` and `tasks/cancel` entries that record `headers`, an `Mcp-Name` header (any letter case) that differs from `params.taskId` is `mcp-name-mismatch`.

## Not checked

This checks message shapes in a saved log. It does not check whether a server protects its `requestState` against tampering (that cannot be seen in a log), authorization, the content of sampling or roots requests, behaviour over time, or the older 2025-11-25 handshake. How a call that both asks for input and creates a task should be retried is not judged. A clean result is not a conformance claim. The tool has not been compared with any SDK or official conformance suite, and all samples are invented.

## Contributing

Report bugs and suggest changes in [issues](https://github.com/bde-labs/mcp-mrtr-trace-check/issues). Discuss ideas in [Discussions](https://github.com/bde-labs/mcp-mrtr-trace-check/discussions). Run `bash check` before submitting changes.
