from types import SimpleNamespace

import pytest
from studio.agents.graphs.registry import production_graph_for_run
from studio.contracts import Error


@pytest.mark.parametrize("version", ["1.0.0", "1.2.0", "2.0.0", "99.0.0"])
def test_graph_registry_routes_saved_versions_without_falling_back(monkeypatch, version):
    monkeypatch.setattr("studio.agents.graphs.production.build_production_graph", lambda *_, **kwargs: kwargs)
    run = SimpleNamespace(graph_name="creative_production", workflow_engine="langgraph_v1", graph_version=version)
    if version == "99.0.0":
        with pytest.raises(Error) as error:
            production_graph_for_run(run, None, checkpointer="saved", lease_owner="worker")
        assert error.value.code == "WORKFLOW_VERSION_UNAVAILABLE"
    else:
        assert production_graph_for_run(run, None, checkpointer="saved", lease_owner="worker") == {
            "checkpointer": "saved", "lease_owner": "worker",
        }
