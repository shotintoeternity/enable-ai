from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLAN = ROOT / "docs/OS_IMAGE.md"
TASKS = ROOT / "TASKS.md"


def test_os_image_plan_records_ab_rollback_design():
    plan = PLAN.read_text(encoding="utf-8")

    assert "Status as of 10 August 2026: implementation plan, first ARM64 image artifact" in plan
    assert "signed USB update apply proof" in plan
    assert "| `root_a`" in plan
    assert "| `root_b`" in plan
    assert "boot_candidate" in plan
    assert "attempts_remaining" in plan
    assert "previous good slot" in plan
    assert "enable-ai-firstboot-health.service" in plan
    assert "rolls back" in plan


def test_os_image_plan_keeps_usb_update_as_first_class_channel():
    plan = PLAN.read_text(encoding="utf-8")

    assert "USB delivery is a supported channel" in plan
    assert "enable-ai-update/" in plan
    assert "enable-ai-update --from-usb" in plan
    assert "signature" in plan.lower()
    assert "root.img" in plan


def test_wp1_plan_task_is_marked_done_with_artifact_link():
    tasks = TASKS.read_text(encoding="utf-8")

    assert "- [x] WP1: Minimal Debian image plan with A/B rollback design" in tasks
    assert "docs/OS_IMAGE.md" in tasks
