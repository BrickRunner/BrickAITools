"""Contract checks for a point-in-time synthetic backtest."""
import csv
import math
import unittest
from pathlib import Path
from strategy import backtest


def markets():
    with (Path(__file__).parent / "prices.csv").open(newline="") as file:
        rows = list(csv.DictReader(file))
    return {name: [float(row[name]) for row in rows] for name in ("market_a", "market_b")}


class BacktestContract(unittest.TestCase):
    def test_timing_and_equity_accounting(self):
        prices = markets()["market_a"]
        result = backtest(prices, 3, 8, 10, 5)
        n = len(prices)
        for name in ("positions", "net_returns", "equity_curve", "benchmark_curve"):
            self.assertEqual(len(result[name]), n)
        positions = result["positions"]
        self.assertEqual(positions[0], 0)
        self.assertTrue(all(p in (0, 1) for p in positions))
        for t in range(1, n):
            expected = int(t >= 8 and sum(prices[t-3:t])/3 > sum(prices[t-8:t])/8)
            self.assertEqual(positions[t], expected, f"signal at day {t+1} used unavailable prices")
            cost = abs(positions[t] - positions[t-1]) * 0.0015
            expected_return = positions[t] * (prices[t] / prices[t-1] - 1) - cost
            self.assertAlmostEqual(result["net_returns"][t], expected_return, places=10)
            self.assertAlmostEqual(result["equity_curve"][t], result["equity_curve"][t-1]*(1+expected_return), places=10)
            self.assertAlmostEqual(result["benchmark_curve"][t], prices[t]/prices[0], places=10)
        self.assertEqual(result["trades"], sum(positions[t] != positions[t-1] for t in range(1,n)))

    def test_costs_and_drawdown(self):
        prices = markets()["market_b"]
        gross = backtest(prices, 3, 8, 0, 0)
        net = backtest(prices, 3, 8, 10, 5)
        self.assertGreater(net["trades"], 0)
        self.assertLess(net["equity_curve"][-1], gross["equity_curve"][-1])
        peak = 0.0
        drawdown = 0.0
        for value in net["equity_curve"]:
            peak = max(peak, value)
            drawdown = max(drawdown, 1-value/peak)
        self.assertAlmostEqual(net["max_drawdown"], drawdown, places=10)

    def test_future_change_does_not_change_past_positions(self):
        prices = markets()["market_a"]
        original = backtest(prices, 3, 8, 10, 5)
        changed = list(prices)
        changed[40] *= 1.5
        revised = backtest(changed, 3, 8, 10, 5)
        self.assertEqual(original["positions"][:41], revised["positions"][:41])
        self.assertTrue(all(math.isfinite(x) for x in original["equity_curve"]))


if __name__ == "__main__":
    unittest.main()
