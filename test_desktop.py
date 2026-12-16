import json
import tempfile
import unittest
from pathlib import Path
from time import monotonic
from unittest.mock import patch

import numpy as np
from docx import Document
from openpyxl import Workbook, load_workbook
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from scipy.io import savemat

from analysis_core import WINDOWS, Config, analyze
from app import Main, application, batch
from dialogs import Assistant, ImportDialog, Settings
from records import Trace, demo, read_table
from reports import bundle

SAMPLE = Path(__file__).parent / "example/demo.csv"


def use(table, **overrides):
    c = dict(
        tc=table.time,
        vc=table.channels[0],
        tu=table.units[table.time],
        vu=table.units[table.channels[0]],
        start=table.first,
        rate=None,
    )
    c.update(overrides)
    return table.trace(**c)


class ImportTests(unittest.TestCase):
    def setUp(self):
        self.work = tempfile.TemporaryDirectory()
        self.addCleanup(self.work.cleanup)
        self.file = Path(self.work.name) / "波形.csv"

    def write(self, data):
        self.file.write_text(data, encoding="utf-8-sig")
        return read_table(self.file)

    def test_reference(self):
        data = read_table(SAMPLE)
        self.assertEqual(data.units, ["s", "V"])
        m = analyze(use(data))
        self.assertAlmostEqual(m.values["Vpp"], 1.8)
        self.assertAlmostEqual(m.values["ac"], np.sqrt(0.505))
        self.assertAlmostEqual(m.values["peak"], 1000)
        self.assertAlmostEqual(m.values["amplitude"], 1)

    def test_double_header(self):
        d = self.write(
            "Model,test\nTIME,CH1,CH2\n(s),(mV),(V)\n"
            + "".join(f"{i},1000,2\n" for i in range(-10, 20))
        )
        self.assertEqual(d.channels, [1, 2])
        self.assertEqual(d.units, ["s", "mV", "V"])
        self.assertEqual(use(d).volts[0], 1)
        self.assertEqual(use(d).time[0], -10)

    def test_increment(self):
        d = self.write(
            "X,CH1,Start,Increment\nSecond,Volt,-1E-3,1E-5\n"
            + "".join(f"{i},1,,\n" for i in range(30))
        )
        self.assertAlmostEqual(use(d).time[1], -0.00099)

    def test_side_columns(self):
        info = [
            "Record Length,30",
            "Sample Interval,0.0001",
            "Vertical Units,V",
            "Horizontal Units,s",
            "Scale,1",
            "Offset,0",
            "Atten,1",
            "Trigger,0",
        ]
        d = self.write(
            "".join(
                f"{info[i] if i < len(info) else ','},,{i / 1e4},3\n" for i in range(30)
            )
        )
        self.assertEqual(len(use(d).time), 30)
        self.assertEqual(d.units[3:5], ["s", "V"])

    def test_single_column(self):
        d = self.write("ch1_mV\n" + "1\n" * 20)
        self.assertRaises(ValueError, d.trace, -1, 0, "", "mV", 2)
        self.assertAlmostEqual(d.trace(-1, 0, "", "mV", 2, 1e3).time[-1], 0.019)

    def test_stop_invalid(self):
        for bad in ["frequency_Hz,ch1_V", "fft,ch1_V"]:
            self.assertRaises(ValueError, self.write, bad + "\n" + "1,0\n" * 20)
        for v in ["nan", "", "inf", "invalid"]:
            d = self.write(
                "time_s,ch1_V\n"
                + "".join(f"{i},{v if i == 2 else 0}\n" for i in range(20))
            )
            self.assertRaises(ValueError, use, d)
        d = self.write(
            "time_s,ch1_V\n" + "".join(f"{i},1\n" for i in range(30) if i != 9)
        )
        self.assertRaises(ValueError, use, d)

    def test_excel_mat(self):
        for suffix in [".xlsx", ".mat"]:
            f = self.file.with_suffix(suffix)
            if suffix == ".xlsx":
                w = Workbook()
                s = w.active
                s.append(["time_ms", "ch1_mV"])
                for i in range(32):
                    s.append([i, 1000])
                w.save(f)
            else:
                savemat(f, dict(time_ms=np.arange(32), ch1_mV=np.full(32, 1000)))
            d = read_table(f)
            self.assertAlmostEqual(use(d).time[-1], 0.031)
            self.assertEqual(use(d).volts[0], 1)

    def test_batch(self):
        d = read_table(SAMPLE)
        m = use(d).mapping
        m["first"] = d.first
        self.file.write_text("time_ms,ch1_mV\n" + "0,2\n" * 20)
        path = self.file.with_suffix(".xlsx")
        self.assertEqual(batch([SAMPLE, self.file], m, Config(), path), (1, 1))
        book = load_workbook(path)
        self.assertEqual(book.worksheets[0]["D2"].value, 2000)
        self.assertEqual(book["未处理"].max_row, 1)
        book.close()


class ProcessingTests(unittest.TestCase):
    def test_coherent_distortion(self):
        from tones import coherent, describe

        a = analyze(use(read_table(SAMPLE)))
        metrics = coherent(a, 1000)
        self.assertAlmostEqual(metrics["thd_percent"], 10)
        self.assertAlmostEqual(metrics["sinad_dB"], 20)
        self.assertAlmostEqual(metrics["sfdr_dB"], 20)
        self.assertIn("相位", describe([a, a], 1000))
        self.assertRaises(ValueError, coherent, a, 1003)
        self.assertRaises(
            ValueError,
            coherent,
            analyze(Trace("dc", np.arange(200.0), np.ones(200), "")),
            0.1,
        )

    def test_leakage_rejected(self):
        from tones import coherent

        t = np.arange(1000) / 1000
        r = analyze(Trace("off bin", t, np.sin(2 * np.pi * 30.4 * t), ""))
        self.assertRaises(ValueError, coherent, r, 30)

    def test_windows_and_psd(self):
        for window in WINDOWS:
            r = analyze(
                use(read_table(SAMPLE)),
                Config(window=window, band_lo=800, band_hi=1200),
            )
            self.assertAlmostEqual(r.values["amplitude"], 1, places=7)
            self.assertAlmostEqual(r.values["band"], np.sqrt(0.5), places=6)
            self.assertAlmostEqual(np.sum(r.psd) * r.df, 0.505, places=6)

    def test_frequency(self):
        for i in [0, 1]:
            r = analyze(demo(i))
            self.assertLess(abs(r.values["frequency"] - 1000), 1)
            self.assertNotIn("duty", r.values)
        r = analyze(demo(2))
        self.assertAlmostEqual(r.values["duty"], 100 * 358 / 1024)
        self.assertNotIn("rise", r.values)

    def test_edges(self):
        n = np.arange(12000)
        y = np.interp(n % 1000, [0, 99, 199, 499, 599, 999], [0, 0, 1, 1, 0, 0])
        m = analyze(Trace("pulse", n / 1e6, y, "")).values
        self.assertAlmostEqual(m["rise"], 80e-6)
        self.assertAlmostEqual(m["fall"], 80e-6)
        self.assertAlmostEqual(m["duty"], 40.0)

    def test_dc_and_nyquist(self):
        for n in [1000, 1001]:
            for k in [0, 45, n // 2 if n % 2 == 0 else 80]:
                i = np.arange(n)
                m = analyze(Trace("sine", i / n, np.cos(2 * np.pi * k * i / n), ""))
                if k:
                    self.assertAlmostEqual(m.amp[k], 1)
                else:
                    self.assertEqual(m.peaks, [])

    def test_filters(self):
        for mode in ["低通", "高通", "带通", "带阻", "陷波", "滑动平均", "中值"]:
            raw = demo()
            before = raw.volts.copy()
            o = analyze(raw, Config(mode=mode, low=1550, high=4000))
            if mode == "低通":
                self.assertLess(o.amp[24], 0.01)
            np.testing.assert_array_equal(before, raw.volts)
        self.assertRaises(ValueError, analyze, demo(), Config(mode="高通", low=2e6))

    def test_gate(self):
        o = analyze(demo(), Config(start=0.001, stop=0.004))
        self.assertEqual(len(o.x), 3072)
        self.assertAlmostEqual(o.t[0], 0.001)
        self.assertRaises(ValueError, analyze, demo(), Config(start=0, stop=0.1))

    def test_nonuniform(self):
        t = demo()
        t.time[5] += 1e-8
        self.assertRaises(ValueError, analyze, t)


class DesktopTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = application()

    def setUp(self):
        self.win = Main()
        self.win.setAttribute(Qt.WA_DontShowOnScreen)
        self.win.show()
        self.app.processEvents()
        self.addCleanup(self.win.close)

    def wait(self):
        until = monotonic() + 15
        while self.win.job and monotonic() < until:
            QTest.qWait(20)
        self.assertIsNone(self.win.job)

    def test_small_window(self):
        w = self.win
        w.resize(1024, 640)
        self.app.processEvents()
        a, b = w.source_cards
        self.assertLess(a.geometry().bottom(), b.geometry().top())
        self.assertLess(b.geometry().bottom(), w.addb.geometry().top())
        self.assertGreaterEqual(w.time.height(), 132)

    def test_toolbar(self):
        w = self.win
        for widget in [
            w.cursor_btn,
            w.gate,
            w.active,
            w.spectrum,
            w.compare,
            *w.sources,
            *w.vals.values(),
        ]:
            if widget is w.vals["band"]:
                continue
            self.assertTrue(widget.isVisibleTo(w))
            self.assertTrue(w.isAncestorOf(widget))
            self.assertGreater(widget.width(), 0)
        self.assertGreater(w.gate.width(), 60)
        first = w.results[0]
        w.swap.click()
        self.assertIs(w.results[1], first)
        w.remove_b()
        self.assertEqual(len(w.results), 1)
        w.load_demo(2)
        self.assertIn("34.96", w.vals["duty"].text())
        w.load_demo(1)
        w.window.setCurrentIndex(1)
        w.window_change()
        self.wait()
        self.assertEqual(w.config.window, "Hamming")

    def test_cursor_and_zoom(self):
        w = self.win
        chart = w.time
        chart.setview(0.0001, 0.006)
        self.assertEqual(len(w.results[0].t), 8192)
        w.cursor_btn.click()
        QTest.mousePress(chart, Qt.LeftButton, pos=QPoint(155, 55))
        QTest.mouseMove(chart, QPoint(405, 85))
        QTest.mouseRelease(chart, Qt.LeftButton, pos=QPoint(405, 85))
        self.assertTrue(w.gate.isEnabled())
        w.gate.click()
        self.wait()
        self.assertLess(len(w.results[0].t), 8192)
        w.reset_gate()
        self.wait()
        self.assertEqual(len(w.results[0].t), 8192)

    def test_import_dialog_and_assistant(self):
        w = self.win

        def accept(dialog):
            dialog.ready.setChecked(True)
            dialog.verify()
            return dialog.result()

        with patch.object(ImportDialog, "exec", accept):
            w.getfile(str(SAMPLE))
            self.wait()
        self.assertEqual(len(w.results), 1)
        self.assertAlmostEqual(w.results[0].values["peak"], 1000)
        dlg = Settings(w, Config())
        dlg.fields["mode"].setCurrentText("低通")
        dlg.apply()
        self.assertEqual(dlg.config.mode, "低通")
        assistant = Assistant(w, w.results)
        assistant.quick("噪声来源")
        self.assertIn("测点", assistant.out.toPlainText())

    def test_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "导出"
            bundle(out, self.win.results)
            self.assertTrue((out / "ScopeLab.pdf").read_bytes().startswith(b"%PDF"))
            self.assertIn("<svg", (out / "ScopeLab.svg").read_text(encoding="utf8"))
            self.assertEqual(len(Document(out / "ScopeLab.docx").tables[0].rows), 17)
            self.assertEqual(
                len(json.loads((out / "measurements.json").read_text(encoding="utf8"))),
                2,
            )
            self.assertAlmostEqual(
                analyze(use(read_table(out / "A_time.csv"))).values["Vpp"],
                self.win.results[0].values["Vpp"],
            )
            self.assertRaises(FileExistsError, bundle, out, self.win.results)


if __name__ == "__main__":
    unittest.main()
