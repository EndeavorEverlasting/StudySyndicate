#!/usr/bin/env python3
"""Validate the StudySyndicate daily gift reward contract, engine, and doctrine."""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONTRACT = ROOT / "content" / "rewards" / "daily-gift-reward.v1.json"
ENGINE = ROOT / "scripts" / "reward-system.py"
DOC = ROOT / "docs" / "REWARD_SYSTEM.md"
TEST = ROOT / "tests" / "test_reward_system.py"
README = ROOT / "README.md"


def fail(message: str) -> None:
    raise AssertionError(message)


def load_engine():
    spec = importlib.util.spec_from_file_location("reward_system", ENGINE)
    if spec is None or spec.loader is None:
        fail("could not load reward-system engine")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main() -> int:
    for path in (CONTRACT, ENGINE, DOC, TEST):
        if not path.is_file():
            fail(f"missing reward-system surface: {path.relative_to(ROOT)}")

    contract = json.loads(CONTRACT.read_text(encoding="utf-8"))
    engine = load_engine()
    validated = engine.validate_contract(contract)
    gift = validated["exampleGift"]

    if gift["senderId"] != contract["exampleScenario"]["senderId"]:
        fail("example gift sender mismatch")
    if gift["dayKey"] != "2026-12-20":
        fail("example gift sender day key must stay on the sender local day")
    if gift["countsTowardMastery"] is not False:
        fail("gift must never count toward mastery")

    by_recipient = {item["recipientId"]: item for item in gift["recipients"]}
    companion_a = by_recipient["companion-a"]
    companion_b = by_recipient["companion-b"]
    if companion_a["claimableUntil"] != "2026-12-22T00:00:00-05:00":
        fail("same-timezone recipient window must end at the start of the day after next local day")
    if companion_a["claimableForHours"] <= 24:
        fail("late send must still give more than 24 hours of claim window")
    if companion_b["claimableUntil"] != "2026-12-23T00:00:00+09:00":
        fail("recipient window must use the recipient local day")

    late_allowance = engine.sender_status(
        "2026-12-20T23:59:00-05:00", -300, "2026-12-20T23:59:00-05:00"
    )
    if late_allowance["canSend"] is not False:
        fail("same-day second send must be rejected")
    if late_allowance["nextAvailableAt"] != "2026-12-21T00:00:00-05:00":
        fail("next sender allowance must reset at the next local midnight, not after 24 hours")
    after_midnight = engine.sender_status(
        "2026-12-21T00:00:00-05:00", -300, "2026-12-20T23:59:00-05:00"
    )
    if after_midnight["canSend"] is not True:
        fail("sender must be able to send at the next local midnight")

    claimed = engine.claim_gift(gift, "companion-a", "2026-12-21T12:00:00-05:00")
    if claimed["status"] != "claimed":
        fail("companion claim in the next local day must succeed")
    expired = engine.claim_gift(gift, "companion-a", "2026-12-22T00:00:00-05:00")
    if expired["status"] != "expired":
        fail("claim at the exclusive end of the next local day must expire")

    power_up = validated["examplePowerUp"]
    lessons = power_up["lessons"]
    if len(lessons) != 4:
        fail("example power-up scenario must cover all four windows")
    if [item["window"]["windowId"] for item in lessons] != [
        "morning", "afternoon", "evening", "night"
    ]:
        fail("example power-up scenario must use morning, afternoon, evening, and night")
    if [item["appliedMultiplier"] for item in lessons] != [1.0, 1.5, 2.0, 3.0]:
        fail("power-up applied multipliers must follow the deterministic ladder")
    if [item["unlockedBoost"]["multiplier"] for item in lessons] != [1.5, 2.0, 3.0, 3.0]:
        fail("power-up unlocked multipliers must follow the deterministic ladder")
    for item in lessons:
        if item["countsTowardMastery"] is not False or item["randomOddsUsed"] is not False:
            fail("power-ups must never count toward mastery or use random odds")
        if item["unlockedBoost"]["expiresAt"] is not None:
            fail("power-up boosts must never expire")

    for hour, expected in (
        (0, "night"), (4, "night"), (5, "morning"), (10, "morning"),
        (11, "afternoon"), (16, "afternoon"), (17, "evening"),
        (22, "evening"), (23, "night"),
    ):
        stamp = f"2026-12-20T{hour:02d}:30:00-05:00"
        window = engine.window_for(stamp, -300, contract)
        if window["windowId"] != expected:
            fail(f"power-up window mismatch at local hour {hour}")
    before_dawn = engine.window_for("2026-12-20T04:59:00-05:00", -300, contract)
    if before_dawn["nextWindowId"] != "morning" or before_dawn["endsAt"] != "2026-12-20T05:00:00-05:00":
        fail("night window must wrap to the morning window")

    carried_state = lessons[0]["state"]
    next_day = engine.complete_power_up_lesson(
        carried_state, "2026-12-21T12:30:00-05:00", -300, 10, contract
    )
    if next_day["appliedMultiplier"] != 1.5 or next_day["appliedBoost"] is None:
        fail("unused power-up boost must carry to the next qualifying lesson on a later day")
    if next_day["appliedBoost"].get("expiresAt") is not None:
        fail("carried power-up boost must not expire")
    if next_day["awardedXp"] != 15.0:
        fail("carried boost must apply deterministically to awarded xp")

    doc = DOC.read_text(encoding="utf-8")
    for literal in (
        "local calendar day",
        "rolling 24-hour",
        "23:59",
        "claim window",
        "Every window pays.",
        "Four contiguous windows cover all 24 local hours",
        "morning (05:00–11:00)",
        "deterministic",
        "never expires",
        "random odds",
        "never counts toward mastery",
        "python scripts/reward-system.py validate-contract",
    ):
        if literal not in doc:
            fail(f"reward doctrine missing required statement: {literal}")

    if not README.is_file():
        fail("README missing")
    readme = README.read_text(encoding="utf-8")
    if "docs/REWARD_SYSTEM.md" not in readme or "scripts/reward-system.py" not in readme:
        fail("README must link the reward-system authority and engine")

    print(
        "reward system validation PASS: local-day sender reset, full recipient claim day, "
        f"{len(gift['recipients'])} example recipients, all-day deterministic power-ups, "
        "mastery boundary preserved"
    )
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (AssertionError, json.JSONDecodeError, OSError, KeyError, TypeError, ValueError) as exc:
        print(f"reward system validation FAIL: {exc}", file=sys.stderr)
        raise SystemExit(1)
