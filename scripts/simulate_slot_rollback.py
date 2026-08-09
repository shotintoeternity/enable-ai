"""Simulate the WP1 A/B slot state machine and its rollback decisions.

This is a local, hardware-free proof of the boot flow in ``docs/OS_IMAGE.md``: stage a
candidate slot, decrement its boot attempts before each boot, promote a candidate that passes
its first health check, and return to the previous good slot when the candidate fails to boot
or fails that health check. It is a state-machine transcript, not a boot test. No kernel is
started and no image is written here, and the corrupt-bundle rejection row is proved by
``scripts/validate_update_bundle.py`` and ``scripts/apply_update_bundle_to_image.py`` instead.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


SCHEMA = "enable-ai/os-rollback-simulation/1"
STATE_SCHEMA = "enable-ai/os-slot-state/1"
SLOTS = ("a", "b")
DEFAULT_ATTEMPTS = 2
DEFAULT_BUNDLE_ID = "enable-ai-hub-os-2026.08.09-local-usb-proof"
DEFAULT_VERSION = "2026.08.09-local-proof"
DEFAULT_APPLIED_AT = "2026-08-09T00:00:00Z"

OPERATOR_STATUS = {
    "installed": "installed-waiting-for-reboot",
    "promoted": "promoted",
    "rolled-back": "rolled-back",
}

INVARIANTS = (
    "the hub always keeps at least one slot marked good",
    "a boot attempt is decremented before the kernel starts, not after",
    "a slot that is neither good nor the current boot candidate is never selected",
    "promotion clears boot_candidate and moves active to the promoted slot",
    "rollback marks the candidate bad and leaves the previous good slot active",
)

SCENARIOS = (
    {
        "id": "healthy-update",
        "title": "Healthy update",
        "verification_row": "Healthy update",
        "description": "The candidate slot boots and passes its first health check.",
        "boots": ("pass",),
        "expected_status": "promoted",
        "expected_active": "b",
    },
    {
        "id": "health-failure",
        "title": "Health failure",
        "verification_row": "Health failure",
        "description": (
            "The candidate slot boots but fails its first health check, so userspace marks it "
            "bad and the next boot returns to the previous good slot."
        ),
        "boots": ("fail", "pass"),
        "expected_status": "rolled-back",
        "expected_active": "a",
    },
    {
        "id": "boot-failure",
        "title": "Boot failure",
        "verification_row": "Boot failure",
        "description": (
            "The candidate slot never reaches the health check, so the bootloader attempt "
            "counter reaches zero and the next boot returns to the previous good slot."
        ),
        "boots": ("no-boot", "no-boot", "pass"),
        "expected_status": "rolled-back",
        "expected_active": "a",
    },
)

SCENARIO_IDS = tuple(scenario["id"] for scenario in SCENARIOS)


class SlotStateError(ValueError):
    """The slot state or the transition requested from it is not valid."""


def _copy(state):
    return json.loads(json.dumps(state))


def _scenario(scenario_id):
    for scenario in SCENARIOS:
        if scenario["id"] == scenario_id:
            return scenario
    raise SlotStateError(f"unknown scenario: {scenario_id}")


def _other_slot(slot):
    if slot not in SLOTS:
        raise SlotStateError("slot must be 'a' or 'b'")
    return "b" if slot == "a" else "a"


def initial_state():
    """The slot state a freshly built image carries, as written by the image builder."""
    return {
        "schema": STATE_SCHEMA,
        "active": "a",
        "boot_candidate": None,
        "good": {"a": True, "b": False},
        "attempts_remaining": {"a": 0, "b": 0},
        "last_update": None,
    }


def validate_state(state):
    if not isinstance(state, dict):
        raise SlotStateError("slot state must be a JSON object")
    if state.get("schema") != STATE_SCHEMA:
        raise SlotStateError(f"slot state schema must be {STATE_SCHEMA}")
    if state.get("active") not in SLOTS:
        raise SlotStateError("slot state active must be 'a' or 'b'")
    candidate = state.get("boot_candidate")
    if candidate is not None and candidate not in SLOTS:
        raise SlotStateError("slot state boot_candidate must be null, 'a' or 'b'")
    for field in ("good", "attempts_remaining"):
        values = state.get(field)
        if not isinstance(values, dict) or set(values) != set(SLOTS):
            raise SlotStateError(f"slot state {field} must carry one entry per slot")
    for slot in SLOTS:
        attempts = state["attempts_remaining"][slot]
        if not isinstance(attempts, int) or isinstance(attempts, bool) or attempts < 0:
            raise SlotStateError(f"slot state attempts_remaining for {slot} must be a count")
    if not state["good"][state["active"]]:
        raise SlotStateError(f"active slot {state['active']} is not marked good")
    last_update = state.get("last_update")
    if last_update is not None and not isinstance(last_update, dict):
        raise SlotStateError("slot state last_update must be null or an object")
    return state


def load_state(path):
    document = json.loads(Path(path).read_text(encoding="utf-8"))
    return validate_state(document)


def stage_candidate(
    state,
    target_slot=None,
    bundle_id=DEFAULT_BUNDLE_ID,
    version=DEFAULT_VERSION,
    applied_at=DEFAULT_APPLIED_AT,
    attempts=DEFAULT_ATTEMPTS,
):
    """Record an installed update in the inactive slot, as the USB installer does."""
    validate_state(state)
    active_slot = state["active"]
    if target_slot is None:
        target_slot = _other_slot(active_slot)
    if target_slot == active_slot:
        raise SlotStateError(f"cannot stage a candidate into the active slot {active_slot}")
    if target_slot not in SLOTS:
        raise SlotStateError("slot must be 'a' or 'b'")
    if not isinstance(attempts, int) or isinstance(attempts, bool) or attempts < 1:
        raise SlotStateError("a staged candidate needs at least one boot attempt")
    attempts_remaining = {"a": 0, "b": 0}
    attempts_remaining[target_slot] = attempts
    return {
        "schema": STATE_SCHEMA,
        "active": active_slot,
        "boot_candidate": target_slot,
        "good": {"a": active_slot == "a", "b": active_slot == "b"},
        "attempts_remaining": attempts_remaining,
        "last_update": {
            "bundle_id": bundle_id,
            "version": version,
            "target_slot": target_slot,
            "status": "installed",
            "applied_at": applied_at,
        },
    }


def _mark_candidate_bad(state, candidate):
    state = _copy(state)
    if not any(good for slot, good in state["good"].items() if slot != candidate):
        raise SlotStateError(f"cannot mark slot {candidate} bad with no other good slot")
    state["good"][candidate] = False
    state["attempts_remaining"][candidate] = 0
    state["boot_candidate"] = None
    last_update = state.get("last_update")
    if isinstance(last_update, dict) and last_update.get("target_slot") == candidate:
        last_update["status"] = "rolled-back"
    return validate_state(state)


def boot(state):
    """Select the slot the bootloader would start, and charge it a boot attempt."""
    validate_state(state)
    state = _copy(state)
    events = []
    candidate = state["boot_candidate"]

    if candidate is not None and state["attempts_remaining"][candidate] <= 0:
        fallback = state["active"]
        state = _mark_candidate_bad(state, candidate)
        events.append(
            {
                "step": "exhaust-boot-attempts",
                "status": "rolled-back",
                "slot": candidate,
                "fallback_slot": fallback,
                "detail": f"slot {candidate} used every boot attempt without a health mark",
            }
        )
        candidate = None

    if candidate is not None:
        state["attempts_remaining"][candidate] -= 1
        selected = candidate
        role = "candidate"
    else:
        selected = state["active"]
        role = "active"

    if not state["good"][selected] and state["boot_candidate"] != selected:
        raise SlotStateError(f"slot {selected} is neither good nor the boot candidate")

    events.append(
        {
            "step": "select-slot",
            "status": "selected",
            "slot": selected,
            "role": role,
            "attempts_remaining": dict(state["attempts_remaining"]),
            "detail": f"bootloader starts the {role} slot {selected}",
        }
    )
    return selected, validate_state(state), events


def record_boot_timeout(selected):
    return [
        {
            "step": "boot-timeout",
            "status": "no-health-mark",
            "slot": selected,
            "detail": (
                f"slot {selected} never reached enable-ai-firstboot-health.service"
            ),
        }
    ]


def record_health(state, selected, healthy):
    """Apply the first health-check result for the slot that was just started."""
    validate_state(state)
    state = _copy(state)
    candidate = state["boot_candidate"]

    if healthy:
        state["good"][selected] = True
        if candidate == selected:
            state["active"] = selected
            state["boot_candidate"] = None
            state["attempts_remaining"][selected] = 0
            last_update = state.get("last_update")
            if isinstance(last_update, dict) and last_update.get("target_slot") == selected:
                last_update["status"] = "promoted"
            event = {
                "step": "health-check",
                "status": "promoted",
                "slot": selected,
                "detail": f"health check passed, slot {selected} is now active",
            }
        else:
            event = {
                "step": "health-check",
                "status": "passed",
                "slot": selected,
                "detail": f"health check passed on the previous good slot {selected}",
            }
        return validate_state(state), [event]

    if candidate != selected:
        raise SlotStateError(
            f"health check failed on active slot {selected} with no candidate to roll back from"
        )
    fallback = state["active"]
    state = _mark_candidate_bad(state, selected)
    event = {
        "step": "health-check",
        "status": "rolled-back",
        "slot": selected,
        "fallback_slot": fallback,
        "detail": f"health check failed, slot {selected} marked bad and {fallback} kept active",
    }
    return state, [event]


def operator_status(state):
    last_update = state.get("last_update")
    if not isinstance(last_update, dict):
        return "no-update-staged"
    return OPERATOR_STATUS.get(last_update.get("status"), last_update.get("status"))


def simulate(
    scenario_id,
    initial=None,
    target_slot=None,
    bundle_id=DEFAULT_BUNDLE_ID,
    version=DEFAULT_VERSION,
    applied_at=DEFAULT_APPLIED_AT,
    attempts=DEFAULT_ATTEMPTS,
):
    scenario = _scenario(scenario_id)
    state = validate_state(_copy(initial)) if initial is not None else initial_state()
    start_state = _copy(state)

    state = stage_candidate(
        state,
        target_slot=target_slot,
        bundle_id=bundle_id,
        version=version,
        applied_at=applied_at,
        attempts=attempts,
    )
    events = [
        {
            "step": "stage-candidate",
            "status": "installed-waiting-for-reboot",
            "slot": state["boot_candidate"],
            "attempts_remaining": dict(state["attempts_remaining"]),
            "detail": (
                f"update {bundle_id} installed into slot {state['boot_candidate']} "
                f"with {attempts} boot attempts"
            ),
        }
    ]

    for outcome in scenario["boots"]:
        selected, state, boot_events = boot(state)
        events.extend(boot_events)
        if outcome == "no-boot":
            events.extend(record_boot_timeout(selected))
            continue
        state, health_events = record_health(state, selected, outcome == "pass")
        events.extend(health_events)

    status = operator_status(state)
    result = {
        "schema": SCHEMA,
        "simulation": True,
        "scenario": scenario["id"],
        "title": scenario["title"],
        "verification_row": scenario["verification_row"],
        "description": scenario["description"],
        "bundle": {"bundle_id": bundle_id, "version": version, "applied_at": applied_at},
        "boot_outcomes": list(scenario["boots"]),
        "initial_state": start_state,
        "final_state": state,
        "final_status": status,
        "active_slot": state["active"],
        "good_slots": [slot for slot in SLOTS if state["good"][slot]],
        "events": events,
        "invariants_enforced": list(INVARIANTS),
    }
    if status != scenario["expected_status"] or state["active"] != scenario["expected_active"]:
        raise SlotStateError(
            f"scenario {scenario['id']} ended {status} on slot {state['active']}, expected "
            f"{scenario['expected_status']} on slot {scenario['expected_active']}"
        )
    return result


def simulate_all(**options):
    return [simulate(scenario["id"], **options) for scenario in SCENARIOS]


def markdown(result):
    lines = [
        f"# WP1 A/B rollback simulation: {result['title']}",
        "",
        f"Scenario `{result['scenario']}`, verification row `{result['verification_row']}` in "
        "`docs/OS_IMAGE.md`.",
        "",
        result["description"],
        "",
        "This is a slot state-machine transcript. No kernel was started and no image was written.",
        "",
        "| Step | Slot | Status | Detail |",
        "|---|---|---|---|",
    ]
    for event in result["events"]:
        lines.append(
            "| {step} | {slot} | {status} | {detail} |".format(**event)
        )
    lines.extend(
        [
            "",
            f"Final status: `{result['final_status']}`. Active slot: `{result['active_slot']}`. "
            f"Good slots: {', '.join('`' + slot + '`' for slot in result['good_slots'])}.",
        ]
    )
    return "\n".join(lines)


def markdown_all(results):
    return "\n\n".join(markdown(result) for result in results)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "scenario",
        nargs="?",
        default="all",
        choices=("all",) + SCENARIO_IDS,
        help="which rollback case to simulate",
    )
    parser.add_argument("--initial-state", help="start from a saved slot-state.json instead")
    parser.add_argument("--target-slot", choices=SLOTS, help="slot to stage the update into")
    parser.add_argument("--bundle-id", help="bundle id recorded in last_update")
    parser.add_argument("--version", help="bundle version recorded in last_update")
    parser.add_argument("--applied-at", help="fixed install timestamp for reproducible output")
    parser.add_argument("--attempts", type=int, help="boot attempts granted to the candidate")
    parser.add_argument("--output", help="write the simulation transcript as JSON")
    parser.add_argument("--json", action="store_true", help="emit the transcript as JSON")
    args = parser.parse_args(argv)

    options = {
        key: value
        for key, value in vars(args).items()
        if value is not None and key not in ("scenario", "json", "output", "initial_state")
    }

    try:
        if args.initial_state:
            options["initial"] = load_state(args.initial_state)
        if args.scenario == "all":
            result = simulate_all(**options)
            rendered = markdown_all(result)
        else:
            result = simulate(args.scenario, **options)
            rendered = markdown(result)
    except (SlotStateError, OSError, json.JSONDecodeError) as exc:
        print(f"slot rollback simulation failed: {exc}", file=sys.stderr)
        return 1

    if args.output:
        output = Path(args.output)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    if args.json:
        json.dump(result, sys.stdout, indent=2, sort_keys=True)
        sys.stdout.write("\n")
    else:
        print(rendered)
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
