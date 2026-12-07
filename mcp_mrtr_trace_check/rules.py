MAX_BYTES = 1000000
USAGE = "error: expected one argument: TRACE_JSON_FILE or -"
VERSION = "2026-07-28"
VERSION_KEY = "io.modelcontextprotocol/protocolVersion"
CAPS_KEY = "io.modelcontextprotocol/clientCapabilities"
TASKS_EXT = "io.modelcontextprotocol/tasks"

RESULT_TYPES = ("complete", "input_required", "task")
RETRY_METHODS = ("prompts/get", "resources/read", "tools/call")
INPUT_METHODS = {"elicitation/create": "elicitation", "sampling/createMessage": "sampling", "roots/list": "roots"}
TASK_STATUSES = ("working", "input_required", "completed", "cancelled", "failed")
TASK_METHODS = ("tasks/get", "tasks/update", "tasks/cancel")

CHECK_IDS = (
    "result-type-missing", "result-type-unknown", "task-without-capability", "task-result-shape",
    "input-required-method", "input-required-empty", "input-requests-shape", "input-requests-duplicate",
    "input-request-method", "input-request-capability", "elicitation-mode",
    "retry-same-id", "retry-state-changed", "retry-state-unexpected", "retry-missing-responses",
    "task-status", "task-input-required", "task-completed-no-result", "failed-no-error", "task-ttl",
    "task-result-type", "key-reused", "mcp-name-mismatch",
)
