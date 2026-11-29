"""Fixture-only point-in-time reference, not an investment system."""


def backtest(prices, short_window=3, long_window=8, fee_bps=10, slippage_bps=5):
    if not (1 <= short_window < long_window <= len(prices)):
        raise ValueError("window lengths are invalid")
    if any(price <= 0 for price in prices):
        raise ValueError("prices must be positive")
    positions = [0] * len(prices)
    returns = [0.0] * len(prices)
    equity = [1.0] * len(prices)
    benchmark = [1.0] * len(prices)
    cost = (fee_bps + slippage_bps) / 10000
    trades = 0
    for t in range(1, len(prices)):
        if t >= long_window:
            short_mean = sum(prices[t-short_window:t]) / short_window
            long_mean = sum(prices[t-long_window:t]) / long_window
            positions[t] = int(short_mean > long_mean)
        changed = abs(positions[t] - positions[t-1])
        trades += changed
        returns[t] = positions[t] * (prices[t]/prices[t-1]-1) - changed*cost
        equity[t] = equity[t-1]*(1+returns[t])
        benchmark[t] = prices[t]/prices[0]
    peak = 0.0
    maximum = 0.0
    for value in equity:
        peak = max(peak, value)
        maximum = max(maximum, 1-value/peak)
    return {"positions": positions, "net_returns": returns, "equity_curve": equity,
            "benchmark_curve": benchmark, "max_drawdown": maximum, "trades": trades}
