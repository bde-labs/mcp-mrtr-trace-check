import contextlib
import io
import json
import os
import sys
import unittest
from typing import Any, Dict, List, Optional, Union

from mcp_mrtr_trace_check import rules
from mcp_mrtr_trace_check.checks import run_checks
from mcp_mrtr_trace_check.cli import main
from mcp_mrtr_trace_check.model import parse_entries

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FORM: Dict[str, Any] = {"elicitation": {"form": {}}}
TASKS: Dict[str, Any] = {"extensions": {rules.TASKS_EXT: {}}}


def req(i: Any, method: str, params: Optional[Dict[str, Any]] = None, caps: Optional[Dict[str, Any]] = None, version: Any = rules.VERSION, headers: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    meta = {rules.VERSION_KEY: version, rules.CAPS_KEY: caps if caps is not None else {}}
    entry: Dict[str, Any] = {"from": "client", "message": {"jsonrpc": "2.0", "id": i, "method": method, "params": dict(params or {}, _meta=meta)}}
    if headers is not None:
        entry["headers"] = headers
    return entry


def res(i: Any, result: Dict[str, Any]) -> Dict[str, Any]:
    return {"from": "server", "message": {"jsonrpc": "2.0", "id": i, "result": result}}


def ask(mode: Optional[str] = "form", method: str = "elicitation/create") -> Dict[str, Any]:
    return {"method": method, "params": {} if mode is None else {"mode": mode}}


def codes(*entries: Dict[str, Any]) -> List[str]:
    parsed, problem = parse_entries(json.dumps(list(entries)).encode("ascii"))
    assert parsed is not None, problem
    return [f.check for f in run_checks(parsed).findings]


def run(argv: List[str], stdin: Optional[Union[str, bytes]] = None) -> List[Any]:
    out, err = io.StringIO(), io.StringIO()
    saved = sys.stdin
    if stdin is not None:
        raw = stdin if isinstance(stdin, bytes) else stdin.encode("ascii")
        sys.stdin = io.TextIOWrapper(io.BytesIO(raw), encoding="ascii")
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(argv)
    finally:
        sys.stdin = saved
    return [code, out.getvalue(), err.getvalue()]


def sample(name: str) -> str:
    return os.path.join(ROOT, "samples", name)


class TraceTests(unittest.TestCase):
    def test_clean_samples_pass(self) -> None:
        for name, count in (("clean_form.json", 4), ("clean_url.json", 4), ("clean_task.json", 10)):
            code, out, err = run([sample(name)])
            self.assertEqual((code, out, err), (0, "entries: %d, findings: 0" % count + chr(10), ""))

    def test_each_failing_sample_reports_exactly_its_id(self) -> None:
        for check in rules.CHECK_IDS:
            code, out, err = run([sample(check + ".json")])
            lines = out.split(chr(10))
            self.assertEqual(code, 1, check)
            self.assertTrue(lines[0].startswith(check + " entry "), check)
            self.assertEqual(lines[1:], ["entries: %d, findings: 1" % int(lines[1].split()[1].strip(",")), ""], check)
            self.assertEqual(err, "")

    def test_every_sample_has_a_purpose(self) -> None:
        names = sorted(os.listdir(os.path.join(ROOT, "samples")))
        want = sorted([c + ".json" for c in rules.CHECK_IDS] + ["clean_form.json", "clean_url.json", "clean_task.json", "old_version.json", "not_json.txt"])
        self.assertEqual(names, want)

    def test_older_version_is_skipped(self) -> None:
        code, out, err = run([sample("old_version.json")])
        self.assertEqual(code, 0)
        self.assertTrue(out.startswith("skipped-version entry 1: "))
        self.assertTrue(out.endswith("entries: 2, findings: 0" + chr(10)))
        self.assertEqual(codes(req(1, "tools/list", version="2025-11-25"), res(1, {})), ["skipped-version"])
        self.assertEqual(codes(req(1, "tools/list"), res(1, {}), req(2, "tools/list", version="2025-11-25")), ["skipped-version"])
        self.assertEqual(codes({"from": "client", "message": {"id": 1, "method": "ping"}}), ["skipped-version"])
        self.assertEqual(codes(req(1, "tools/list", version=20260728)), ["skipped-version"])
        mixed_missing = [req(1, "tools/list"), res(1, {"resultType": "complete"}), {"from": "client", "message": {"jsonrpc": "2.0", "id": 2, "method": "ping"}}, res(2, {})]
        self.assertEqual(codes(*mixed_missing), ["skipped-version"])
        code, out, err = run(["-"], json.dumps(mixed_missing))
        self.assertEqual((code, err), (0, ""))
        self.assertIn("skipped-version entry 1:", out)
        self.assertIn("(declared: '2026-07-28', none)", out)
        self.assertTrue(out.endswith("entries: 4, findings: 0" + chr(10)))
        mixed_null = [req(1, "tools/list"), res(1, {"resultType": "complete"}), req(2, "tools/list", version=None), res(2, {})]
        self.assertEqual(codes(*mixed_null), ["skipped-version"])
        code, out, err = run(["-"], json.dumps(mixed_null))
        self.assertEqual((code, err), (0, ""))
        self.assertTrue(out.endswith("entries: 4, findings: 0" + chr(10)))
        cancel_notif = {"from": "client", "message": {"jsonrpc": "2.0", "method": "notifications/cancelled", "params": {"requestId": 1}}}
        self.assertEqual(codes(cancel_notif), ["skipped-version"])
        with_notif_finding = [req(1, "tools/list"), cancel_notif, res(1, {})]
        self.assertEqual(codes(*with_notif_finding), ["result-type-missing"])
        code, out, err = run(["-"], json.dumps(with_notif_finding))
        self.assertEqual((code, err), (1, ""))
        self.assertIn("result-type-missing entry 3:", out)
        self.assertTrue(out.endswith("entries: 3, findings: 1" + chr(10)))
        with_notif_clean = [req(1, "tools/list"), cancel_notif, res(1, {"resultType": "complete"})]
        self.assertEqual(codes(*with_notif_clean), [])
        code, out, err = run(["-"], json.dumps(with_notif_clean))
        self.assertEqual((code, out, err), (0, "entries: 3, findings: 0" + chr(10), ""))

    def test_unreadable_input_exits_2(self) -> None:
        for argv in ([], ["a", "b"], [""], ["--bogus"], [sample("missing.json")]):
            code, out, err = run(argv)
            self.assertEqual((code, out), (2, ""))
            self.assertEqual(len(err.split(chr(10))), 2)
        self.assertEqual(run([])[2], rules.USAGE + chr(10))
        self.assertTrue(run([sample("not_json.txt")])[2].endswith(": not JSON" + chr(10)))
        for blob in ("{}", "[1]", '[{"from": "x", "message": {}}]', '[{"from": "client", "message": 5}]', '[{"from": "client", "message": {}, "headers": 3}]', "[" * 100000):
            code, out, err = run(["-"], blob)
            self.assertEqual((code, out), (2, ""), blob[:20])
            self.assertTrue(err.startswith("error: -: "))
        code, out, err = run(["-"], " " * (rules.MAX_BYTES + 1))
        self.assertEqual((code, out), (2, ""))
        self.assertIn("too large", err)

    def test_standard_input_and_empty_array(self) -> None:
        self.assertEqual(run(["-"], "[]"), [0, "skipped-version entry 1: only transcripts whose requests all declare protocol version 2026-07-28 are checked (declared: none)" + chr(10) + "entries: 0, findings: 0" + chr(10), ""])
        with open(sample("result-type-missing.json"), "rb") as fh:
            text = fh.read()
        code, out, err = run(["-"], text)
        self.assertEqual(code, 1)
        self.assertEqual(out, run([sample("result-type-missing.json")])[1])

    def test_responses_are_matched_by_id(self) -> None:
        self.assertEqual(codes(req(1, "tools/call"), req(2, "tools/call"), res(2, {"resultType": "complete"}), res(1, {})), ["result-type-missing"])
        self.assertEqual(codes(req(1, "tools/call"), res(1, {"resultType": "complete"}), res(1, {})), [])
        self.assertEqual(codes(req(1, "tools/call"), res("1", {})), [])
        error = {"from": "server", "message": {"jsonrpc": "2.0", "id": 1, "error": {"code": -32602, "message": "bad"}}}
        self.assertEqual(codes(req(1, "tools/call"), error), [])
        self.assertEqual(codes(req(1, "tools/call"), res(1, {"resultType": ["x"]})), ["result-type-unknown"])
        self.assertEqual(codes(req(1, "tools/call"), res(1, {"resultType": 5})), ["result-type-unknown"])

    def test_task_result_type_needs_capability_and_shape(self) -> None:
        task = {"resultType": "task", "task": {"taskId": "x"}}
        self.assertEqual(codes(req(1, "tools/call", caps=TASKS), res(1, task)), [])
        self.assertEqual(codes(req(1, "tools/call"), res(1, task)), ["task-without-capability"])
        self.assertEqual(codes(req(1, "tools/call", caps={"extensions": {}}), res(1, {"resultType": "task"})), ["task-without-capability", "task-result-shape"])
        self.assertEqual(codes(req(1, "tools/call", caps=TASKS), res(1, {"resultType": "task", "task": {"taskId": 5}})), ["task-result-shape"])
        self.assertEqual(codes(req(1, "tools/call", caps=TASKS), res(1, {"resultType": "task", "task": "x"})), ["task-result-shape"])

    def test_input_required_rules(self) -> None:
        for method in rules.RETRY_METHODS:
            self.assertEqual(codes(req(1, method, caps=FORM), res(1, {"resultType": "input_required", "requestState": "s"})), [])
        self.assertEqual(codes(req(1, "resources/list", caps=FORM), res(1, {"resultType": "input_required", "requestState": "s"})), ["input-required-method"])
        self.assertEqual(codes(req(1, "tools/call"), res(1, {"resultType": "input_required", "inputRequests": {}})), [])
        self.assertEqual(codes(req(1, "tools/call"), res(1, {"resultType": "input_required", "inputRequests": {"a": 5}})), ["input-request-method"])
        for bad_method in (["elicitation/create"], {"method": "roots/list"}, 5, None):
            trace = [req(1, "tools/call"), res(1, {"resultType": "input_required", "inputRequests": {"a": {"method": bad_method}}})]
            self.assertEqual(codes(*trace), ["input-request-method"], repr(bad_method))
            code, out, err = run(["-"], json.dumps(trace))
            self.assertEqual((code, err), (1, ""), repr(bad_method))
            self.assertIn("input-request-method entry 2:", out)
        for method, cap in (("sampling/createMessage", "sampling"), ("roots/list", "roots")):
            asks = {"a": ask(None, method)}
            self.assertEqual(codes(req(1, "tools/call"), res(1, {"resultType": "input_required", "inputRequests": asks})), ["input-request-capability"])
            self.assertEqual(codes(req(1, "tools/call", caps={cap: {}}), res(1, {"resultType": "input_required", "inputRequests": asks})), [])

    def test_elicitation_modes(self) -> None:
        def with_mode(mode: Optional[str], caps: Dict[str, Any]) -> List[str]:
            return codes(req(1, "tools/call", caps=caps), res(1, {"resultType": "input_required", "inputRequests": {"a": ask(mode)}}))
        self.assertEqual(with_mode("form", {"elicitation": {}}), [])
        self.assertEqual(with_mode(None, {"elicitation": {}}), [])
        self.assertEqual(with_mode(None, FORM), [])
        self.assertEqual(with_mode("url", {"elicitation": {"url": {}}}), [])
        self.assertEqual(with_mode("url", {"elicitation": {}}), ["elicitation-mode"])
        self.assertEqual(with_mode("form", {"elicitation": {"url": {}}}), ["elicitation-mode"])
        self.assertEqual(with_mode("popup", FORM), ["elicitation-mode"])
        self.assertEqual(with_mode(None, {}), ["input-request-capability"])

    def test_duplicate_keys_are_seen_only_in_input_requests(self) -> None:
        body = '{"resultType":"input_required","inputRequests":{"a":{"method":"roots/list"},"a":{"method":"roots/list"}}}'
        text = '[{"from":"client","message":{"id":1,"method":"tools/call","params":{"_meta":{"%s":"%s","%s":{"roots":{}}}}}},{"from":"server","message":{"id":1,"result":%s}}]'
        found = run(["-"], text % (rules.VERSION_KEY, rules.VERSION, rules.CAPS_KEY, body))
        self.assertEqual(found[0], 1)
        self.assertIn("input-requests-duplicate entry 2: inputRequests has the key a more than once", found[1])
        other = '{"resultType":"complete","x":1,"x":2}'
        self.assertEqual(run(["-"], text % (rules.VERSION_KEY, rules.VERSION, rules.CAPS_KEY, other))[0], 0)

    def test_retry_is_the_next_matching_request(self) -> None:
        first = [req(1, "tools/call", {"name": "a"}, FORM), res(1, {"resultType": "input_required", "requestState": "S", "inputRequests": {"q": ask()}})]
        good = {"name": "a", "requestState": "S", "inputResponses": {"q": {"action": "accept"}}}
        self.assertEqual(codes(*(first + [req(2, "tools/call", good, FORM)])), [])
        self.assertEqual(codes(*(first + [req(2, "tools/call", {"name": "b"}, FORM)])), [])
        self.assertEqual(codes(*(first + [req(2, "prompts/get", {"name": "a"}, FORM)])), [])
        self.assertEqual(codes(*first), [])
        self.assertEqual(codes(*(first + [req(2, "tools/call", {"name": "a"}, FORM), req(3, "tools/call", good, FORM)])), ["retry-state-changed", "retry-missing-responses"])
        uri = [req(1, "resources/read", {"uri": "mem://a"}, FORM), res(1, {"resultType": "input_required", "requestState": "S"})]
        self.assertEqual(codes(*(uri + [req(2, "resources/read", {"uri": "mem://b"}, FORM)])), [])
        self.assertEqual(codes(*(uri + [req(2, "resources/read", {"uri": "mem://a", "requestState": "S"}, FORM)])), [])

    def test_request_state_is_compared_byte_for_byte_and_never_decoded(self) -> None:
        for state, seen in (("S", "S"), ("not base64 !!", "not base64 !!"), ("", "")):
            first = [req(1, "tools/call", {"name": "a"}, FORM), res(1, {"resultType": "input_required", "requestState": state})]
            self.assertEqual(codes(*(first + [req(2, "tools/call", {"name": "a", "requestState": seen}, FORM)])), [])
        first = [req(1, "tools/call", {"name": "a"}, FORM), res(1, {"resultType": "input_required", "requestState": "abc"})]
        for seen in ("abc ", "ABC", "ab", 7, None):
            self.assertEqual(codes(*(first + [req(2, "tools/call", {"name": "a", "requestState": seen}, FORM)])), ["retry-state-changed"])
        self.assertEqual(codes(*(first + [req(2, "tools/call", {"name": "a"}, FORM)])), ["retry-state-changed"])

    def test_task_status_and_result_rules(self) -> None:
        def get(**kw: Any) -> List[str]:
            body = dict({"resultType": "complete", "ttlMs": 5}, **kw)
            return codes(req(1, "tasks/get", {"taskId": "t"}, TASKS), res(1, body))
        for status in rules.TASK_STATUSES:
            extra: Dict[str, Any] = {"input_required": {"inputRequests": {}}, "completed": {"result": {"isError": True}}, "failed": {"error": {"code": -1, "message": "x"}}}.get(status, {})
            self.assertEqual(get(status=status, **extra), [], status)
        self.assertEqual(get(), ["task-status"])
        self.assertEqual(get(status=["working"]), ["task-status"])
        self.assertEqual(get(status="failed", error={"code": 1}), ["failed-no-error"])
        self.assertEqual(get(status="failed", error="boom"), ["failed-no-error"])
        for ttl in (None, 0, 12, 1.5):
            self.assertEqual(get(status="working", ttlMs=ttl), [], str(ttl))
        for ttl in ("5", True, [1], {}):
            self.assertEqual(get(status="working", ttlMs=ttl), ["task-ttl"], str(ttl))
        self.assertEqual(codes(req(1, "tasks/get", {"taskId": "t"}, TASKS), res(1, {"resultType": "complete", "status": "working"})), ["task-ttl"])
        self.assertIn("task-result-type", get(status="working", resultType="input_required"))
        self.assertEqual(codes(req(1, "tasks/cancel", {"taskId": "t"}, TASKS), res(1, {"resultType": "complete", "status": "bogus"})), [])

    def test_key_reused_needs_an_earlier_update_for_the_same_task(self) -> None:
        def update(i: int, task: str, key: str) -> List[Dict[str, Any]]:
            return [req(i, "tasks/update", {"taskId": task, "inputResponses": {key: {"action": "accept"}}}, TASKS), res(i, {"resultType": "complete"})]
        def poll(i: int, task: str, key: str) -> List[Dict[str, Any]]:
            return [req(i, "tasks/get", {"taskId": task}, TASKS), res(i, {"resultType": "complete", "status": "input_required", "ttlMs": None, "inputRequests": {key: ask()}})]
        self.assertEqual(codes(*(poll(1, "t", "k") + update(2, "t", "k"))), [])
        self.assertEqual(codes(*(update(1, "t", "k") + poll(2, "t", "k"))), ["key-reused"])
        self.assertEqual(codes(*(update(1, "u", "k") + poll(2, "t", "k"))), [])
        self.assertEqual(codes(*(update(1, "t", "j") + poll(2, "t", "k"))), [])
        for bad_tid in (["t"], {"id": "t"}):
            trace = [
                req(1, "tasks/update", {"taskId": bad_tid, "inputResponses": {"k": {"action": "accept"}}}, TASKS),
                res(1, {"resultType": "complete"}),
                req(2, "tasks/get", {"taskId": bad_tid}, TASKS),
                res(2, {"resultType": "complete", "status": "input_required", "ttlMs": None, "inputRequests": {"k": ask()}}),
            ]
            self.assertEqual(codes(*trace), [], repr(bad_tid))

    def test_mcp_name_header(self) -> None:
        def call(method: str, header: Dict[str, Any], task: Any = "t") -> List[str]:
            return codes(req(1, method, {"taskId": task}, TASKS, headers=header), res(1, {"resultType": "complete", "status": "working", "ttlMs": None}))
        self.assertEqual(call("tasks/get", {"Mcp-Name": "t"}), [])
        self.assertEqual(call("tasks/get", {"mcp-name": "t"}), [])
        self.assertEqual(call("tasks/get", {"Accept": "x"}), [])
        self.assertEqual(call("tasks/get", {"MCP-NAME": "u"}), ["mcp-name-mismatch"])
        self.assertEqual(call("tasks/update", {"Mcp-Name": "u"}), ["mcp-name-mismatch"])
        self.assertEqual(call("tasks/cancel", {"Mcp-Name": "u"}), ["mcp-name-mismatch"])
        self.assertEqual(call("tasks/get", {"Mcp-Name": 5}), ["mcp-name-mismatch"])
        self.assertEqual(call("tools/call", {"Mcp-Name": "u"}), [])
        self.assertEqual(codes(req(1, "tasks/get", {"taskId": "t"}, TASKS), res(1, {"resultType": "complete", "status": "working", "ttlMs": None})), [])

    def test_findings_are_sorted_and_names_are_cut(self) -> None:
        long_name = "k" * 80
        found = run(["-"], json.dumps([req(1, "tools/call", {"name": "a"}, FORM), res(1, {"resultType": "input_required", "inputRequests": {long_name: ask("url"), "b" + chr(233): 5}}),
                                       req(2, "tools/call", {"name": "z"}), res(2, {})]).encode("ascii"))
        lines = found[1].split(chr(10))
        self.assertEqual(found[0], 1)
        self.assertEqual([x.split()[0] for x in lines[:-2]], ["elicitation-mode", "input-request-method", "result-type-missing"])
        self.assertIn("k" * 40 + "...", lines[0])
        self.assertNotIn("k" * 41, lines[0])
        self.assertIn("b? ", lines[1] + " ")
        self.assertEqual(lines[-2], "entries: 4, findings: 3")


if __name__ == "__main__":
    unittest.main()
