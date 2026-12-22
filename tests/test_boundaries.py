"""No live DNS or TCP. Exercise the HTTP parser using in-memory socket doubles."""
from __future__ import annotations

import contextlib
import io
import json
import socket
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / "skills/yuan-research/scripts"
sys.path.insert(0, str(SCRIPTS))
import assemble_html
import preflight
import url_guard as guard
import validate_ledger as ledger

PUBLIC = "93.184.216.34"
URL = "https://source.example/a"


def answers(*addresses):
    return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, 443)) for address in addresses]


class SocketDouble:
    def __init__(self, wire):
        self.stream = io.BytesIO(wire)
        self.sent = bytearray()
        self.closed = False
        self.timeouts = []

    def connect(self, peer):
        self.peer = peer

    def settimeout(self, seconds):
        self.timeouts.append(seconds)

    def recv_into(self, buf, size):
        return self.stream.readinto(memoryview(buf)[:size])

    def sendall(self, data):
        self.sent.extend(data)

    def close(self):
        self.closed = True


class URLTests(unittest.TestCase):
    def setUp(self):
        for target, attr in [("socket.getaddrinfo", "dns"), ("socket.socket", "connect"),
                             ("ssl.create_default_context", "tls")]:
            swap = patch(target)
            setattr(self, attr, swap.start())
            self.addCleanup(swap.stop)
        self.dns.return_value = answers(PUBLIC)
        self.tls.return_value.wrap_socket.side_effect = lambda sock, **kw: sock

    def test_block_non_public_literals_without_dns(self):
        for host in ["localhost", "localhost.", "sub.localhost", "host.internal", "0.0.0.0", "127.200.3.4",
                     "10.1.1.1", "172.16.0.1", "172.31.255.255", "192.168.0.1", "169.254.9.9",
                     "100.64.0.1", "224.0.0.1", "[::]", "[::1]", "[fe80::1]", "[fd01::1]",
                     "[::ffff:127.0.0.1]", "[ff02::1]", "127.1", "2130706433", "0x7f000001"]:
            with self.subTest(host=host):
                self.assertFalse(guard.is_public_http_url("http://" + host)[0])
        self.dns.assert_not_called()
        self.connect.assert_not_called()

    def test_invalid_urls_never_silently_skipped(self):
        for value in ["", "file:///etc/hosts", "data:text/plain,ok", "ftp://public.example",
                      "https://host.example:0", "https://a.example:65536", "https://[bad",
                      "https://name@source.example", "https://example.org/\n", "http://source.example\\test"]:
            with self.subTest(value=value):
                self.assertTrue(ledger.verify_external_urls([("S", value)])[0])
                self.assertTrue(ledger.validate_report_doc({"references": [{"url": value}]}, 1)[0])
        self.dns.assert_not_called()
        self.connect.assert_not_called()

    def test_offline_checks_sources_and_references(self):
        source = dict(id="S1", url=URL, tier="A")
        self.assertFalse(ledger.validate_ledger_obj(dict(sources=[source]))[0])
        self.assertTrue(ledger.validate_ledger_obj(dict(sources=[source, source]))[0])
        self.assertTrue(ledger.validate_ledger_obj(dict(sources=[dict(source, url="http://127.0.0.1")]))[0])
        self.assertTrue(ledger.validate_report_doc(dict(references=[dict(url="http://[::1]")]), 1)[0])
        self.dns.assert_not_called()

    def test_mixed_and_empty_dns(self):
        for reply, reason in [(answers(PUBLIC, "::1"), "BLOCKED_PRIVATE_IP"), ([], "DNS_FAIL"),
                              (socket.gaierror(), "DNS_FAIL")]:
            self.dns.side_effect = [reply]
            self.assertEqual(guard.check_single_url("S", URL)[2], reason)
        self.connect.assert_not_called()

    def test_approved_ip_pinned_with_original_host_and_tls(self):
        sock = SocketDouble(b"HTTP/1.1 206 Partial Content\r\nContent-Length: 1\r\n\r\na")
        self.connect.return_value = sock
        self.dns.side_effect = [answers(PUBLIC), answers("127.0.0.1")]
        self.assertEqual(guard.check_single_url("S", URL + "中文", timeout=500)[2], 206)
        self.assertEqual(sock.peer, (PUBLIC, 443))
        self.assertIn(b"Host: source.example\r\n", sock.sent)
        self.assertIn(b"%E4%B8%AD%E6%96%87", sock.sent)
        self.assertEqual(self.dns.call_count, 1)
        self.tls.return_value.wrap_socket.assert_called_once_with(sock, server_hostname="source.example")
        self.assertTrue(sock.closed)
        self.assertLessEqual(max(sock.timeouts), guard.MAX_TIMEOUT)

    def test_every_redirect_code_and_private_second_hop(self):
        for status in [301, 302, 303, 307, 308]:
            with self.subTest(status=status), patch.object(guard, "_probe", side_effect=[
                (status, "/b"), (status, "//other.example/c"), (status, "http://[::1]")]) as probe:
                self.assertEqual(guard.check_single_url("S", URL)[2], "BLOCKED_PRIVATE_IP")
                self.assertEqual(probe.call_count, 3)
                self.assertEqual(probe.call_args.args[1], "other.example")

    def test_relative_redirect_revalidates_same_host_dns(self):
        self.dns.side_effect = [answers(PUBLIC), answers("169.254.169.254")]
        first = SocketDouble(b"HTTP/1.1 302 Found\r\nLocation: /b\r\n\r\n")
        self.connect.return_value = first
        self.assertEqual(guard.check_single_url("S", URL)[2], "BLOCKED_PRIVATE_IP")
        self.assertEqual(self.connect.call_count, 1)
        self.assertTrue(first.closed)

    def test_redirect_limit_and_shared_deadline(self):
        with patch.object(guard, "_probe", return_value=(302, "/loop")) as probe:
            self.assertEqual(guard.check_single_url("S", URL)[2], "REDIRECT_LIMIT")
            self.assertEqual(probe.call_count, guard.MAX_REDIRECTS + 1)
            self.assertEqual(len({call.args[-1] for call in probe.call_args_list}), 1)

    def test_bad_redirect_location(self):
        for location, reason in [(None, "INVALID_REDIRECT"), ("ftp://source.example", "INVALID_SCHEME_OR_HOST"),
                                 ("/a?token=synthetic", "DLP_URL"), ("http://localhost", "BLOCKED_LOCAL_HOST")]:
            with self.subTest(reason=reason), patch.object(guard, "_probe", return_value=(302, location)):
                self.assertEqual(guard.check_single_url("S", URL)[2], reason)

    def test_bounded_header_and_body_reads(self):
        for content, reason in [(b"X-Fill: " + b"x" * 2000 + b"\r\n", "RESPONSE_LIMIT"),
                                (b"\r\n" + b"x" * 2000, 200)]:
            sock = SocketDouble(b"HTTP/1.1 200 OK\r\n" + content)
            self.connect.return_value = sock
            with patch.object(guard, "MAX_RESPONSE_BYTES", 512):
                self.assertEqual(guard.check_single_url("S", URL)[2], reason)
            self.assertLessEqual(sock.stream.tell(), 512)
            self.assertTrue(sock.closed)

    def test_timeouts_and_tls_errors(self):
        for timeout in [0, -1, float("inf"), float("nan")]:
            self.assertEqual(guard.check_single_url("S", URL, timeout)[2], "INVALID_TIMEOUT")
        with patch.object(guard, "_probe", side_effect=socket.timeout()):
            self.assertEqual(guard.check_single_url("S", URL)[2], "TIMEOUT")
        self.tls.return_value.wrap_socket.side_effect = guard.ssl.SSLError("synthetic")
        self.assertEqual(guard.check_single_url("S", URL)[2], "TLS_FAIL")

    def test_only_verified_statuses_pass_and_waf_warns(self):
        for status in [200, 401, 403, 405, 429, 404, 410, 500, 302, "REDIRECT_LIMIT", "TIMEOUT", "TLS_FAIL"]:
            with patch.object(ledger, "check_single_url", return_value=("S", URL, status)) as probe:
                errors, warnings = ledger.verify_external_urls([("S", URL), ("S2", URL)])
                gated = status in (401, 403, 405, 429)
                self.assertEqual(bool(errors), status != 200 and not gated)
                self.assertEqual(bool(warnings), gated)
                self.assertEqual(probe.call_count, 1)


class PreflightTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.input = self.root / "输入.json"

    def run_cli(self, *args):
        return subprocess.run([sys.executable, str(SCRIPTS / "validate_ledger.py"), "--offline", *map(str, args)],
                              capture_output=True, text=True)

    def test_synthetic_patterns_never_echo(self):
        fragments = ["sk-proj-", "ghp_", "github_pat_", "glpat-", "xoxb-", "hf_", "AIza", "Bearer "]
        # Generate header-only fixtures without embedding private-key markers in source.
        headers = [" ".join(("-----BEGIN", kind, "PRIVATE", "KEY-----")) for kind in ("OPENSSH", "EC")]
        values = [prefix + "x" * 36 for prefix in fragments] + [
            "AKIA" + "A" * 16, *headers,
            "export DEMO_SETTING=synthetic", "DEMO_VARIABLE=synthetic", "api_key: synthetic",
            "/" + "Users/" + "示例/文档", "/" + "home/" + "demo/file", "C:" + "\\Users\\示例\\file"]
        for value in values:
            self.input.write_text(json.dumps({"note": "中文：" + value}), encoding="utf-8")
            with self.subTest(prefix=value[:4]), contextlib.redirect_stderr(io.StringIO()) as captured:
                with self.assertRaises(SystemExit) as caught:
                    preflight.scan_file_for_secrets(self.input)
                self.assertEqual(caught.exception.code, 2)
                self.assertNotIn(value, captured.getvalue())
                if value in headers:
                    self.assertIn("PEM_PRIVATE_KEY", captured.getvalue())

    def test_encoded_paths_and_json_escapes(self):
        for value in [r'{"note":"\u0073k-xxxxxxxxxxxxxxxxxxxxxxxx"}', "%2FUsers%2Fdemo%2Ffile",
                      r'{"api\u005fkey":"synthetic"}']:
            self.input.write_text(value, encoding="utf-8")
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                preflight.scan_file_for_secrets(self.input)

    def test_env_name_refused_before_read(self):
        with patch.object(Path, "read_text") as read, contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit):
                preflight.scan_file_for_secrets(self.root / ".env.synthetic")
            read.assert_not_called()

    def test_outbound_prompt_preflight(self):
        self.input.write_text("中文提示词，抽样 N=72，引用 [1]。", encoding="utf-8")
        self.assertEqual(self.run_cli("--prompt", self.input).returncode, 0)
        self.input.write_text("不要转发\nexport INTERNAL_URL=synthetic", encoding="utf-8")
        result = self.run_cli("--prompt", self.input)
        self.assertEqual(result.returncode, 2)
        self.assertNotIn("synthetic", result.stdout + result.stderr)
        self.assertIn("line 2", result.stderr)

    def test_financial_notation_and_private_assignments(self):
        self.assertIsNone(preflight.finding("Basic research covers WACC=8.5%, N=72 and ROI=3."))
        for text in ("X=synthetic", "export ROI=3", "WACC=synthetic", "TOKEN=123", "PRIVATE_PORT=345"):
            self.assertIsNotNone(preflight.finding(text))

    def test_invalid_metric_values_rejected(self):
        source = dict(id="S1", url=URL, tier="A")
        metric = dict(label="收入", unit="元", period="2025", confidence="high", sources=["S1"])
        for value in [True, "", None, "NaN", "-Inf", "Infinity"]:
            payload = dict(sources=[source], metrics={"rev": dict(metric, value=value)})
            self.assertTrue(ledger.validate_ledger_obj(payload)[0])

    def test_failed_or_empty_quant_cannot_pass(self):
        self.input.write_text(json.dumps({"sources": [dict(id="S", tier="A", url=URL)]}), encoding="utf-8")
        for status, results in [("error", {"a": {}}), ("ok", {})]:
            (self.root / "02-quant-outputs.json").write_text(
                json.dumps(dict(status=status, results=results)), encoding="utf-8")
            result = self.run_cli("--ledger", self.input)
            self.assertEqual(result.returncode, 1)
            self.assertIn("QUANT_OUTPUT", result.stderr)
            self.assertNotIn("validation succeeded", result.stdout)

    def test_implicit_quant_outputs_scanned(self):
        self.input.write_text(json.dumps({"sources": [dict(id="S", tier="A", url=URL)]}), encoding="utf-8")
        (self.root / "02-quant-outputs.json").write_text('{"note": "token=synthetic"}', encoding="utf-8")
        result = self.run_cli("--ledger", self.input)
        self.assertEqual(result.returncode, 2)
        self.assertNotIn("synthetic", result.stderr)

    def test_html_direct_entrypoint_blocks_private_references(self):
        self.input.write_text(json.dumps({"references": [{"url": "http://127.0.0.2"}]}), encoding="utf-8")
        with self.assertRaises(guard.Blocked):
            assemble_html.render_doc(self.input, self.root / "out.html")

    def test_multibyte_numeric_drift_counts_repeated_values(self):
        other = self.root / "改写.md"
        self.input.write_text("甲 8.5% [1]，乙 8.5% [1]", encoding="utf-8")
        other.write_text("甲 8.5% [1]", encoding="utf-8")
        self.assertEqual(len(ledger.builtin_strict_drift_check(self.input, other)), 2)
