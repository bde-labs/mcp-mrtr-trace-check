from typing import Any, Dict, List, NamedTuple, Optional, Set

from . import rules
from .model import Entry, Obj, Pair, capabilities, declared_versions, dig, idkey, pair_up, show


class Finding(NamedTuple):
    check: str
    n: int
    detail: str


def result_of(pair: Pair) -> Optional[Dict[str, Any]]:
    res = pair.response.msg.get("result")
    return res if isinstance(res, dict) else ({} if "result" in pair.response.msg else None)


def check_result_types(pairs: List[Pair]) -> List[Finding]:
    found: List[Finding] = []
    for pair in pairs:
        res = result_of(pair)
        if res is None:
            continue
        n = pair.response.n
        kind = res.get("resultType")
        if kind is None:
            found.append(Finding("result-type-missing", n, "the result has no resultType"))
        elif not isinstance(kind, str) or kind not in rules.RESULT_TYPES:
            found.append(Finding("result-type-unknown", n, "resultType %s is not complete, input_required or task" % show(repr(kind))))
        elif kind == "task":
            tasks = dig(capabilities(pair.request), "extensions", rules.TASKS_EXT)
            if tasks is None:
                found.append(Finding("task-without-capability", n, "resultType is task but the request did not declare %s under extensions" % rules.TASKS_EXT))
            if not isinstance(dig(res, "task", "taskId"), str):
                found.append(Finding("task-result-shape", n, "resultType is task but the result has no task object with a taskId"))
    return found


def check_input_required(pairs: List[Pair]) -> List[Finding]:
    found: List[Finding] = []
    for pair in pairs:
        res = result_of(pair)
        if res is None or res.get("resultType") != "input_required":
            continue
        n = pair.response.n
        method = pair.request.msg.get("method")
        if method not in rules.RETRY_METHODS:
            found.append(Finding("input-required-method", n, "input_required is not allowed for method %s" % show(repr(method))))
        asked = res.get("inputRequests")
        if "inputRequests" not in res and "requestState" not in res:
            found.append(Finding("input-required-empty", n, "neither inputRequests nor requestState is present"))
        if "inputRequests" not in res:
            continue
        if not isinstance(asked, Obj):
            found.append(Finding("input-requests-shape", n, "inputRequests is not an object"))
            continue
        for key in asked.dups:
            found.append(Finding("input-requests-duplicate", n, "inputRequests has the key %s more than once" % show(key)))
        caps = capabilities(pair.request)
        for key, value in asked.items():
            req_method = value.get("method") if isinstance(value, dict) else None
            want = rules.INPUT_METHODS.get(req_method) if isinstance(req_method, str) else None
            if want is None:
                found.append(Finding("input-request-method", n, "inputRequests key %s has a method that is not elicitation/create, sampling/createMessage or roots/list" % show(key)))
            elif want not in caps:
                found.append(Finding("input-request-capability", n, "inputRequests key %s needs the %s client capability, which the request did not declare" % (show(key), want)))
            elif want == "elicitation":
                found += elicitation_mode(n, key, value, caps["elicitation"])
    return found


def elicitation_mode(n: int, key: str, value: Dict[str, Any], cap: Any) -> List[Finding]:
    mode = dig(value, "params", "mode")
    declared = cap if isinstance(cap, dict) else {}
    if mode == "url":
        if "url" not in declared:
            return [Finding("elicitation-mode", n, "inputRequests key %s uses mode url but elicitation.url was not declared" % show(key))]
    elif mode is None or mode == "form":
        if "form" not in declared and len(declared) != 0:
            return [Finding("elicitation-mode", n, "inputRequests key %s uses form mode but elicitation.form was not declared" % show(key))]
    else:
        return [Finding("elicitation-mode", n, "inputRequests key %s has mode %s, which is not form or url" % (show(key), show(repr(mode))))]
    return []


def retry_key(msg: Dict[str, Any]) -> Any:
    method = msg.get("method")
    if method in ("tools/call", "prompts/get"):
        return dig(msg, "params", "name")
    if method == "resources/read":
        return dig(msg, "params", "uri")
    return None


def check_retries(entries: List[Entry], pairs: List[Pair]) -> List[Finding]:
    found: List[Finding] = []
    for pair in pairs:
        res = result_of(pair)
        if res is None or res.get("resultType") != "input_required":
            continue
        want = (pair.request.msg.get("method"), retry_key(pair.request.msg))
        retry = None
        for entry in entries:
            if entry.n > pair.response.n and entry.side == "client" and "method" in entry.msg and (entry.msg.get("method"), retry_key(entry.msg)) == want:
                retry = entry
                break
        if retry is None:
            continue
        params = retry.msg.get("params")
        params = params if isinstance(params, dict) else {}
        if "id" in retry.msg and idkey(retry.msg["id"]) == idkey(pair.request.msg.get("id")):
            found.append(Finding("retry-same-id", retry.n, "the retry reuses JSON-RPC id %s of entry %d" % (show(repr(retry.msg["id"])), pair.request.n)))
        if "requestState" in res:
            if params.get("requestState") != res["requestState"] or not isinstance(params.get("requestState"), str):
                found.append(Finding("retry-state-changed", retry.n, "params.requestState is not byte-for-byte the value from entry %d" % pair.response.n))
        elif "requestState" in params:
            found.append(Finding("retry-state-unexpected", retry.n, "the result in entry %d had no requestState but the retry sends one" % pair.response.n))
        asked = res.get("inputRequests")
        if isinstance(asked, dict):
            given = params.get("inputResponses")
            missing = [k for k in asked if not isinstance(given, dict) or k not in given]
            if missing:
                found.append(Finding("retry-missing-responses", retry.n, "params.inputResponses lacks: %s" % ", ".join(show(k) for k in missing)))
    return found


def task_result_findings(n: int, res: Dict[str, Any]) -> List[Finding]:
    found: List[Finding] = []
    status = res.get("status")
    if status not in rules.TASK_STATUSES:
        found.append(Finding("task-status", n, "status %s is not one of %s" % (show(repr(status)), ", ".join(rules.TASK_STATUSES))))
    if status == "input_required" and "inputRequests" not in res:
        found.append(Finding("task-input-required", n, "status input_required needs inputRequests"))
    if status == "completed" and "result" not in res:
        found.append(Finding("task-completed-no-result", n, "status completed needs result"))
    err = res.get("error")
    if status == "failed" and not (isinstance(err, dict) and "code" in err and "message" in err):
        found.append(Finding("failed-no-error", n, "status failed needs an error object with code and message"))
    ttl = res.get("ttlMs")
    if "ttlMs" not in res or isinstance(ttl, bool) or not (ttl is None or isinstance(ttl, (int, float))):
        found.append(Finding("task-ttl", n, "ttlMs must be a number or null"))
    if res.get("resultType") != "complete":
        found.append(Finding("task-result-type", n, "a tasks/get result must have resultType complete"))
    return found


def check_tasks(entries: List[Entry], pairs: List[Pair]) -> List[Finding]:
    found: List[Finding] = []
    answers = {p.response.n: p for p in pairs}
    delivered: Dict[Any, Set[str]] = {}
    for entry in entries:
        msg = entry.msg
        if entry.side == "client" and msg.get("method") in rules.TASK_METHODS:
            task_id = dig(msg, "params", "taskId")
            if entry.headers is not None:
                for name, value in entry.headers.items():
                    if name.lower() == "mcp-name" and value != task_id:
                        found.append(Finding("mcp-name-mismatch", entry.n, "header Mcp-Name %s differs from params.taskId %s" % (show(repr(value)), show(repr(task_id)))))
            given = dig(msg, "params", "inputResponses")
            if msg.get("method") == "tasks/update" and isinstance(given, dict) and not isinstance(task_id, (list, dict)):
                delivered.setdefault(idkey(task_id), set()).update(given.keys())
        elif entry.side == "server" and entry.n in answers:
            pair = answers[entry.n]
            res = result_of(pair)
            if pair.request.msg.get("method") != "tasks/get" or res is None:
                continue
            found += task_result_findings(entry.n, res)
            asked = res.get("inputRequests")
            if isinstance(asked, dict):
                tid = dig(pair.request.msg, "params", "taskId")
                used = delivered.get(idkey(tid), set()) if not isinstance(tid, (list, dict)) else set()
                for key in asked:
                    if key in used:
                        found.append(Finding("key-reused", entry.n, "inputRequests key %s was already answered by a tasks/update" % show(key)))
    return found


class Report(NamedTuple):
    entries: int
    findings: List[Finding]
    skipped: bool


def run_checks(entries: List[Entry]) -> Report:
    versions = declared_versions(entries)
    if len(versions) == 0 or any(v != rules.VERSION for v in versions):
        first = next((e.n for e in entries if e.side == "client"), 1)
        seen = ", ".join(sorted(set("none" if v is None else show(repr(v)) for v in versions))) or "none"
        return Report(len(entries), [Finding("skipped-version", first, "only transcripts whose requests all declare protocol version %s are checked (declared: %s)" % (rules.VERSION, seen))], True)
    pairs = pair_up(entries)
    found = check_result_types(pairs) + check_input_required(pairs) + check_retries(entries, pairs) + check_tasks(entries, pairs)
    found.sort(key=lambda f: f.n)
    return Report(len(entries), found, False)


def render(report: Report) -> str:
    lines = ["%s entry %d: %s" % (f.check, f.n, f.detail) for f in report.findings]
    lines.append("entries: %d, findings: %d" % (report.entries, 0 if report.skipped else len(report.findings)))
    return "".join(x + chr(10) for x in lines)
