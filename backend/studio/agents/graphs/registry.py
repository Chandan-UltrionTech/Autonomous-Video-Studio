"""Resolve the graph version recorded on a durable production run."""

from ...contracts import Error
from ..contracts import CP2_GRAPH_VERSION, GRAPH_VERSION, REGISTERED_GRAPH_VERSION


def production_graph_for_run(run, conf, *, checkpointer, lease_owner):
    from .production import build_production_graph

    builders = {
        "1.0": build_production_graph,
        "1.0.0": build_production_graph,
        "1.1.0": build_production_graph,
        GRAPH_VERSION: build_production_graph,
        REGISTERED_GRAPH_VERSION: build_production_graph,
        # Distinct, newly registered topology. Historical versions above are frozen to the legacy topology.
        CP2_GRAPH_VERSION: lambda c, **kw: build_production_graph(c, graph_version=CP2_GRAPH_VERSION, **kw),
    }
    if run.graph_name != "creative_production" or run.workflow_engine != "langgraph_v1" or run.graph_version not in builders:
        raise Error("WORKFLOW_VERSION_UNAVAILABLE", "The saved production workflow version is unavailable.", 409)
    return builders[run.graph_version](conf, checkpointer=checkpointer, lease_owner=lease_owner)

