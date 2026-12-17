"""Generator model, limits and simulated driver (ported from lifu-gui's tests)."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from calcium.fg.afg1022 import SimulatedAFG             # noqa: E402
from calcium.fg.sonication import Limits, Protocol      # noqa: E402
from calcium.fg.units import fmt_clock, fmt_freq, fmt_time   # noqa: E402


class SonicationProtocol(unittest.TestCase):
    def test_derived_parameters(self):
        p = Protocol(freq_hz=500e3, prf_hz=1000, duty_cycle_pct=50, duration_s=2)
        self.assertEqual(p.cycles_per_burst, 250)
        self.assertAlmostEqual(p.actual_duty_cycle_pct, 50)
        self.assertEqual(p.n_bursts, 2000)
        self.assertAlmostEqual(p.prp_s, 1e-3)

    def test_duty_cycle_rounds_to_whole_cycles(self):
        p = Protocol(freq_hz=500e3, prf_hz=1000, duty_cycle_pct=0.3)
        self.assertEqual(p.cycles_per_burst, 2)            # 1.5 -> 2
        _, warnings = p.validate(Limits())
        self.assertTrue(warnings)

    def test_limits_reject(self):
        errors, _ = Protocol(amplitude_vpp=50).validate(Limits())
        self.assertTrue(any("Amplitude" in e for e in errors))
        errors, _ = Protocol(duty_cycle_pct=95).validate(Limits())
        self.assertTrue(errors)

    def test_burst_cycle_limit_is_configurable(self):
        p = Protocol(freq_hz=1.5e6, prf_hz=10, duty_cycle_pct=40)  # 60 000 cycles
        self.assertEqual(p.cycles_per_burst, 60000)
        errors, _ = p.validate(Limits(burst_cycles=(1, 50_000)))
        self.assertTrue(any("cycles per burst" in e for e in errors))
        errors, _ = p.validate(Limits())
        self.assertFalse(errors)

    def test_duration_shorter_than_period(self):
        errors, _ = Protocol(prf_hz=10, duration_s=0.05).validate(Limits())
        self.assertTrue(any("shorter" in e for e in errors))

    def test_out_of_range_fields(self):
        limits = Limits()
        self.assertEqual(Protocol(freq_hz=500e3, prf_hz=1000, duty_cycle_pct=50)
                         .out_of_range_fields(limits), set())
        self.assertEqual(Protocol(amplitude_vpp=50).out_of_range_fields(limits),
                         {"amplitude_vpp"})
        self.assertIn("prf_hz", Protocol(prf_hz=0).out_of_range_fields(limits))
        self.assertIn("duration_s", Protocol(prf_hz=10, duration_s=0.05)
                      .out_of_range_fields(limits))
        p = Protocol(freq_hz=1.5e6, prf_hz=10, duty_cycle_pct=40)
        self.assertIn("duty_cycle_pct",
                      p.out_of_range_fields(Limits(burst_cycles=(1, 50_000))))

    def test_limits_file_ignores_unknown_keys(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "limits.json"
            f.write_text('{"amplitude_vpp": [0.01, 8], "comment": "x"}')
            lim = Limits.load(f)
            self.assertEqual(lim.amplitude_vpp, (0.01, 8))
            self.assertEqual(lim.prf_hz, Limits().prf_hz)

    def test_missing_limits_file_is_created_with_defaults(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "fg" / "limits.json"
            self.assertEqual(Limits.load(f), Limits())
            self.assertTrue(f.exists())
            self.assertEqual(Limits.load(f), Limits())


class SimulatedDriver(unittest.TestCase):
    def test_configure_readback_and_switching(self):
        drv = SimulatedAFG()
        drv.configure(Protocol(prf_hz=1000))
        self.assertEqual(drv.state["SOURCE1:BURST:NCYCLES"], "250")
        self.assertEqual(drv.state["SOURCE1:BURST:SOURCE"], "EXTernal")
        self.assertEqual(drv.state["SOURCE2:FUNCTION:SHAPE"], "SQUare")
        self.assertAlmostEqual(float(drv.state["SOURCE2:FREQUENCY:FIXED"]), 1000)
        self.assertEqual(drv.state["OUTPUT1:STATE"], "OFF")   # configure leaves it off
        self.assertEqual(drv.readback()["ch1_ncycles"], "250")
        drv.output_on()
        self.assertEqual(drv.state["OUTPUT1:STATE"], "ON")
        self.assertEqual(drv.state["OUTPUT2:STATE"], "ON")
        drv.output_off()
        self.assertEqual(drv.commands[-2:], ["OUTPut2:STATe OFF",
                                             "OUTPut1:STATe OFF"])


class Units(unittest.TestCase):
    def test_formatting(self):
        self.assertEqual(fmt_time(2.5e-4), "250 µs")
        self.assertEqual(fmt_time(0.1), "100 ms")
        self.assertEqual(fmt_time(360), "360 s")
        self.assertEqual(fmt_freq(1.5e6), "1.5 MHz")
        self.assertEqual(fmt_freq(10), "10 Hz")
        self.assertEqual(fmt_clock(0), "00:00.0")
        self.assertEqual(fmt_clock(59.96), "01:00.0")
        self.assertEqual(fmt_clock(360), "06:00.0")


if __name__ == "__main__":
    unittest.main()
