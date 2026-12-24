"""Admit, downgrade or reject user-visible request modes.

Backend selection is a boot-time hardware decision. This module handles the moving part:
current memory, queue pressure, and the user's Quick / Think / Deep Think choice.
"""

from __future__ import annotations

from villagewell_detect.select import GIB, MODEL_TIERS

from . import REQUEST_ADMISSION_SCHEMA

MODE_ORDER = ("quick", "think", "deep-think")

MODE_PROFILES = {
    "quick": {
        "label": "Quick",
        "max_tokens": 512,
        "enable_thinking": False,
        "queue_cost": 1,
        "max_queued_cost": 12,
        "max_expected_wait_seconds": 60,
        "priority": "normal",
        "extra_headroom_bytes": 0,
    },
    "think": {
        "label": "Think",
        "max_tokens": 1024,
        "enable_thinking": True,
        "queue_cost": 2,
        "max_queued_cost": 8,
        "max_expected_wait_seconds": 120,
        "priority": "deferred",
        "extra_headroom_bytes": 0,
    },
    "deep-think": {
        "label": "Deep Think",
        "max_tokens": 2048,
        "enable_thinking": True,
        "queue_cost": 4,
        "max_queued_cost": 4,
        "max_expected_wait_seconds": 45,
        "priority": "background",
        "extra_headroom_bytes": GIB,
    },
}


def request_settings_for_mode(mode):
    """Return the OpenAI-compatible request settings for a mode."""
    if mode not in MODE_PROFILES:
        raise ValueError(f"unknown mode: {mode}")
    profile = MODE_PROFILES[mode]
    settings = {
        "max_tokens": profile["max_tokens"],
        "queue_cost": profile["queue_cost"],
        "priority": profile["priority"],
    }
    if not profile["enable_thinking"]:
        settings["chat_template_kwargs"] = {"enable_thinking": False}
    return settings


def model_alias(model_id, mode):
    """Map one installed GGUF tier to the public model alias for a request mode."""
    if mode not in MODE_PROFILES:
        raise ValueError(f"unknown mode: {mode}")
    for suffix in ("-q4_k_m", "-q5_k_m", "-q6_k", "-q3_k_m"):
        if model_id.endswith(suffix):
            return f"{model_id[: -len(suffix)]}-{mode}"
    return f"{model_id}-{mode}"


def _candidate_tiers(selection, installed_models):
    selected = selection["model_plan"]["model"]
    selected_index = next(i for i, tier in enumerate(MODEL_TIERS) if tier["id"] == selected)
    allowed = set(installed_models) if installed_models else {t["id"] for t in MODEL_TIERS}
    return [tier for tier in MODEL_TIERS[selected_index:] if tier["id"] in allowed]


def _available_bytes(runtime_state, pool):
    key = f"{pool}_available_bytes"
    if key in runtime_state:
        return int(runtime_state[key])
    if "available_bytes" in runtime_state:
        return int(runtime_state["available_bytes"])
    raise ValueError(f"runtime state must include {key} or available_bytes")


def _mode_candidates(requested_mode):
    if requested_mode not in MODE_PROFILES:
        raise ValueError(f"unknown mode: {requested_mode}")
    start = MODE_ORDER.index(requested_mode)
    return reversed(MODE_ORDER[: start + 1])


def _client_message(status, requested_mode, admitted_mode, model, reason_code):
    requested = MODE_PROFILES[requested_mode]["label"]
    admitted = MODE_PROFILES[admitted_mode]["label"] if admitted_mode else None
    if status == "admitted":
        return f"{requested} is available now on {model}."
    if reason_code == "memory_downgrade":
        return f"{requested} will run on {model}; the larger local model is short on memory."
    if reason_code == "mode_downgrade":
        return f"{requested} is busy right now, so this turn was admitted as {admitted}."
    if reason_code == "memory_reject":
        return "The hub is short on memory for every installed local model. Try again later."
    return "The hub is busy. Quick mode will become available before thinking modes."


def admit_request(selection, requested_mode, runtime_state, installed_models=None):
    """Return a deterministic admission decision for one model request.

    ``selection`` is the JSON document produced by ``select_backend``. ``runtime_state`` is the
    live serving snapshot; the caller supplies current available memory in the selected pool
    plus optional queue pressure fields.
    """
    pool = selection["model_plan"]["budget_pool"]
    available = _available_bytes(runtime_state, pool)
    queued_cost = int(runtime_state.get("queued_cost", 0))
    seconds_per_cost_unit = float(runtime_state.get("seconds_per_cost_unit", 6.0))
    expected_wait = queued_cost * seconds_per_cost_unit

    selected_model = selection["model_plan"]["model"]
    tiers = _candidate_tiers(selection, installed_models)
    if not tiers:
        raise ValueError("no installed model tiers are eligible for this selection")

    considered = []
    for mode in _mode_candidates(requested_mode):
        profile = MODE_PROFILES[mode]
        for tier in tiers:
            runtime_required = tier["weights_bytes"] + tier["reserve_bytes"]
            required = runtime_required + profile["extra_headroom_bytes"]
            queue_total = queued_cost + profile["queue_cost"]
            reasons = []
            if available < required:
                reasons.append(
                    f"needs {required} bytes of {pool}; {available} bytes available"
                )
            if queue_total > profile["max_queued_cost"]:
                reasons.append(
                    f"queue cost would be {queue_total}; limit is {profile['max_queued_cost']}"
                )
            if expected_wait > profile["max_expected_wait_seconds"]:
                reasons.append(
                    f"expected wait is {expected_wait:.1f}s; limit is "
                    f"{profile['max_expected_wait_seconds']}s"
                )

            considered.append(
                {
                    "mode": mode,
                    "model": tier["id"],
                    "required_bytes": required,
                    "eligible": not reasons,
                    "reason": "available" if not reasons else "; ".join(reasons),
                }
            )
            if reasons:
                continue

            status = "admitted"
            reason_code = "ok"
            if mode != requested_mode or tier["id"] != selected_model:
                status = "downgraded"
                reason_code = "mode_downgrade" if mode != requested_mode else "memory_downgrade"
            alias = model_alias(tier["id"], mode)
            settings = request_settings_for_mode(mode)
            return {
                "schema": REQUEST_ADMISSION_SCHEMA,
                "status": status,
                "reason_code": reason_code,
                "requested_mode": requested_mode,
                "admitted_mode": mode,
                "model": tier["id"],
                "model_alias": alias,
                "request_settings": settings,
                "admission": {
                    "pool": pool,
                    "available_bytes": available,
                    "required_bytes": tier["weights_bytes"] + tier["reserve_bytes"],
                    "extra_headroom_bytes": profile["extra_headroom_bytes"],
                    "queued_cost": queued_cost,
                    "queue_cost": profile["queue_cost"],
                    "max_queued_cost": profile["max_queued_cost"],
                    "expected_wait_seconds": expected_wait,
                    "max_expected_wait_seconds": profile["max_expected_wait_seconds"],
                },
                "feedback": _client_message(
                    status, requested_mode, mode, alias, reason_code
                ),
                "considered": considered,
            }

    memory_possible = any(
        c["mode"] == "quick" and "bytes available" not in c["reason"] for c in considered
    )
    reason_code = "queue_reject" if memory_possible else "memory_reject"
    return {
        "schema": REQUEST_ADMISSION_SCHEMA,
        "status": "rejected",
        "reason_code": reason_code,
        "requested_mode": requested_mode,
        "admitted_mode": None,
        "model": None,
        "model_alias": None,
        "request_settings": None,
        "admission": {
            "pool": pool,
            "available_bytes": available,
            "queued_cost": queued_cost,
            "expected_wait_seconds": expected_wait,
        },
        "feedback": _client_message("rejected", requested_mode, None, None, reason_code),
        "considered": considered,
    }
