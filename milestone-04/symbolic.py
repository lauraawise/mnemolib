"""M4 planning adapter: constrain M1 UCS routes using the M2 CSP assignment."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from mnemolib.search.csp import solve
from mnemolib.search.csp.constraints import VARIABLE_NAMES, QUERY_FEATURES
from mnemolib.search.ucs import uniform_cost_search
from mnemolib.search.mnemolib_graph import MNEMOLIB_SEARCH_GRAPH


def plan_search(features: dict) -> dict:
    baseline = uniform_cost_search(MNEMOLIB_SEARCH_GRAPH, "start", "results_presented")
    # M2 requires at least one active module, even if the user has no clues.
    # Do not present an arbitrary solver assignment as a known user clue.
    if not any(features.get(name) is True for name in QUERY_FEATURES):
        return {"status": "NEED_CLUES", "csp_assignment": None, "stats": None,
                "ucs_baseline": baseline, "ucs_constrained": None,
                "ucs_status": "NOT_RUN", "active_modules": [],
                "route_modules": [], "active_modules_not_on_route": [],
                "note": "No remembered clues were supplied; ask for a clue. Costs are estimates."}

    solution, stats = solve(features, return_stats=True)
    if solution is None:
        return {"status": "NOT_FOUND", "csp_assignment": None, "stats": stats,
                "ucs_baseline": baseline, "ucs_constrained": None,
                "ucs_status": "NOT_RUN", "active_modules": [],
                "route_modules": [], "active_modules_not_on_route": [],
                "note": "No feasible CSP assignment; do not invent a search plan."}

    active = [node for var, node in VARIABLE_NAMES.items() if solution.get(var) == 1]
    inactive = set(VARIABLE_NAMES.values()) - set(active)
    # Copy the original graph and exclude every inactive module. No new edge/cost.
    graph = {node: [(dst, cost) for dst, cost in edges if dst not in inactive]
             for node, edges in MNEMOLIB_SEARCH_GRAPH.items() if node not in inactive}
    route = uniform_cost_search(graph, "start", "results_presented")
    route_modules = [node for node in route[0] if node in active] if route else []
    return {"status": "OK", "csp_assignment": solution, "stats": stats,
            "ucs_baseline": baseline, "ucs_constrained": route,
            "ucs_status": "OK" if route else "NO_COMPATIBLE_PATH",
            "active_modules": active, "route_modules": route_modules,
            "active_modules_not_on_route": [node for node in active if node not in route_modules],
            "note": ("Costs are M1 estimates, not measured API latency. The constrained route is the cheapest "
                     "compatible original path, not necessarily a path covering all active modules. "
                     "Use actual user clues from active modules for the catalog query; never invent missing clues. "
                     "If no compatible route exists, use CSP guidance and do not claim a UCS route was executed. "
                     "Planning output is not catalog evidence.")}
