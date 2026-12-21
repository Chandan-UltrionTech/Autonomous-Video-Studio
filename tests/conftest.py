"""Permit fixture transports in legacy tests while denying external Python sockets."""

import ipaddress
import socket

import pytest

# Existing integration suites simulate the operator-enabled configuration.
# New modules exercise the real default unless explicitly marked.
LEGACY_FIXTURES = frozenset("""
test_ai_editor test_concurrency_and_finance test_cp2_assets
test_cp2_evaluation test_cp2_graph test_cp2_tools
test_cp2_workspace_managed test_cp2_workspace_service test_creative_critic_sampling
test_creative_plan test_e2e_workflow test_hybrid_timeline
test_idea_discovery test_instagram test_langgraph_multi_agent
test_langgraph_recovery_and_scenarios test_licensed_coding_assets test_multiplatform_delivery
test_paid_intelligence test_phase_a_reliability test_phase_b_coding_lifecycle
test_phase_c_d_benchmarks test_phase_e_autopilot test_phase_f_publishing
test_phase_g_langgraph_default test_phase_h_i_j_ops test_phase_k_real_browser_e2e
test_preview_and_repair_routing test_production_recovery_matrix test_providers
test_references test_release_policy test_research_evidence_gate
test_research_policy test_screenwriter_dialogue test_self_managed_coding
test_skill_source test_skills_platform test_source_export
test_source_repair_plan test_specialist_context test_speech
test_studio test_studio_completion test_usage_analytics
test_ux_redesign_api test_v2_dynamic test_video_generation
test_voice_audition test_voice_integration test_voice_platform
test_workstream4_specialist_skills_workflow test_youtube
""".split())


@pytest.fixture(autouse=True)
def local_test_network(monkeypatch, request):
    from studio import spending

    original = socket.socket.connect

    def local_connect(sock, address):
        if sock.family in (socket.AF_INET, socket.AF_INET6):
            host = address[0]
            if host != "localhost" and not ipaddress.ip_address(host).is_loopback:
                pytest.fail("Tests require loopback or a fixture transport")
        return original(sock, address)

    monkeypatch.setattr(socket.socket, "connect", local_connect)
    # Never pass an opt-out to child processes or change the operator environment.
    if request.path.stem in LEGACY_FIXTURES or request.node.get_closest_marker("fixture_providers"):
        monkeypatch.setattr(spending, "no_spend", lambda: False)
