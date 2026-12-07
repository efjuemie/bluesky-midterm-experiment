"""仅在合成数据和临时文件上检查图表展示。"""

from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import warnings

from matplotlib import font_manager, rc_context, rcParams
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from IPython.core.pylabtools import print_figure
import numpy as np
import pandas as pd

from experiment_support import Experiment
from plot_support import configure_plotting, display_label


ROOT = Path(__file__).resolve().parents[1]


class PlotSupportTests(unittest.TestCase):
    def test_display_labels_keep_values_keys_and_order(self):
        original = pd.DataFrame({
            "phase": ["选举核心期", "outside", "custom_phase"],
            "sentiment": ["neutral", "negative", "unrecognized"],
            "share": [0.3, 0.5, np.nan],
        })
        snapshot = original.copy(deep=True)
        shown = original.assign(
            phase_display=original["phase"].map(lambda label: display_label(label, "phase")),
            sentiment_display=original["sentiment"].map(lambda label: display_label(label, "sentiment")),
        )
        pd.testing.assert_frame_equal(original, snapshot)
        pd.testing.assert_frame_equal(shown[original.columns], snapshot)
        self.assertEqual(shown["phase_display"].tolist(), ["选举核心期", "研究时段外", "custom_phase"])
        self.assertEqual(shown["sentiment_display"].tolist(), ["中性", "负向", "unrecognized"])
        self.assertEqual(display_label("Democratic Party", "target"), "民主党")
        self.assertEqual(display_label("Republican Party", "target"), "共和党")
        self.assertEqual(display_label("unclear", "stance"), "立场不明确")
        self.assertIs(display_label(pd.NA, "sentiment"), pd.NA)
        self.assertEqual(display_label(17, "target"), 17)

    def test_missing_font_has_actionable_error(self):
        with patch("plot_support._usable_face", return_value=None), \
             patch("plot_support.font_manager.findSystemFonts", return_value=[]):
            with self.assertRaisesRegex(RuntimeError, "Noto Sans CJK SC"):
                configure_plotting()

    def test_chinese_font_renders_screen_and_300_dpi_png(self):
        with rc_context(), TemporaryDirectory() as folder, redirect_stdout(StringIO()):
            try:
                family = configure_plotting(ROOT)
            except RuntimeError as error:
                self.skipTest(str(error))
            self.assertEqual(configure_plotting(ROOT), family)
            path = font_manager.findfont(family, fallback_to_default=False)
            face = font_manager.get_font(path)
            self.assertEqual(face.family_name, family)
            self.assertEqual(rcParams["axes.unicode_minus"], 0x2212 in face.get_charmap())

            fig = Figure(figsize=(7, 3), layout="constrained")
            FigureCanvasAgg(fig)
            ax = fig.subplots()
            ax.plot(["选前常态期", "选举核心期"], [-1, 2], label="重复协同事件")
            ax.set(title="协同传播与异常账号识别 · Bluesky / BERTopic",
                   xlabel="研究阶段", ylabel="发帖量（条）")
            ax.legend()
            preview = SimpleNamespace(figures=Path(folder), record=lambda path: path)
            with warnings.catch_warnings(record=True) as captured:
                warnings.simplefilter("always")
                fig.canvas.draw()
                inline_png = print_figure(fig, fmt="png")
                png = Experiment.figure(preview, fig, "font.png")
            self.assertTrue(inline_png.startswith(b"\x89PNG"))
            self.assertTrue(png.read_bytes().startswith(b"\x89PNG"))
            self.assertFalse([str(item.message) for item in captured if "glyph" in str(item.message).lower()])


if __name__ == "__main__":
    unittest.main()
