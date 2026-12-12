"""Unit tests for trace-capture on a fake tracefs. Run: python3 -m unittest test_trace_capture"""

import json
import tempfile
import unittest
from pathlib import Path

import trace_capture as tc

SAMPLE_TRACE = """# tracer: nop
#
#                                _-----=> irqs-off/BH-disabled
#                               / _----=> need-resched
#                              || / _---=> hardirq/softirq
#                              ||| / _--=> preempt-depth
#                              |||| /
#           TASK-PID     CPU#  ||||  TIMESTAMP  EVENT
#              | |         |   ||||     |         |
      iperf3-1234  [002]  d..1  100.000100: net_dev_xmit: dev=enp132s0f0 skbaddr=ffff888103e4dc00 len=1500 rc=0
      iperf3-1234  [002]  d..1  100.000150: net_dev_queue: dev=enp132s0f0 skbaddr=ffff888103e4dc00 len=1500
         <idle>-0 [003]  ..s2  100.900000: sched_switch: prev_comm=swapper prev_pid=0 target_cpu=3
      iperf3-1234  [002]  d..1  100.900500: net_dev_xmit: dev=enp132s0f0 skbaddr=ffff888103e4dc00 len=60 rc=0
"""

# real tracefs layout: events/<subsystem>/<event>/enable
EVENT_LAYOUT = {"sched_switch": "sched", "net_dev_xmit": "net", "net_dev_queue": "net"}


def make_fake_tracefs(tmp, trace_text="", missing=()):
    """Build a fake tracefs with the given events; 'missing' names are omitted."""
    root = Path(tmp)
    (root / "events").mkdir()
    (root / "trace").write_text(trace_text)
    (root / "tracing_on").write_text("0")
    for name, subsys in EVENT_LAYOUT.items():
        if name in missing:
            continue
        d = root / "events" / subsys / name
        d.mkdir(parents=True)
        (d / "enable").write_text("0")
    return root


class TestTracefsDiscovery(unittest.TestCase):
    def test_explicit_root_valid(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_fake_tracefs(tmp)
            self.assertEqual(tc.find_tracefs(tmp), root)

    def test_explicit_root_invalid(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(EnvironmentError):
                tc.find_tracefs(tmp)  # empty dir: no events/, no trace

    def test_no_tracefs_anywhere(self):
        saved = tc.DEFAULT_TRACEFS_CANDIDATES
        tc.DEFAULT_TRACEFS_CANDIDATES = ("/nonexistent/tracing",)
        try:
            with self.assertRaises(EnvironmentError):
                tc.find_tracefs(None)
        finally:
            tc.DEFAULT_TRACEFS_CANDIDATES = saved


class TestEventResolution(unittest.TestCase):
    def test_dotted_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_fake_tracefs(tmp)
            known, _ = tc.resolve_events(root, ["net.net_dev_xmit"])
            self.assertEqual(known["net.net_dev_xmit"], root / "events/net/net_dev_xmit/enable")

    def test_bare_name_globs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_fake_tracefs(tmp)
            known, _ = tc.resolve_events(root, ["net_dev_xmit"])
            self.assertEqual(known["net_dev_xmit"], root / "events/net/net_dev_xmit/enable")

    def test_unknown_collected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_fake_tracefs(tmp, missing=("net_dev_queue",))
            _, unknown = tc.resolve_events(root, ["net_dev_queue", "bogus_event"])
            self.assertEqual(set(unknown), {"net_dev_queue", "bogus_event"})


class TestCaptureSession(unittest.TestCase):
    """Fake clock + real file writes on a fake tracefs."""

    def run_session(self, trace_text=SAMPLE_TRACE, **kw):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = make_fake_tracefs(tmp.name, trace_text=trace_text)
        sleeps = []

        # The fake tracefs cannot fill the buffer during "sleep"; keep the
        # preloaded trace text so the session reads a realistic dump.
        self.addCleanup(setattr, tc, "clear_trace", tc.clear_trace)
        tc.clear_trace = lambda tracefs: None

        summary = tc.capture_session(root, kw.get("events", ["net_dev_xmit", "sched_switch"]),
                                     kw.get("seconds", 1.5), kw.get("out", "out.txt"),
                                     kw.get("buffer_kb"), kw.get("cpu_mask"),
                                     sleep=lambda s: sleeps.append(s))
        return summary, root, sleeps

    def test_session_enables_then_disables(self):
        summary, root, sleeps = self.run_session(seconds=1.5)
        self.assertEqual(sleeps, [1.5])
        # our events back to 0 after the session
        self.assertEqual((root / "events/net/net_dev_xmit/enable").read_text(), "0")
        self.assertEqual((root / "events/sched/sched_switch/enable").read_text(), "0")
        self.assertEqual((root / "tracing_on").read_text(), "0")
        # dump artifact written
        self.assertTrue(Path(summary["artifact"]).exists())

    def test_buffer_and_mask_written(self):
        _, root, _ = self.run_session(buffer_kb=8192, cpu_mask="0f")
        self.assertEqual(root.joinpath("buffer_size_kb").read_text(), "8192")
        self.assertEqual(root.joinpath("tracing_cpumask").read_text(), "0f")

    def test_summary_counts_and_span(self):
        summary, _, _ = self.run_session()
        self.assertEqual(summary["total_lines"], 4)
        pe = summary["per_event"]
        self.assertEqual(pe["net_dev_xmit"]["count"], 2)
        self.assertEqual(pe["sched_switch"]["count"], 1)
        self.assertAlmostEqual(summary["span_seconds"], 0.9004, places=4)

    def test_unknown_event_short_circuits_before_enable(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = make_fake_tracefs(tmp.name)
        with self.assertRaises(LookupError):
            tc.capture_session(root, ["net_dev_xmit", "nope_event"], 0.1, "o.txt",
                               sleep=lambda s: None)
        # nothing was enabled and tracing stayed off
        self.assertEqual((root / "events/net/net_dev_xmit/enable").read_text(), "0")
        self.assertEqual((root / "tracing_on").read_text(), "0")

    def test_disable_on_error(self):
        """If enabling the second event fails, the first is disabled again."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = make_fake_tracefs(tmp.name)
        first = root / "events/net/net_dev_xmit/enable"
        orig = tc.write_file

        def fail_on_sched(path, content):
            if "sched_switch" in str(path) and content == "1":
                raise OSError("simulated write failure")
            return orig(path, content)

        tc.write_file = fail_on_sched
        try:
            with self.assertRaises(OSError):
                tc.capture_session(root, ["net_dev_xmit", "sched_switch"], 0.1, "o.txt",
                                   sleep=lambda s: None)
        finally:
            tc.write_file = orig
        self.assertEqual(first.read_text(), "0", "first event must be disabled after failure")


class TestCli(unittest.TestCase):
    def test_main_happy_path(self):
        import contextlib
        import io

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        make_fake_tracefs(tmp.name, trace_text=SAMPLE_TRACE)
        self.addCleanup(setattr, tc, "clear_trace", tc.clear_trace)
        tc.clear_trace = lambda tracefs: None
        out = str(Path(tmp.name) / "dump.txt")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = tc.main(["--events", "net_dev_xmit,sched_switch", "--seconds", "0.01",
                          "--out", out, "--tracefs", tmp.name])
        self.assertEqual(rc, 0)
        summary = json.loads(buf.getvalue())
        self.assertEqual(summary["total_lines"], 4)
        self.assertTrue(Path(out).exists())

    def test_main_unknown_event_rc2(self):
        import contextlib
        import io

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        make_fake_tracefs(tmp.name)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = tc.main(["--events", "bogus_event", "--seconds", "0.01",
                          "--out", "x.txt", "--tracefs", tmp.name])
        self.assertEqual(rc, 2)

    def test_main_no_tracefs_rc2(self):
        saved = tc.DEFAULT_TRACEFS_CANDIDATES
        tc.DEFAULT_TRACEFS_CANDIDATES = ("/nonexistent/tracing",)
        try:
            rc = tc.main(["--events", "net_dev_xmit", "--seconds", "0.01", "--out", "x.txt"])
            self.assertEqual(rc, 2)
        finally:
            tc.DEFAULT_TRACEFS_CANDIDATES = saved


if __name__ == "__main__":
    unittest.main()
