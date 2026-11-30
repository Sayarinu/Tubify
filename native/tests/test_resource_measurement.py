import os
import subprocess
import sys
import time

import pytest

from measure_resources import sample, summarize


@pytest.mark.skipif(sys.platform != "linux", reason="Linux /proc resource measurements")
def test_resource_counter_includes_live_helpers_and_their_reaped_cpu():
    before = sample(os.getpid())
    process = subprocess.Popen([sys.executable, "-c", "import time; data=bytearray(16*1024*1024); end=time.monotonic()+.2\nwhile time.monotonic()<end: pass\ntime.sleep(.3)"])
    try:
        time.sleep(.15)
        during = sample(os.getpid())
        process.wait(timeout=5)
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()
    after = sample(os.getpid())
    assert during["processes"] > before["processes"]
    assert during["pss_mib"] > before["pss_mib"]
    assert after["cpu_ticks"] >= during["cpu_ticks"] >= before["cpu_ticks"]
    roles = {row["role"] for row in during["breakdown"]}
    assert "app" in roles and any(role.startswith("helper1:") for role in roles)
    assert abs(sum(row["pss_mib"] for row in during["breakdown"]) - during["pss_mib"]) < 0.01 * len(during["breakdown"])
    report = summarize([{**before, "seconds": 0}, {**during, "seconds": .5}, {**after, "seconds": 1}], os.sysconf("SC_CLK_TCK"))
    assert report["steady_cpu_one_core_percent"] > 0
    assert report["steady_breakdown"]["app"]["count"] == 1
    assert set(report["steady_median_pss_mib_by_role"]) == {row["role"] for sample in (before, during, after) for row in sample["breakdown"]}
