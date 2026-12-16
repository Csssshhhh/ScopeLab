import unittest

import numpy as np

from scope import analyze, demo, load_csv


class ScopeTests(unittest.TestCase):
    def test_two_tones(self):
        m, _, _ = analyze(*load_csv(demo()))
        for key, expected in {
            "Vpp": 1.8,
            "mean_V": 0.5,
            "rms_V": np.sqrt(0.755),
            "ac_rms_V": np.sqrt(0.505),
            "bin_Hz": 50,
        }.items():
            self.assertAlmostEqual(m[key], expected, places=8)
        np.testing.assert_allclose(
            [(p["Hz"], p["Vpk"]) for p in m["peaks"]],
            [(1000, 1), (3000, 0.1)],
            rtol=1e-8,
        )

    def test_units(self):
        t, x = load_csv(
            ("time_us,ch1_mV\n" + "".join(f"{i},250\n" for i in range(-8, 8))).encode()
        )
        self.assertAlmostEqual(t[0], -8e-6, places=12)
        self.assertAlmostEqual(x[0], 0.25)

    def test_odd_length(self):
        t = np.arange(101) / 101
        self.assertAlmostEqual(analyze(t, np.cos(2 * np.pi * 18 * t))[2][18], 1)

    def test_even_nyquist(self):
        n = np.arange(128)
        self.assertAlmostEqual(analyze(n / 128, (-1.0) ** n)[2][-1], 1)

    def test_dc(self):
        m, _, _ = analyze(np.arange(128), np.full(128, 0.25))
        self.assertEqual(m["peaks"], [])
        self.assertEqual(m["ac_rms_V"], 0)

    def test_refuse_bad_headers_and_rows(self):
        for raw in [
            b"freq_Hz,ch1_V\n",
            b"time_s,ch1\n",
            b"time_s,ch1_V\n1,\n",
            b"time_s,ch1_V\n1,2\n",
            demo() + b"1,NaN\n",
            demo() + b"1,2,3\n",
        ]:
            with self.subTest(raw=raw[:25]), self.assertRaises(ValueError):
                load_csv(raw)

    def test_bad_clock(self):
        for offset in [1, -1, -2, 0.002]:
            t = np.arange(50, dtype=float)
            t[20:] += offset
            with self.subTest(offset=offset), self.assertRaises(ValueError):
                analyze(t, np.zeros(50))


if __name__ == "__main__":
    unittest.main()
