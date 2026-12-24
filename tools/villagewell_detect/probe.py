"""Look at the machine and write down what is there. No decisions are made here.

Every probe degrades to "absent" rather than raising. A hub's first boot happens where nobody
can help it, so a missing tool has to read as a fact about the machine, not a crash.
"""

from __future__ import annotations

import ctypes.util
import json
import os
import platform
import re
import shutil
import subprocess

from . import PROBE_SCHEMA

GIB = 1024**3


def _run(args, timeout=10):
    """Run a command, returning stdout or None. Never raises."""
    if not shutil.which(args[0]):
        return None
    try:
        proc = subprocess.run(
            args, capture_output=True, text=True, timeout=timeout, check=False
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return proc.stdout if proc.returncode == 0 else None


def probe_cpu():
    info = {"model": platform.processor() or None, "cores": os.cpu_count(), "flags": []}

    if platform.system() == "Linux":
        try:
            with open("/proc/cpuinfo", encoding="utf-8", errors="replace") as fh:
                text = fh.read()
        except OSError:
            return info
        model = re.search(r"^model name\s*:\s*(.+)$", text, re.M) or re.search(
            r"^Model\s*:\s*(.+)$", text, re.M
        )
        if model:
            info["model"] = model.group(1).strip()
        flags = re.search(r"^(?:flags|Features)\s*:\s*(.+)$", text, re.M)
        if flags:
            info["flags"] = sorted(set(flags.group(1).split()))

    elif platform.system() == "Darwin":
        brand = _run(["sysctl", "-n", "machdep.cpu.brand_string"])
        if brand:
            info["model"] = brand.strip()
        # Apple silicon reports no x86 flag set; NEON is architectural on arm64.
        if platform.machine() == "arm64":
            info["flags"] = ["neon", "i8mm", "dotprod"]

    return info


def probe_memory():
    if platform.system() == "Linux":
        try:
            with open("/proc/meminfo", encoding="utf-8") as fh:
                text = fh.read()
        except OSError:
            text = ""
        def _kb(field):
            match = re.search(rf"^{field}:\s+(\d+) kB$", text, re.M)
            return int(match.group(1)) * 1024 if match else 0

        return {"total_bytes": _kb("MemTotal"), "available_bytes": _kb("MemAvailable")}

    if platform.system() == "Darwin":
        total = _run(["sysctl", "-n", "hw.memsize"])
        return {
            "total_bytes": int(total.strip()) if total else 0,
            "available_bytes": 0,  # vm_stat arithmetic is not worth the fragility here
        }

    return {"total_bytes": 0, "available_bytes": 0}


def probe_nvidia():
    out = _run(
        [
            "nvidia-smi",
            "--query-gpu=index,name,memory.total,compute_cap,driver_version",
            "--format=csv,noheader,nounits",
        ]
    )
    if not out:
        return []

    gpus = []
    for line in out.strip().splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < 5:
            continue
        index, name, vram_mib, compute_cap, driver = parts[:5]
        try:
            vram = int(float(vram_mib)) * 1024 * 1024
        except ValueError:
            vram = 0
        gpus.append(
            {
                "vendor": "nvidia",
                "index": int(index) if index.isdigit() else 0,
                "name": name,
                "vram_bytes": vram,
                "cuda_compute_capability": compute_cap,
                "driver": driver,
                "vulkan": True,  # any CUDA-capable card also exposes Vulkan
            }
        )
    return gpus


def probe_amd():
    """Enumerate AMD GPUs and the ROCm build's target list.

    ``rocminfo`` reports the gfx target of each agent; ``--version`` on hipconfig gives the
    installed ROCm version. Both are absent on a machine with no ROCm, which is the common case
    and not an error.
    """
    gpus = []
    out = _run(["rocminfo"], timeout=20)
    if out:
        for block in out.split("Agent ")[1:]:
            if "Device Type:" in block and "GPU" not in block.split("Device Type:")[1][:20]:
                continue
            gfx = re.search(r"gfx\d+[a-z]*", block)
            name = re.search(r"Marketing Name:\s*(.+)", block)
            vram = re.search(r"Size:\s+(\d+)\(0x[0-9a-f]+\) KB", block)
            if not gfx:
                continue
            gpus.append(
                {
                    "vendor": "amd",
                    "index": len(gpus),
                    "name": name.group(1).strip() if name else gfx.group(0),
                    "gfx_target": gfx.group(0),
                    "vram_bytes": int(vram.group(1)) * 1024 if vram else 0,
                    "vulkan": True,
                }
            )
    return gpus


def probe_rocm():
    version = _run(["hipconfig", "--version"]) or _run(["rocminfo", "--version"])
    if not version:
        path = "/opt/rocm/.info/version"
        if os.path.exists(path):
            try:
                with open(path, encoding="utf-8") as fh:
                    version = fh.read()
            except OSError:
                version = None
    if not version:
        return {"version": None, "targets": []}

    targets = []
    offload = _run(["offload-arch"]) or _run(["rocm_agent_enumerator"])
    if offload:
        targets = sorted({t for t in offload.split() if t.startswith("gfx") and t != "gfx000"})

    return {"version": version.strip().splitlines()[0] if version else None, "targets": targets}


def probe_npu():
    """Rockchip NPU presence. Detected so it can be reported as unused, not so it can be used."""
    if os.path.exists("/sys/kernel/debug/rknpu") or os.path.exists("/dev/rknpu"):
        model = None
        try:
            with open("/proc/device-tree/compatible", "rb") as fh:
                compatible = fh.read().decode("ascii", "replace")
            match = re.search(r"rk3\d{3}", compatible)
            model = match.group(0) if match else None
        except OSError:
            pass
        return {"vendor": "rockchip", "model": model, "driver": "rknpu"}
    return None


def probe_host_model():
    """The machine's own model string — "Mac16,6", "Raspberry Pi 5 Model B Rev 1.0".

    Deliberately not the hostname. This field used to hold ``platform.node()``, which put a
    name someone chose for their machine into a report whose whole purpose is to be pasted
    into a public issue, and named it ``model`` while doing it. The backend decision never
    needed it. What a decision does need — and what a second-hand board is identified by — is
    the model, so probe that instead and let the hostname stay on the machine.

    ``None`` when nothing reports one, which is the normal case on a generic x86 box.
    """
    if platform.system() == "Darwin":
        model = _run(["sysctl", "-n", "hw.model"])
        return model.strip() or None if model else None

    if platform.system() == "Linux":
        # Single-board computers describe themselves in the device tree and nowhere else, and
        # they are the machines where the model actually decides something.
        try:
            with open("/proc/device-tree/model", "rb") as fh:
                model = fh.read().decode("ascii", "replace").rstrip("\x00").strip()
            if model:
                return model
        except OSError:
            pass
        parts = []
        for field in ("sys_vendor", "product_name"):
            try:
                with open(f"/sys/devices/virtual/dmi/id/{field}", encoding="utf-8") as fh:
                    value = fh.read().strip()
            except OSError:
                continue
            # DMI on a machine nobody filled in is worse than nothing.
            if value and "To Be Filled" not in value and value != "System manufacturer":
                parts.append(value)
        if parts:
            return " ".join(parts)

    return None


def probe_libraries():
    return {
        "libcuda": bool(ctypes.util.find_library("cuda")),
        "libvulkan": bool(ctypes.util.find_library("vulkan")),
        "librocm": bool(ctypes.util.find_library("amdhip64")),
        "metal": platform.system() == "Darwin" and platform.machine() == "arm64",
    }


def probe():
    """Full probe result, ready to hand to :func:`villagewell_detect.select.select_backend`."""
    accelerators = probe_nvidia() + probe_amd()

    return {
        "schema": PROBE_SCHEMA,
        "host": {
            "os": platform.system().lower(),
            "arch": platform.machine(),
            "kernel": platform.release(),
            "model": probe_host_model(),
        },
        "cpu": probe_cpu(),
        "memory": probe_memory(),
        "accelerators": accelerators,
        "rocm": probe_rocm(),
        "npu": probe_npu(),
        "libraries": probe_libraries(),
    }


def load(path):
    """Load a probe result from a file, so the selector can run against another machine."""
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    if data.get("schema") != PROBE_SCHEMA:
        raise ValueError(f"{path}: expected schema {PROBE_SCHEMA}, got {data.get('schema')!r}")
    return data
