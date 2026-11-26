"""Regenerates temperature_change_simulated.csv. The values are SIMULATED, not measured.

Model: Newton's law of cooling, T(t) = 22 + 58 * exp(-t / 900), plus Gaussian noise
(sd 0.25 degC), sampled every 60 s for 20 minutes, fixed seed 2026.
"""

from pathlib import Path

import numpy as np

rng = np.random.default_rng(2026)
times = np.arange(0, 1201, 60)
temps = 22 + 58 * np.exp(-times / 900) + rng.normal(0, 0.25, times.size)
lines = ["time_seconds,temperature_celsius"] + [f"{t},{v:.1f}" for t, v in zip(times, temps)]
Path(__file__).with_name("temperature_change_simulated.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")
