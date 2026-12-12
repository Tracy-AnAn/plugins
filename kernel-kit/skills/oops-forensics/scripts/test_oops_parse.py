"""Unit tests for oops-parse. Run: python3 -m unittest test_oops_parse"""

import json
import unittest
from pathlib import Path

import oops_parse as op

FIXTURE = Path(__file__).parent.parent / "tests" / "fixtures" / "oops-sample.txt"


def load_fixture():
    return FIXTURE.read_text()


class TestClassification(unittest.TestCase):
    def test_null_deref_fixture(self):
        report = op.parse(load_fixture())
        self.assertEqual(report["bug_type"], "null-deref")
        self.assertEqual(report["family"], "memory")

    def test_kasan_uaf_wins_over_generic(self):
        text = "BUG: KASAN: slab-use-after-free in aimnet_free_desc+0x1a/0x40 [aimnet]"
        report = op.parse(text)
        self.assertEqual(report["bug_type"], "kasan-use-after-free")

    def test_sleep_in_atomic(self):
        text = "BUG: sleeping function called from invalid context at mm/slab.h:580"
        self.assertEqual(op.parse(text)["bug_type"], "sleep-in-atomic")

    def test_lockdep_circular(self):
        text = (
            "WARNING: possible circular locking dependency detected\n"
            "6.1.0-aim-dbg #1 Tainted: G O\n"
            "------------------------------------------------------\n"
            "iperf3/12345 is trying to acquire lock"
        )
        report = op.parse(text)
        self.assertEqual(report["bug_type"], "lockdep-circular-dependency")
        self.assertEqual(report["family"], "locking")

    def test_soft_lockup(self):
        text = "watchdog: BUG: soft lockup - CPU#3 stuck for 26s! [aimnet_tx:9876]"
        self.assertEqual(op.parse(text)["bug_type"], "soft-lockup")

    def test_unclassified_has_no_pc(self):
        text = "random boot log noise, nothing here"
        report = op.parse(text)
        self.assertEqual(report["bug_type"], "unclassified")
        self.assertIsNone(report["pc"])
        self.assertEqual(report["call_trace"], [])


class TestExtraction(unittest.TestCase):
    """The fixture is a realistic x86-64 module oops; every field must land."""

    @classmethod
    def setUpClass(cls):
        cls.report = op.parse(load_fixture())

    def test_pc_frame(self):
        pc = self.report["pc"]
        self.assertEqual(pc["symbol"], "aimnet_xmit")
        self.assertEqual(pc["offset"], "0x2a")
        self.assertEqual(pc["size"], "0x120")
        self.assertEqual(pc["module"], "aimnet")

    def test_fault_fields(self):
        self.assertEqual(self.report["fault"]["address"], "0x0000000000000010")
        self.assertEqual(self.report["fault"]["error_code"], "0x0002")
        self.assertEqual(self.report["fault"]["access"], "supervisor write in kernel mode")

    def test_process_context(self):
        self.assertEqual(self.report["cpu"], "2")
        self.assertEqual(self.report["pid"], "12345")
        self.assertEqual(self.report["comm"], "iperf3")
        self.assertEqual(self.report["kernel"], "6.1.0-aim-dbg")

    def test_taint_flags_decoded(self):
        decoded = self.report["taint"]["decoded"]
        self.assertEqual(decoded["O"], "out-of-tree module loaded")
        self.assertEqual(decoded["G"], "proprietary module loaded")

    def test_call_trace_frames(self):
        syms = [f["symbol"] for f in self.report["call_trace"]]
        self.assertIn("aimnet_start_xmit", syms)
        self.assertIn("dev_hard_start_xmit", syms)
        self.assertIn("__dev_queue_xmit", syms)
        self.assertNotIn("RSP", syms)  # end markers must not become frames

    def test_module_frames_tagged(self):
        # The faulting frame (PC) carries its module tag; so does the trace frame.
        self.assertEqual(self.report["pc"]["module"], "aimnet")
        driver_frames = [f for f in self.report["call_trace"] if f["module"] == "aimnet"]
        self.assertEqual([f["symbol"] for f in driver_frames], ["aimnet_start_xmit"])
        core_frames = [f for f in self.report["call_trace"] if f["module"] is None]
        self.assertGreaterEqual(len(core_frames), 3)
        # <TASK> context bookkeeping
        core = next(f for f in self.report["call_trace"] if f["symbol"] == "sch_direct_xmit")
        self.assertEqual(core["context"], "task")

    def test_modules_linked(self):
        self.assertIn("aimnet", self.report["modules_linked"])
        self.assertIn("netconsole", self.report["modules_linked"])


class TestSymbolizeCommands(unittest.TestCase):
    def setUp(self):
        self.report = op.parse(load_fixture())
        self.raw_addrs = self.report.pop("_raw_addrs_for_cmds")

    def test_module_frames_use_ko(self):
        cmds = op.build_symbolize_cmds(
            self.report["pc"], self.report["call_trace"], None, {"aimnet": "/tmp/aimnet.ko"}
        )
        faulting = cmds[0]
        self.assertEqual(faulting["role"], "faulting-frame")
        self.assertEqual(faulting["cmd"][:2], ["faddr2line", "/tmp/aimnet.ko"])
        self.assertIn("aimnet_xmit+0x2a/0x120", faulting["cmd"][2])

    def test_core_frames_fall_back_to_vmlinux(self):
        cmds = op.build_symbolize_cmds(
            self.report["pc"], self.report["call_trace"], "/boot/vmlinux", {"aimnet": "/tmp/aimnet.ko"}
        )
        roles = [c["role"] for c in cmds]
        core_roles = [r for r in roles if "dev_hard_start_xmit" in r]
        self.assertTrue(core_roles)
        core = next(c for c in cmds if c["role"] == core_roles[0])
        self.assertEqual(core["cmd"][1], "/boot/vmlinux")

    def test_dedupe(self):
        text = load_fixture() + load_fixture()
        report = op.parse(text)
        raw = report.pop("_raw_addrs_for_cmds")
        cmds = op.build_symbolize_cmds(report["pc"], report["call_trace"], "/boot/vmlinux", {}, raw)
        trace_roles = [c["role"] for c in cmds if c["role"].startswith("trace-frame")]
        self.assertEqual(len(trace_roles), len(set(trace_roles)))

    def test_no_targets_no_cmds(self):
        self.assertEqual(op.build_symbolize_cmds(None, [], None, {}), [])


class TestCli(unittest.TestCase):
    def test_main_json_output(self):
        import tempfile

        with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as f:
            f.write(load_fixture())
            art = f.name
        import io, contextlib, sys

        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = op.main([art])
        self.assertEqual(rc, 0)
        report = json.loads(buf.getvalue())
        self.assertEqual(report["bug_type"], "null-deref")


if __name__ == "__main__":
    unittest.main()
