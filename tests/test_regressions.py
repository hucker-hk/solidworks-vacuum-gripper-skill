"""无需启动 SOLIDWORKS 的参数与 SAT 回归测试。"""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from build_gripper import design, match_flange, verify_sat


class GripperRegressionTests(unittest.TestCase):
    def test_flange_by_variant(self):
        cases = [
            ("IRB2600-12/1.65", "IRB2600", 50, 6.5),
            ("IRB2600_12_165_C_01", "IRB2600", 50, 6.5),
            ("ABB IRB 2600ID-15/1.85", "IRB2600ID", 80, 9),
            ("IRB4400/L10", "IRB4400/L10", 50, 6.5),
            ("IRB4400/60", "IRB4400/60", 100, 11),
            ("IRB4400_60_196", "IRB4400/60", 100, 11),
        ]
        for model, variant, pcd, hole in cases:
            with self.subTest(model=model):
                flange = match_flange(model)
                self.assertEqual((flange["matched"], flange["pcd"], flange["hole_d"]),
                                 (variant, pcd, hole))
        for model in ("IRB4400", "IRB4400/L100", "IRB4400L/60"):
            with self.subTest(model=model), self.assertRaises(ValueError):
                match_flange(model)

    def test_small_cups_only_need_room_for_the_chamber(self):
        flange = match_flange("IRB2600")
        for shape in ("square", "round"):
            with self.subTest(shape=shape):
                small = design(flange, 230, 230, 100, shape)
                self.assertEqual((small["cup"], small["chamber"], small["tcp_z"]), (210, 170, 45))
                self.assertNotIn("port_xy", small)
                with self.assertRaises(ValueError):
                    design(flange, 60, 60, 100, shape)

    def test_truncated_sat(self):
        prefix = "2200 0 1 0\nCAD\n1 1e-6 1e-10\n-0 body #\n-1 name_attrib #\n-2 lump #\n"
        with tempfile.TemporaryDirectory() as folder:
            sat = Path(folder) / "test.sat"
            for tail in ("", "End-of-ACIS-data\n", "-3 shell #\n-4 face #\n"):
                with self.subTest(tail=tail), self.assertRaises(RuntimeError):
                    sat.write_text(prefix + tail, encoding="ascii")
                    verify_sat(sat)


if __name__ == "__main__":
    unittest.main()
