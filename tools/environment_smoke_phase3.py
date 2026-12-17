"""Run small functional checks for the Phase 3 additional packages."""
from importlib.metadata import version
from io import BytesIO
import sys

import numpy as np
import openpyxl
import pandas as pd
from SALib.analyze import morris as morris_analysis, sobol as sobol_analysis
from SALib.sample import morris, sobol


def main():
    assert sys.prefix != sys.base_prefix
    print("Python", sys.version.split()[0])
    for name in ("pandas", "openpyxl", "SALib"):
        print(name, version(name))

    file = BytesIO()
    frame = pd.DataFrame({"key": ["a", "b"], "units": [1200, 800]})
    frame.to_excel(file, index=False, engine="openpyxl")
    assert openpyxl.load_workbook(BytesIO(file.getvalue()), read_only=True).active["B2"].value == 1200
    assert pd.read_excel(BytesIO(file.getvalue()), engine="openpyxl")["units"].sum() == 2000
    print("Excel write/read: total", 2000)

    problem = {"num_vars": 2, "names": ["signal", "unused"], "bounds": [[0.0, 1.0], [0.0, 1.0]]}
    design = morris.sample(problem, 8, num_levels=4, seed=20261206)
    effects = morris_analysis.analyze(problem, design, design[:, 0], num_levels=4, seed=20261206)
    assert np.allclose(effects["mu_star"], [1, 0])
    print("Morris mu_star", list(map(float, effects["mu_star"])))
    design = sobol.sample(problem, 128, calc_second_order=False, seed=20261206)
    shares = sobol_analysis.analyze(problem, design[:, 0], calc_second_order=False, seed=20261206)
    assert abs(shares["S1"][0] - 1) < 0.06 and abs(shares["ST"][1]) < 1e-8
    print("Sobol S1", list(map(float, shares["S1"])), "ST", list(map(float, shares["ST"])))


if __name__ == "__main__":
    main()
