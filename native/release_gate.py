"""Refuse a native release until the measured Linux performance gate passes."""

import json
import math
from pathlib import Path
import sys

LIMITS = {"scroll_p95_frame_ms": 16.7, "local_input_p95_ms": 100, "cold_shell_max_ms": 2000, "warm_shell_max_ms": 1000, "local_audio_max_ms": 250, "native_steady_pss_mib": 300, "native_minimized_cpu_percent_one_core": 2, "native_stream_start_p95_ms": 250, "native_skip_p95_ms": 250}
# The current head's targets, read from the "current" section of performance.json. Steady PSS is
# summed over every app process; warmed click-to-audio covers the Next song and hovered songs.
# The project owner approved 325 MiB for steady PSS on 2026-11-30, in place of the 250 MiB goal.
TARGETS = {"steady_pss_mib": 325, "warmed_click_audio_p95_ms": 100}
# Targets that block a release. A target joins this set in the change whose committed measurements
# meets it; until then the gate reports it as not yet enforced.
ENFORCED = {"steady_pss_mib", "warmed_click_audio_p95_ms"}
# Reported for every release, never gated: a cold click waits for stream extraction.
REPORTED = ("cold_click_audio_p95_ms",)


def _number(values, name, section):
    result = values.get(name)
    if type(result) not in (int, float) or not math.isfinite(result) or result < 0:
        raise ValueError("Missing or invalid " + section + " measurement: " + name)
    return result


def verify(report):
    """Raise ValueError when the release must wait; otherwise return lines describing the targets."""
    if report.get("ticket") != "LUNE-349" or report.get("matched_comparison") is not True or report.get("soak_stable") is not True:
        raise ValueError("Matched benchmarks and the stable soak must be complete.")
    values = report.get("measurements", {})
    for name, limit in LIMITS.items():
        if _number(values, name, "performance") > limit:
            raise ValueError("Performance target missed: " + name)
    if _number(values, "mixed_use_soak_seconds", "performance") < 1800:
        raise ValueError("The mixed-use soak is shorter than 30 minutes.")
    current = report.get("current")
    if not isinstance(current, dict) or not isinstance(current.get("measurements"), dict):
        raise ValueError("The current head's memory and click-to-audio measurements are missing.")
    lines = []
    for name, target in TARGETS.items():
        value = _number(current["measurements"], name, "current")
        if name in ENFORCED and value > target:
            raise ValueError("Performance target missed: " + name)
        state = "enforced" if name in ENFORCED else ("met, not yet enforced" if value <= target else "not yet met or enforced")
        lines.append(f"{name}: {value} (target {target}, {state})")
    for name in REPORTED:
        lines.append(f"{name}: {_number(current['measurements'], name, 'current')} (reported, not gated)")
    return lines


def main():
    try:
        path = Path(sys.argv[1]) if len(sys.argv) == 2 else Path(__file__).parent / "performance.json"
        lines = verify(json.loads(path.read_text()))
    except (OSError, ValueError, TypeError, AttributeError) as error:
        print("Native release gate is incomplete: " + str(error), file=sys.stderr)
        return 1
    for line in lines:
        print(line)
    print("Native Linux performance release gate passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
