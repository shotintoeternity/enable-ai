"""Choose a llama.cpp backend from a probe result, and say why.

The output records every backend considered and the reason it was accepted or rejected, not
just the winner. A hub that picks the wrong backend in the field is debugged by someone with
a bad link and no shell access to us, so the reasoning has to travel with the answer.

Nothing in here touches hardware. Input is a probe dict; output is a selection dict.
"""

from __future__ import annotations

from . import SELECTION_SCHEMA

GIB = 1024**3

#: Minimum CUDA compute capability llama.cpp's CUDA backend builds for.
MIN_CUDA_COMPUTE = (5, 0)

#: AMD GPU targets AMD still ships ROCm binaries for. gfx906 (Vega 20 — Radeon VII, Instinct
#: MI50/MI60) is deliberately absent: ROCm 5.7 was its last fully supported release, 6.x moved
#: it to maintenance, and 6.4 dropped it. It can still be used, but only against a ROCm built
#: for it, so we require the probe to have seen gfx906 in the installed runtime's target list
#: rather than assuming. This matters commercially: the MI50 is one of the cheapest routes to
#: 16 GB of VRAM on the second-hand market, which is exactly why the project targets it.
ROCM_SHIPPED_TARGETS = frozenset(
    {
        "gfx908",
        "gfx90a",
        "gfx942",
        "gfx1030",
        "gfx1100",
        "gfx1101",
        "gfx1102",
        "gfx1200",
        "gfx1201",
    }
)

#: Nominal on-disk size of each model at Q4_K_M, plus what to reserve on top for the KV cache,
#: compute buffers and context at the default context length.
#:
#: The reserve is per tier rather than flat. A flat figure large enough for an 8B model prices
#: the smallest tier off the smallest machines, which inverts the point of having a smallest
#: tier: a 4 GB donated laptop is exactly where a 1.7B model earns its place.
#:
#: These are published quant sizes and estimated overheads, not measurements. They decide
#: which tier is *offered*, so an error here shows up as a hub that swaps to disk rather than
#: one that misreports a benchmark. WP2 replaces them with measured peak memory from the
#: benchmark harness — see docs/ROADMAP.md.
#: `active_b` is what one token reads, in billions of parameters, and is what sets speed on a
#: CPU: a mixture of experts reads only the experts it routes to. Gemma 4 26B-A4B was chosen
#: on 23 December 2026 after a comparison on the build machine (TASKS.md, item 2): right where
#: Qwen3 4B invented facts, and faster on the same four cores. Its size is the measured file
#: (14.6 GB, Q4_0 from ggml-org), not an estimate.
MODEL_TIERS = (
    {
        "id": "gemma-4-26b-a4b-it-q4_0",
        "params": "26B-A4B",
        "active_b": 3.8,
        "weights_bytes": 14618145824,
        "reserve_bytes": int(1.5 * GIB),
    },
    {
        "id": "qwen3-8b-q4_k_m",
        "params": "8B",
        "active_b": 8.0,
        "weights_bytes": int(5.0 * GIB),
        "reserve_bytes": int(1.5 * GIB),
    },
    {
        "id": "qwen3-4b-q4_k_m",
        "params": "4B",
        "active_b": 4.0,
        "weights_bytes": int(2.6 * GIB),
        "reserve_bytes": int(1.0 * GIB),
    },
    {
        "id": "qwen3-1.7b-q4_k_m",
        "params": "1.7B",
        "active_b": 1.7,
        "weights_bytes": int(1.2 * GIB),
        "reserve_bytes": int(0.6 * GIB),
    },
)

#: Headroom multiplier on reported VRAM. Reported total is never all usable — the display
#: driver, the compositor if there is one, and fragmentation all take a cut.
VRAM_USABLE_FRACTION = 0.90

#: On a CPU-only hub the model shares system RAM with everything else on the box.
SYSTEM_RAM_USABLE_FRACTION = 0.60

#: Largest tier offered for CPU inference, regardless of how much RAM is free.
#:
#: On CPU the binding constraint is throughput, not memory. A 16 GB RK3588 has room for an 8B
#: model and would generate at a speed nobody would sit through, so fitting is the wrong test.
#: This cap matches HARDWARE.md's Hub A design target of a 4B model at Q4. It is a judgement
#: made from the memory-bandwidth arithmetic, not from a measurement, and the benchmark harness
#: is what should either confirm it or move it.
CPU_MAX_PARAMS = "4B"

#: The same ceiling as a number, compared with what a token reads rather than with the model's
#: total size, so that a mixture of experts no slower than a 4B is not refused for being big.
CPU_MAX_ACTIVE_B = 4.0

#: x86 CPU features that make CPU inference tolerable rather than painful.
FAST_X86_FLAGS = ("avx512f", "avx2")

#: Arm equivalents. dotprod and i8mm are what make Q4 matmul fast on aarch64.
FAST_ARM_FLAGS = ("i8mm", "asimddp", "dotprod")


class Rejected(Exception):
    """A backend was considered and ruled out. Carries the reason for the report."""


def _accelerators(probe, vendor):
    return [a for a in probe.get("accelerators", []) if a.get("vendor") == vendor]


def _parse_compute_capability(value):
    if not value:
        return None
    try:
        major, _, minor = str(value).partition(".")
        return (int(major), int(minor or 0))
    except ValueError:
        return None


# --- candidate backends -------------------------------------------------------------------
#
# Each returns a dict describing an eligible backend, or raises Rejected with the reason.
# Order of evaluation is the preference order and is asserted in the tests.


def _consider_metal(probe):
    host = probe.get("host", {})
    if host.get("os") != "darwin":
        raise Rejected("not macOS")
    if host.get("arch") != "arm64":
        raise Rejected("macOS on Intel — no unified memory, Metal backend not worth it")

    memory = probe.get("memory", {})
    total = memory.get("total_bytes", 0)
    # The SoC is the device here, so name the chip. Every other backend reports the part it
    # will run on; this one reported the machine, which was the odd one out.
    device = probe.get("cpu", {}).get("model") or host.get("model") or "Apple silicon"
    return {
        "backend": "metal",
        "device": device,
        "memory_bytes": total,
        "note": (
            "Apple silicon shares memory between CPU and GPU, so the model budget is system "
            "RAM. This is a development control, not a deployment tier — no hub ships on a Mac."
        ),
    }


def _consider_cuda(probe):
    gpus = _accelerators(probe, "nvidia")
    if not gpus:
        raise Rejected("no NVIDIA device present")
    if not probe.get("libraries", {}).get("libcuda"):
        raise Rejected("NVIDIA device present but no CUDA driver library found")

    usable = []
    for gpu in gpus:
        capability = _parse_compute_capability(gpu.get("cuda_compute_capability"))
        if capability is None:
            raise Rejected(
                f"{gpu.get('name', 'device')} reported no compute capability — cannot confirm "
                "the CUDA backend supports it"
            )
        if capability < MIN_CUDA_COMPUTE:
            continue
        usable.append((gpu, capability))

    if not usable:
        raise Rejected(
            "every NVIDIA device is below compute capability "
            f"{MIN_CUDA_COMPUTE[0]}.{MIN_CUDA_COMPUTE[1]}, which the CUDA backend does not build for"
        )

    gpu, capability = max(usable, key=lambda item: item[0].get("vram_bytes", 0))
    result = {
        "backend": "cuda",
        "device": gpu.get("name", "NVIDIA device"),
        "memory_bytes": gpu.get("vram_bytes", 0),
        "device_index": gpu.get("index", 0),
    }
    if capability < (7, 0):
        result["note"] = (
            f"{gpu.get('name', 'This device')} is compute {capability[0]}.{capability[1]} — "
            "pre-Volta, so it has no tensor cores and its half-precision throughput is poor. "
            "Fine for Q4 integer work, which is what we run, but do not expect FP16 numbers "
            "from a card of this generation."
        )
    return result


def _consider_rocm(probe):
    gpus = _accelerators(probe, "amd")
    if not gpus:
        raise Rejected("no AMD device present")

    rocm = probe.get("rocm") or {}
    if not rocm.get("version"):
        raise Rejected("AMD device present but no ROCm runtime installed")

    built_for = set(rocm.get("targets") or [])
    supported, unsupported = [], []
    for gpu in gpus:
        gfx = gpu.get("gfx_target")
        if gfx and (gfx in built_for or gfx in ROCM_SHIPPED_TARGETS):
            supported.append(gpu)
        else:
            unsupported.append(gpu)

    if not supported:
        names = ", ".join(
            f"{g.get('name', 'device')} ({g.get('gfx_target', 'unknown target')})"
            for g in unsupported
        )
        raise Rejected(
            f"ROCm {rocm['version']} is installed but was not built for {names}. AMD stopped "
            "shipping gfx906 binaries after ROCm 5.7 and removed it in 6.4. Vulkan runs this "
            "card today; building ROCm for gfx906 would likely be faster, and that is a "
            "measurement WP2 owes rather than an assumption"
        )

    gpu = max(supported, key=lambda g: g.get("vram_bytes", 0))
    return {
        "backend": "rocm",
        "device": gpu.get("name", "AMD device"),
        "memory_bytes": gpu.get("vram_bytes", 0),
        "device_index": gpu.get("index", 0),
        "note": (
            f"ROCm {rocm['version']} reports a build for {gpu.get('gfx_target')}."
            + (
                " This target is not in AMD's shipped set, so this is a locally or "
                "community-built ROCm. Record which, because it is not reproducible from "
                "AMD's packages alone."
                if gpu.get("gfx_target") not in ROCM_SHIPPED_TARGETS
                else ""
            )
        ).strip(),
    }


def _consider_vulkan(probe):
    if not probe.get("libraries", {}).get("libvulkan"):
        raise Rejected("no Vulkan loader found")

    gpus = [a for a in probe.get("accelerators", []) if a.get("vulkan")]
    if not gpus:
        raise Rejected("Vulkan loader present but no device exposes a Vulkan driver")

    gpu = max(gpus, key=lambda g: g.get("vram_bytes", 0))
    result = {
        "backend": "vulkan",
        "device": gpu.get("name", "Vulkan device"),
        "memory_bytes": gpu.get("vram_bytes", 0),
        "device_index": gpu.get("index", 0),
    }
    if gpu.get("vendor") == "arm" or "mali" in str(gpu.get("name", "")).lower():
        result["unvalidated"] = True
        result["note"] = (
            "Mali via Panfrost/PanVK. The Vulkan backend enumerates the device, but this "
            "combination is not something the project has measured, and shared-memory Arm GPUs "
            "have historically been slower than the CPU on this workload. Not selected by "
            "default — pass --backend vulkan to try it, and file the number either way."
        )
    return result


def _consider_cpu(probe):
    cpu = probe.get("cpu", {})
    flags = {f.lower() for f in cpu.get("flags", [])}
    arch = probe.get("host", {}).get("arch", "")

    fast = FAST_ARM_FLAGS if arch in ("aarch64", "arm64") else FAST_X86_FLAGS
    present = [f for f in fast if f in flags]

    result = {
        "backend": "cpu",
        "device": cpu.get("model", "CPU"),
        "memory_bytes": probe.get("memory", {}).get("total_bytes", 0),
        "threads": cpu.get("cores") or None,
    }
    if not present:
        result["note"] = (
            f"No {' or '.join(fast)} on this CPU. llama.cpp will run, and it will be slow "
            "enough that a turn-based tutoring session is not realistic. Treat this machine as "
            "a client, not a hub."
        )
    else:
        result["note"] = f"Using {', '.join(present)}."
    return result


CANDIDATES = (
    ("metal", _consider_metal),
    ("cuda", _consider_cuda),
    ("rocm", _consider_rocm),
    ("vulkan", _consider_vulkan),
    ("cpu", _consider_cpu),
)


def _plan_model(chosen):
    """Largest model tier that fits the chosen device, with the arithmetic shown."""
    if chosen["backend"] in ("cuda", "rocm", "vulkan"):
        budget = int(chosen.get("memory_bytes", 0) * VRAM_USABLE_FRACTION)
        pool = "vram"
        offload = "all layers"
    else:
        budget = int(chosen.get("memory_bytes", 0) * SYSTEM_RAM_USABLE_FRACTION)
        pool = "system_ram"
        # Metal draws from the same pool as the CPU but it is still a GPU backend, and
        # llama.cpp still needs the layers put on it. Reporting "n/a — CPU inference" here,
        # which is what this branch used to say for both, told an operator on a Mac that the
        # GPU was not in use when it was.
        offload = "all layers" if chosen["backend"] == "metal" else "n/a — CPU inference"

    tiers = MODEL_TIERS
    capped = None
    if chosen["backend"] == "cpu":
        tiers = tuple(t for t in MODEL_TIERS if t["active_b"] <= CPU_MAX_ACTIVE_B)
        too_slow = [t for t in MODEL_TIERS if t["active_b"] > CPU_MAX_ACTIVE_B]
        fits = lambda t: t["weights_bytes"] + t["reserve_bytes"] <= budget  # noqa: E731
        best_allowed = next((t for t in tiers if fits(t)), None)
        slow_fit = next((t for t in too_slow if fits(t)), None)
        if slow_fit and (best_allowed is None or MODEL_TIERS.index(slow_fit) < MODEL_TIERS.index(best_allowed)):
            capped = (
                f"This machine has the memory for {slow_fit['params']}, but CPU inference "
                f"is bandwidth-bound rather than memory-bound and it would generate too slowly "
                f"to hold a conversation. Capped at {CPU_MAX_PARAMS} read per token."
            )

    for tier in tiers:
        if tier["weights_bytes"] + tier["reserve_bytes"] <= budget:
            required = tier["weights_bytes"] + tier["reserve_bytes"]
            plan = {
                "model": tier["id"],
                "params": tier["params"],
                "fits": "fully",
                "offload": offload,
                "budget_bytes": budget,
                "budget_pool": pool,
                "runtime_required_bytes": required,
                "reserved_bytes": tier["reserve_bytes"],
                "admission": {
                    "min_available_bytes": required,
                    "policy": (
                        "At runtime, check current available memory before loading or admitting "
                        "new work. If it is below this floor, try the next smaller installed "
                        "model tier; if none fits, reject the request before the hub swaps."
                    ),
                },
            }
            if capped:
                plan["capped"] = capped
            return plan

    smallest = MODEL_TIERS[-1]
    required = smallest["weights_bytes"] + smallest["reserve_bytes"]
    return {
        "model": smallest["id"],
        "params": smallest["params"],
        "fits": "partially" if pool == "vram" else "no",
        "offload": (
            "split — not enough VRAM for the smallest tier, so some layers stay on the CPU"
            if pool == "vram"
            else "none — this machine cannot hold the smallest tier alongside the OS"
        ),
        "budget_bytes": budget,
        "budget_pool": pool,
        "runtime_required_bytes": required,
        "reserved_bytes": smallest["reserve_bytes"],
        "admission": {
            "min_available_bytes": required,
            "policy": (
                "At runtime, check current available memory before loading or admitting new "
                "work. This machine is already below the smallest supported floor; reject hub "
                "inference unless an operator installs a smaller local model."
            ),
        },
        "warning": (
            "Even the smallest supported model does not fit in the memory budget. Expect "
            "swapping. This machine is under-specified for a hub."
        ),
    }


def _npu_warnings(probe):
    """Say plainly that a detected NPU is not being used, and why.

    An RK3588 board advertises a 6 TOPS NPU and it is the reason people buy it, so a hub that
    quietly runs on the CPU looks broken. It is not: upstream llama.cpp has no RKNPU backend.
    Rockchip's own RKLLM stack reaches the NPU, but it needs weights converted to .rknn and a
    different runtime, which breaks the one-GGUF-everywhere property the whole distribution
    model rests on. That is a real trade, and the operator should be told it is being made.
    """
    npu = probe.get("npu")
    if not npu:
        return []
    return [
        {
            "code": "npu_present_unused",
            "device": f"{npu.get('vendor', 'unknown')} {npu.get('model', '')}".strip(),
            "detail": (
                "An NPU was detected and is not being used. llama.cpp has no upstream backend "
                "for it; reaching it means converting the model to a vendor format and running "
                "a separate runtime, which costs the single-file distribution model. Inference "
                "runs on the CPU here. Revisit if an upstream backend lands."
            ),
        }
    ]


def select_backend(probe, force=None):
    """Return the selection document for a probe result.

    ``force`` overrides the choice but still records the full reasoning, so an operator's
    override and the reason it was needed both end up in the same artifact.
    """
    considered, chosen = [], None

    for name, fn in CANDIDATES:
        try:
            result = fn(probe)
        except Rejected as exc:
            considered.append({"backend": name, "eligible": False, "reason": str(exc)})
            continue

        entry = {
            "backend": name,
            "eligible": True,
            "device": result.get("device"),
            "reason": result.get("note") or "supported and present",
        }
        if result.get("unvalidated"):
            entry["eligible_but_unvalidated"] = True
        considered.append(entry)

        if chosen is None and not result.get("unvalidated"):
            chosen = result

    if chosen is None:  # pragma: no cover — _consider_cpu never raises
        raise RuntimeError("no backend selected and CPU did not apply")

    warnings = _npu_warnings(probe)

    if force and force != chosen["backend"]:
        forced = next((n for n, _ in CANDIDATES if n == force), None)
        if forced is None:
            raise ValueError(f"unknown backend: {force}")
        entry = next(c for c in considered if c["backend"] == force)
        warnings.append(
            {
                "code": "forced_backend",
                "detail": (
                    f"Operator forced {force}; automatic selection chose {chosen['backend']}. "
                    f"Selector's view of {force}: {entry['reason']}"
                ),
            }
        )
        for name, fn in CANDIDATES:
            if name == force:
                try:
                    chosen = fn(probe)
                except Rejected as exc:
                    raise ValueError(f"cannot force {force}: {exc}") from exc

    return {
        "schema": SELECTION_SCHEMA,
        "backend": chosen["backend"],
        "device": chosen.get("device"),
        "device_index": chosen.get("device_index", 0),
        "threads": chosen.get("threads"),
        "model_plan": _plan_model(chosen),
        "considered": considered,
        "warnings": warnings,
        "forced": bool(force),
    }
