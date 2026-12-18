import unittest

import numpy as np
import pandas as pd

from components.graficos_mercado import figura_dlmp, figura_multiplicador


class MapasLocacionaisTest(unittest.TestCase):
    def test_grid_separates_buses_and_missing_intervals_in_both_maps(self):
        data = pd.DataFrame([
            ("675", "A", 4, -4.0),
            ("671", "C", 1, 2.5),
            ("671", "A", 1, 0.0),
            ("671", "A", 4, 1.25),
        ], columns=["node", "fase", "t", "dlmp_signal"]).assign(lambda_raw=lambda df: df.dlmp_signal)
        before = data.copy(deep=True)
        for factory in (figura_dlmp, figura_multiplicador):
            with self.subTest(factory=factory.__name__):
                fig = factory(data, 15, periodo=(0, 5))
                heat = fig.data[0]
                self.assertEqual(tuple(fig.layout.yaxis.ticktext), ("671 · Fase A", "671 · Fase C", "675 · Fase A"))
                self.assertEqual(list(heat.x), [0, 1, 2, 4, 5, 6])
                np.testing.assert_array_equal(heat.z, [
                    [np.nan, 0, np.nan, 1.25, np.nan],
                    [np.nan, 2.5, np.nan, np.nan, np.nan],
                    [np.nan, np.nan, np.nan, -4, np.nan],
                ])
                self.assertEqual((heat.zmin, heat.zmax), (-4, 4))
                self.assertFalse(heat.hoverongaps)
                self.assertIn("Barra 671 · Fase A", heat.text[0][1])
                self.assertIn("00:15 · t = 1", heat.text[0][1])
                self.assertIn("0,0", heat.text[0][1])
                self.assertIsNone(heat.text[0][2])
                self.assertEqual([s.y0 for s in fig.layout.shapes if s.yref == "y"], [1.5])
                self.assertEqual([s.x0 for s in fig.layout.shapes if s.xref == "x"], [4])
        pd.testing.assert_frame_equal(data, before)

    def test_bar_only_map_handles_a_sparse_grid_without_filling_the_gap(self):
        data = pd.DataFrame({"node": ["001", "001"], "t": [0, 100_000], "dlmp_eur_mwh": [2.5, 0.0]})
        fig = figura_dlmp(data, 15)
        heat = fig.data[0]
        self.assertEqual(tuple(fig.layout.yaxis.ticktext), ("001",))
        self.assertEqual(list(heat.x), [0, 1, 100_000, 100_001])
        np.testing.assert_array_equal(heat.z, [[2.5, np.nan, 0.0]])
        self.assertIn("2,5 EUR/MWh", heat.text[0][0])
        self.assertLessEqual(len(fig.layout.shapes), 24)
