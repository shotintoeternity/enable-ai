"""The probe must never raise, whatever it is run on.

First boot happens where nobody can help it. A probe that throws because `nvidia-smi` is
missing turns a supported machine into a brick, so absence has to read as a fact rather than
an error. These tests run against whatever CI happens to be, which is the point.
"""

from __future__ import annotations

import json
import platform

import pytest

from villagewell_detect import PROBE_SCHEMA
from villagewell_detect.cli import main
from villagewell_detect.probe import (
    load,
    probe,
    probe_cpu,
    probe_host_model,
    probe_libraries,
    probe_memory,
)
from villagewell_detect.select import select_backend


def test_probe_runs_on_this_machine_whatever_it_is():
    result = probe()

    assert result["schema"] == PROBE_SCHEMA
    assert result["host"]["os"]
    assert isinstance(result["accelerators"], list)


def test_probe_output_feeds_the_selector():
    """The two halves have to actually fit together on a real machine, not only on fixtures."""
    result = select_backend(probe())
    assert result["backend"] in {"metal", "cuda", "rocm", "vulkan", "cpu"}


def test_missing_tools_are_absence_not_failure(monkeypatch):
    monkeypatch.setattr("shutil.which", lambda _name: None)
    result = probe()

    assert result["accelerators"] == []
    assert result["rocm"]["version"] is None


def test_unreadable_proc_files_degrade_to_zero(monkeypatch):
    def boom(*_args, **_kwargs):
        raise OSError("no /proc here")

    monkeypatch.setattr("builtins.open", boom)

    cpu = probe_cpu()
    memory = probe_memory()

    if platform.system() == "Linux":
        # /proc is the only source of flags on Linux, so losing it means "unknown".
        # It must report an empty list rather than guessing at a plausible set.
        assert cpu["flags"] == []
    assert isinstance(cpu["flags"], list)
    assert memory["total_bytes"] >= 0

    # And the selector still reaches an answer from that, rather than failing to boot.
    probe_result = {"schema": PROBE_SCHEMA, "host": {"os": "linux", "arch": "x86_64"},
                    "cpu": cpu, "memory": memory, "accelerators": [], "libraries": {}}
    assert select_backend(probe_result)["backend"] == "cpu"


def test_host_model_is_the_machine_not_the_hostname(monkeypatch):
    """`host.model` used to be `platform.node()`, and that was two bugs at once.

    It named a machine's hostname `model`, and it put a name someone chose for their own
    computer into a report the CLI exists to have pasted into a public issue. The selector
    then printed it as `device:`, so a Mac reported its hostname where a P40 box reports
    "Tesla P40". When nothing on the machine reports a model, the answer is None — not a
    fallback to whatever identifying string happens to be to hand.
    """
    monkeypatch.setattr("platform.system", lambda: "Linux")
    monkeypatch.setattr("shutil.which", lambda _name: None)

    def no_such_file(*_args, **_kwargs):
        raise OSError("no device tree, no DMI")

    monkeypatch.setattr("builtins.open", no_such_file)

    assert probe_host_model() is None


def test_metal_reports_the_chip_as_the_device():
    """Every other backend names the part it runs on. This one named the machine."""
    from pathlib import Path

    path = Path(__file__).parent / "fixtures" / "dev_mac_metal.json"
    machine = load(path)
    result = select_backend(machine)

    assert result["backend"] == "metal"
    # Read the expectation out of the fixture rather than hard-coding this machine's chip, so
    # recapturing the fixture on a different Mac does not break the rule this is testing.
    assert result["device"] == machine["cpu"]["model"]
    assert result["device"] != machine["host"]["model"]
    # And Metal offloads. Reporting "n/a — CPU inference" here told an operator the GPU was
    # idle when it was doing all the work.
    assert result["model_plan"]["offload"] == "all layers"


def test_probe_is_json_serialisable():
    json.dumps(probe())


def test_libraries_are_all_booleans():
    assert all(isinstance(v, bool) for v in probe_libraries().values())


def test_load_rejects_a_foreign_schema(tmp_path):
    path = tmp_path / "wrong.json"
    path.write_text(json.dumps({"schema": "something/else/2"}))

    with pytest.raises(ValueError, match="expected schema"):
        load(path)


# --- CLI --------------------------------------------------------------------------------------


def test_cli_reports_against_a_fixture(capsys, tmp_path):
    fixture = tmp_path.parent / "fixtures"
    del fixture  # the CLI takes a path; use the packaged one below
    from pathlib import Path

    path = Path(__file__).parent / "fixtures" / "hub_b_p40.json"
    assert main(["--from", str(path), "--json"]) == 0

    payload = json.loads(capsys.readouterr().out)
    assert payload["backend"] == "cuda"


def test_cli_human_output_shows_the_rejections(capsys):
    from pathlib import Path

    path = Path(__file__).parent / "fixtures" / "hub_b_mi50_stock_rocm.json"
    assert main(["--from", str(path)]) == 0

    out = capsys.readouterr().out
    assert "backend: vulkan" in out
    assert "- rocm" in out
    assert "gfx906" in out


def test_cli_probe_only_emits_a_loadable_probe(capsys):
    assert main(["--probe-only"]) == 0
    payload = json.loads(capsys.readouterr().out)

    assert payload["schema"] == PROBE_SCHEMA
    assert select_backend(payload)["backend"]


def test_cli_reports_a_bad_force_as_an_error(capsys):
    from pathlib import Path

    path = Path(__file__).parent / "fixtures" / "hub_a_pi5.json"
    assert main(["--from", str(path), "--backend", "cuda"]) == 2
    assert "cannot force cuda" in capsys.readouterr().err
