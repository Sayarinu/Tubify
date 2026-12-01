import importlib.util
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location("release_gate", Path(__file__).parents[1] / "release_gate.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def passing_report():
    return {"ticket": "LUNE-349", "matched_comparison": True, "soak_stable": True, "measurements": {"scroll_p95_frame_ms": 16, "local_input_p95_ms": 20, "cold_shell_max_ms": 500, "warm_shell_max_ms": 300, "local_audio_max_ms": 200, "native_steady_pss_mib": 250, "native_minimized_cpu_percent_one_core": 1, "native_stream_start_p95_ms": 200, "native_skip_p95_ms": 200, "mixed_use_soak_seconds": 1800},
            "current": {"measurements": {"steady_pss_mib": 240, "warmed_click_audio_p95_ms": 90, "cold_click_audio_p95_ms": 3000}}}


def test_complete_measurements_pass_and_missing_comparison_cannot_release():
    report = passing_report()
    module.verify(report)
    report["matched_comparison"] = False
    with pytest.raises(ValueError):
        module.verify(report)


@pytest.mark.parametrize("name,value", [("native_steady_pss_mib", 301), ("native_stream_start_p95_ms", None), ("local_audio_max_ms", float("nan")), ("local_input_p95_ms", True), ("mixed_use_soak_seconds", 1799), ("native_skip_p95_ms", 251)])
def test_incomplete_invalid_and_missed_targets_block_release(name, value):
    report = passing_report()
    report["measurements"][name] = value
    with pytest.raises(ValueError):
        module.verify(report)


def test_wrapper_baselines_no_longer_affect_the_gate():
    report = passing_report()
    report["measurements"]["wrapper_steady_pss_mib"] = 1
    report["measurements"]["wrapper_skip_p95_ms"] = None
    module.verify(report)


@pytest.mark.parametrize("name", ["steady_pss_mib", "warmed_click_audio_p95_ms", "cold_click_audio_p95_ms"])
def test_current_measurements_must_be_present_and_valid(name):
    report = passing_report()
    del report["current"]["measurements"][name]
    with pytest.raises(ValueError):
        module.verify(report)
    report["current"]["measurements"][name] = float("inf")
    with pytest.raises(ValueError):
        module.verify(report)


def test_current_targets_block_release_only_once_enforced(monkeypatch):
    report = passing_report()
    report["current"]["measurements"].update(steady_pss_mib=326, warmed_click_audio_p95_ms=101)
    monkeypatch.setattr(module, "ENFORCED", set())
    lines = module.verify(report)
    assert any("steady_pss_mib: 326 (target 325, not yet met or enforced)" == line for line in lines)
    monkeypatch.setattr(module, "ENFORCED", {"steady_pss_mib", "warmed_click_audio_p95_ms"})
    with pytest.raises(ValueError):
        module.verify(report)
    report["current"]["measurements"].update(steady_pss_mib=325, warmed_click_audio_p95_ms=100)
    assert all(line.endswith("enforced)") or "not gated" in line for line in module.verify(report))


def test_cold_clicks_are_reported_but_never_gated():
    report = passing_report()
    report["current"]["measurements"]["cold_click_audio_p95_ms"] = 60000
    assert any("cold_click_audio_p95_ms: 60000 (reported, not gated)" == line for line in module.verify(report))


def test_warmed_click_to_audio_is_enforced():
    report = passing_report()
    report["current"]["measurements"]["warmed_click_audio_p95_ms"] = 101
    with pytest.raises(ValueError):
        module.verify(report)


def test_steady_memory_is_enforced_at_the_approved_limit():
    import json
    report = json.loads((Path(__file__).parents[1] / "performance.json").read_text())
    assert module.TARGETS["steady_pss_mib"] == 325 and "steady_pss_mib" in module.ENFORCED
    assert "steady_pss_mib: " + str(report["current"]["measurements"]["steady_pss_mib"]) + " (target 325, enforced)" in module.verify(report)
    report["current"]["measurements"]["steady_pss_mib"] = 325.01
    with pytest.raises(ValueError, match="steady_pss_mib"):
        module.verify(report)


def test_committed_evidence_passes_the_gate():
    import json
    module.verify(json.loads((Path(__file__).parents[1] / "performance.json").read_text()))
