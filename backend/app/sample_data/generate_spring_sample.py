"""Regenerates spring_extension_simulated.csv. The values are SIMULATED, not measured.

Model: extension = 0.049 cm per gram * mass, plus Gaussian noise (sd 0.2 cm), two readings at each
mass from 0 to 500 g in 50 g steps, fixed seed 2027. The unloaded reading is zero by definition.
"""

from pathlib import Path

import numpy as np

rng = np.random.default_rng(2027)
masses = np.repeat(np.arange(0, 501, 50), 2)
extension = np.where(masses == 0, 0.0, 0.049 * masses + rng.normal(0, 0.2, masses.size))
lines = ["mass_grams,extension_cm"] + [f"{m},{e:.1f}" for m, e in zip(masses, extension)]
Path(__file__).with_name("spring_extension_simulated.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")
