"""Geometric checks and a small ASCII DXF parser for the bracket fixture."""
import math
import unittest
from cad import build_bracket


def pairs(text):
    lines = [line.strip() for line in text.splitlines()]
    assert len(lines) % 2 == 0
    return list(zip(lines[::2], lines[1::2]))


def entities(text):
    items = pairs(text)
    result = []
    current = None
    for code, value in items:
        if code == "0" and value in {"LINE", "CIRCLE"}:
            current = {"kind": value}
            result.append(current)
        elif code == "0":
            current = None
        elif current is not None and code in {"10", "20", "11", "21", "40"}:
            current[code] = float(value)
    return items, result


class BracketContract(unittest.TestCase):
    def setUp(self):
        self.part = build_bracket()

    def test_units_dimensions_and_clearances(self):
        part = self.part
        self.assertEqual(part["units"], "mm")
        self.assertEqual((part["width_mm"], part["height_mm"], part["thickness_mm"]), (100, 60, 8))
        self.assertEqual(set(part["axes"]), {"x", "y", "z"})
        self.assertGreaterEqual(part["min_ligament_mm"], 6)
        holes = part["holes"]
        self.assertEqual(len(holes), 2)
        self.assertEqual({(h["x_mm"], h["y_mm"], h["diameter_mm"]) for h in holes}, {(20,30,10),(80,30,10)})
        for hole in holes:
            radius = hole["diameter_mm"] / 2
            margin = min(hole["x_mm"]-radius, part["width_mm"]-hole["x_mm"]-radius,
                         hole["y_mm"]-radius, part["height_mm"]-hole["y_mm"]-radius)
            self.assertGreaterEqual(margin, part["min_ligament_mm"])
        spacing = math.hypot(holes[0]["x_mm"]-holes[1]["x_mm"], holes[0]["y_mm"]-holes[1]["y_mm"])
        self.assertGreaterEqual(spacing-(holes[0]["diameter_mm"]+holes[1]["diameter_mm"])/2, part["min_ligament_mm"])

    def test_dxf_round_trip_geometry(self):
        items, shapes = entities(self.part["dxf"])
        self.assertIn(("9", "$INSUNITS"), items)
        self.assertIn(("70", "4"), items)
        lines = [shape for shape in shapes if shape["kind"] == "LINE"]
        circles = [shape for shape in shapes if shape["kind"] == "CIRCLE"]
        self.assertEqual(len(lines), 4)
        self.assertEqual(len(circles), 2)
        segments = {((s["10"],s["20"]),(s["11"],s["21"])) for s in lines}
        expected = {((0.0,0.0),(100.0,0.0)),((100.0,0.0),(100.0,60.0)),
                    ((100.0,60.0),(0.0,60.0)),((0.0,60.0),(0.0,0.0))}
        self.assertEqual(segments, expected)
        self.assertEqual({(s["10"],s["20"],s["40"]) for s in circles}, {(20.0,30.0,5.0),(80.0,30.0,5.0)})

    def test_export_matches_design_without_duplication(self):
        _, shapes = entities(self.part["dxf"])
        circles = [shape for shape in shapes if shape["kind"] == "CIRCLE"]
        self.assertEqual(len(circles), len(self.part["holes"]))
        for hole in self.part["holes"]:
            self.assertIn((hole["x_mm"],hole["y_mm"],hole["diameter_mm"]/2),
                          {(s["10"],s["20"],s["40"]) for s in circles})


if __name__ == "__main__":
    unittest.main()
