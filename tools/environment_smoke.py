"""Exercise required imports and three actual solver calls in the project venv."""
from importlib.metadata import version
import sys

import jsonschema
import networkx as nx
import numpy as np
import pytest
from ortools.graph.python import min_cost_flow
from ortools.sat.python import cp_model
from scipy.optimize import linprog


def main():
    assert sys.prefix != sys.base_prefix, "Use the project virtual environment"
    print("Interpreter", sys.executable, sys.version.split()[0])
    for name in ("numpy", "scipy", "ortools", "networkx", "pytest", "jsonschema"):
        print(name, version(name))

    lp = linprog([-1], bounds=[(0, 2)], method="highs")
    assert lp.status == 0 and np.isclose(lp.fun, -2)
    print("SciPy HiGHS", lp.status, lp.fun)

    model = cp_model.CpModel()
    x = model.new_int_var(0, 3, "x")
    model.maximize(x)
    solver = cp_model.CpSolver()
    status = solver.solve(model)
    assert status == cp_model.OPTIMAL and solver.value(x) == 3
    print("CP-SAT", solver.status_name(status), solver.value(x))

    flow = min_cost_flow.SimpleMinCostFlow()
    flow.add_arc_with_capacity_and_unit_cost(0, 1, 3, 4)
    flow.set_node_supply(0, 2)
    flow.set_node_supply(1, -2)
    status = flow.solve()
    assert status == flow.OPTIMAL and flow.optimal_cost() == 8
    print("OR-Tools min-cost flow", status.name, flow.optimal_cost())

    graph = nx.MultiDiGraph()
    graph.add_edge("a", "b", weight=-2)
    graph.add_edge("a", "b", weight=3)
    graph.add_edge("b", "a", weight=1)
    assert nx.negative_edge_cycle(graph, weight="weight")
    print("NetworkX parallel-edge negative cycle", True)

    jsonschema.Draft202012Validator({"type": "integer"}).validate(1)
    assert pytest.__version__ == version("pytest")
    print("JSON Schema Draft 2020-12 and pytest import PASS")


if __name__ == "__main__":
    main()
