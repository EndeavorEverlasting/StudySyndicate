#!/usr/bin/env python3
"""Deterministic StudySyndicate daily gift reward engine.

The daily allowance resets on the sender's local civil-day boundary. Each
recipient claim window runs through the end of the recipient's next local day
and never depends on the sender's next send time.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
CONTRACT_PATH = ROOT / "content" / "rewards" / "daily-gift-reward.v1.json"


class RewardError(ValueError):
    """Raised for invalid reward input or contract violations."""


def load_contract(path: Path | str = CONTRACT_PATH) -> dict[str, Any]:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def parse_timestamp(value: Any) -> datetime:
    if isinstance(value, datetime):
        if value.tzinfo is None:
            raise RewardError("timestamp must include a UTC offset")
        return value
    if not isinstance(value, str) or not value.strip():
        raise RewardError("timestamp must be a non-empty ISO-8601 string")
    text = value.strip()
    if text.endswith(("Z", "z")):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError as exc:
        raise RewardError(f"invalid ISO-8601 timestamp: {value}") from exc
    if parsed.tzinfo is None:
        raise RewardError(f"timestamp must include a UTC offset: {value}")
    return parsed


def validate_offset(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not -720 <= value <= 840:
        raise RewardError("utc offset minutes must be an integer between -720 and 840")
    return value


def fixed_zone(offset_minutes: int) -> timezone:
    return timezone(timedelta(minutes=validate_offset(offset_minutes)))


def format_timestamp(moment: datetime) -> str:
    return moment.isoformat(timespec="seconds")


def local_date(moment: datetime, offset_minutes: int) -> date:
    return moment.astimezone(fixed_zone(offset_minutes)).date()


def local_midnight(day: date, offset_minutes: int) -> datetime:
    return datetime.combine(day, time(0, 0, 0), tzinfo=fixed_zone(offset_minutes))


def sender_status(
    now_value: Any,
    utc_offset_minutes: Any,
    last_sent_at: Any = None,
) -> dict[str, Any]:
    offset = validate_offset(utc_offset_minutes)
    now = parse_timestamp(now_value)
    day = local_date(now, offset)
    result: dict[str, Any] = {
        "schema": "studysyndicate.reward-system.sender-status.v1",
        "senderUtcOffsetMinutes": offset,
        "dayKey": day.isoformat(),
        "now": format_timestamp(now),
        "canSend": True,
        "nextAvailableAt": format_timestamp(now),
        "lastSendDayKey": None,
        "resetBoundary": "start-of-next-sender-local-day",
    }
    if last_sent_at is None:
        return result
    last = parse_timestamp(last_sent_at)
    if last > now:
        raise RewardError("last-sent timestamp cannot be after now")
    last_day = local_date(last, offset)
    result["lastSendDayKey"] = last_day.isoformat()
    if last_day < day:
        return result
    next_day = last_day + timedelta(days=1)
    result["canSend"] = False
    result["nextAvailableAt"] = format_timestamp(local_midnight(next_day, offset))
    return result


def create_gift(
    sender_id: str,
    sent_at_value: Any,
    sender_utc_offset_minutes: Any,
    recipients: list[dict[str, Any]],
    payload_kind: str = "gif",
    contract: dict[str, Any] | None = None,
) -> dict[str, Any]:
    contract = contract or load_contract()
    entitlement = contract["entitlement"]
    window = contract["claimWindow"]
    if not isinstance(sender_id, str) or not sender_id.strip():
        raise RewardError("sender id must be a non-empty string")
    if payload_kind not in entitlement["payloadKinds"]:
        raise RewardError(f"unknown payload kind: {payload_kind!r}")
    sent_at = parse_timestamp(sent_at_value)
    sender_offset = validate_offset(sender_utc_offset_minutes)
    if not isinstance(recipients, list) or not recipients:
        raise RewardError("at least one recipient is required")
    if len(recipients) > int(entitlement["maxRecipientsPerGift"]):
        raise RewardError("too many recipients for one daily gift")

    sender_day = local_date(sent_at, sender_offset)
    min_hours = float(window["minimumHours"])
    rendered: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in recipients:
        if not isinstance(item, dict) or not item.get("recipientId"):
            raise RewardError("each recipient needs a recipientId")
        recipient_id = item["recipientId"]
        if not isinstance(recipient_id, str) or not recipient_id.strip():
            raise RewardError("recipientId must be a non-empty string")
        if recipient_id in seen:
            raise RewardError(f"duplicate recipient: {recipient_id}")
        seen.add(recipient_id)
        recipient_offset = validate_offset(item.get("utcOffsetMinutes"))
        recipient_day = local_date(sent_at, recipient_offset)
        claimable_until = local_midnight(recipient_day + timedelta(days=2), recipient_offset)
        hours = (claimable_until - sent_at).total_seconds() / 3600.0
        if hours < min_hours:
            raise RewardError(f"claim window below minimum for {recipient_id}")
        rendered.append(
            {
                "recipientId": recipient_id,
                "utcOffsetMinutes": recipient_offset,
                "claimableFrom": format_timestamp(sent_at),
                "claimableUntil": format_timestamp(claimable_until),
                "claimableForHours": round(hours, 2),
                "claimedAt": None,
                "claimWindowDependsOnSenderNextSend": False,
            }
        )

    boundary = contract["rewardBoundary"]
    slug = re.sub(r"[^a-z0-9]+", "-", sender_id.strip().lower()).strip("-")
    return {
        "schema": "studysyndicate.reward-system.gift.v1",
        "giftId": f"gift-{slug}-{sender_day.isoformat().replace('-', '')}",
        "senderId": sender_id,
        "senderUtcOffsetMinutes": sender_offset,
        "dayKey": sender_day.isoformat(),
        "sentAt": format_timestamp(sent_at),
        "payloadKind": payload_kind,
        "recipients": rendered,
        "countsTowardMastery": bool(boundary["countsTowardMastery"]),
        "mayReplaceLearningEvidence": bool(boundary["mayReplaceLearningEvidence"]),
        "claimWindowDependsOnSenderNextSend": False,
    }


def claim_gift(
    gift: dict[str, Any],
    recipient_id: str,
    claimed_at_value: Any,
    contract: dict[str, Any] | None = None,
) -> dict[str, Any]:
    contract = contract or load_contract()
    if not isinstance(gift, dict) or gift.get("schema") != "studysyndicate.reward-system.gift.v1":
        raise RewardError("gift must be a study-syndicate daily gift object")
    boundary = contract["rewardBoundary"]
    recipient = next(
        (item for item in gift.get("recipients", []) if item.get("recipientId") == recipient_id),
        None,
    )
    base: dict[str, Any] = {
        "schema": "studysyndicate.reward-system.claim.v1",
        "giftId": gift.get("giftId"),
        "recipientId": recipient_id,
        "claimableUntil": None,
        "countsTowardMastery": bool(boundary["countsTowardMastery"]),
        "mayReplaceLearningEvidence": bool(boundary["mayReplaceLearningEvidence"]),
    }
    if recipient is None:
        return {**base, "status": "not-a-recipient", "message": "This recipient is not on the gift."}

    sent_at = parse_timestamp(gift["sentAt"])
    claimable_until = parse_timestamp(recipient["claimableUntil"])
    now = parse_timestamp(claimed_at_value)
    base["claimableUntil"] = recipient["claimableUntil"]
    base["claimableForHours"] = recipient.get("claimableForHours")
    if recipient.get("claimedAt"):
        return {
            **base,
            "status": "already-claimed",
            "claimedAt": recipient["claimedAt"],
            "message": "This gift was already claimed; claims are idempotent and never charged twice.",
        }
    if now < sent_at:
        return {
            **base,
            "status": "not-yet-sent",
            "message": "The gift has not been sent yet.",
        }
    if now >= claimable_until:
        return {
            **base,
            "status": "expired",
            "message": (
                "The claim window ended at the exclusive start of the following recipient local day: "
                f"{recipient['claimableUntil']}."
            ),
        }
    return {
        **base,
        "status": "claimed",
        "claimedAt": format_timestamp(now),
        "message": "Gift claimed inside the full recipient claim window.",
    }


def _power_ups(contract: dict[str, Any]) -> dict[str, Any]:
    power_ups = contract.get("powerUps")
    if not isinstance(power_ups, dict):
        raise RewardError("reward contract must define powerUps")
    return power_ups


def _window_defs(contract: dict[str, Any]) -> list[dict[str, Any]]:
    windows = _power_ups(contract).get("windows")
    if not isinstance(windows, list) or len(windows) < 2:
        raise RewardError("power-up contract needs at least two windows")
    return windows


def _window_bounds(
    day: date, start_hour: int, end_hour: int, offset_minutes: int
) -> tuple[datetime, datetime]:
    zone = fixed_zone(offset_minutes)
    start = datetime.combine(day, time(start_hour, 0), tzinfo=zone)
    end_day = day + timedelta(days=1) if end_hour <= start_hour else day
    end = datetime.combine(end_day, time(end_hour, 0), tzinfo=zone)
    return start, end


def window_for(
    now_value: Any,
    utc_offset_minutes: Any,
    contract: dict[str, Any] | None = None,
) -> dict[str, Any]:
    contract = contract or load_contract()
    offset = validate_offset(utc_offset_minutes)
    now = parse_timestamp(now_value)
    local = now.astimezone(fixed_zone(offset))
    windows = _window_defs(contract)
    count = len(windows)
    for index, item in enumerate(windows):
        start_hour = int(item["startHour"])
        end_hour = int(item["endHour"])
        start_day = local.date()
        if end_hour <= start_hour and local.hour < end_hour:
            start_day = start_day - timedelta(days=1)
        start, end = _window_bounds(start_day, start_hour, end_hour, offset)
        if start <= local < end:
            return {
                "schema": "studysyndicate.reward-system.power-up-window.v1",
                "learnerDayKey": local.date().isoformat(),
                "windowId": item["id"],
                "startsAt": format_timestamp(start),
                "endsAt": format_timestamp(end),
                "nextWindowId": windows[(index + 1) % count]["id"],
                "nextWindowStartsAt": format_timestamp(end),
            }
    raise RewardError("power-up windows do not cover this local time")


def multiplier_for(distinct_windows: int, contract: dict[str, Any] | None = None) -> float:
    contract = contract or load_contract()
    bonus = _power_ups(contract).get("bonus") or {}
    tiers = bonus.get("tiers") or []
    multiplier = None
    for tier in sorted(tiers, key=lambda item: int(item["minDistinctWindowsToday"])):
        if int(distinct_windows) >= int(tier["minDistinctWindowsToday"]):
            multiplier = float(tier["multiplier"])
    if multiplier is None:
        raise RewardError("no power-up tier matches this activity")
    return multiplier


def normalize_power_up_state(
    state: dict[str, Any] | None, contract: dict[str, Any] | None = None
) -> dict[str, Any]:
    contract = contract or load_contract()
    empty: dict[str, Any] = {
        "schema": "studysyndicate.reward-system.power-up-state.v1",
        "learnerId": None,
        "dayKey": None,
        "completedWindows": [],
        "pendingBoost": None,
        "completedLessons": 0,
        "totalBonusXp": 0.0,
    }
    if state is None:
        return empty
    if not isinstance(state, dict) or state.get("schema") != empty["schema"]:
        raise RewardError("power-up state must use the power-up state schema")
    window_ids = [item["id"] for item in _window_defs(contract)]
    completed = state.get("completedWindows", [])
    if not isinstance(completed, list) or any(item not in window_ids for item in completed):
        raise RewardError("power-up state has an unknown completed window")
    day_key = state.get("dayKey")
    if day_key is not None and not isinstance(day_key, str):
        raise RewardError("power-up state dayKey must be a string or null")
    pending = state.get("pendingBoost")
    if pending is not None:
        value = pending.get("multiplier") if isinstance(pending, dict) else None
        if isinstance(value, bool) or not isinstance(value, (int, float)) or float(value) <= 1.0:
            raise RewardError("pending boost needs a numeric multiplier above 1")
    return {
        "schema": empty["schema"],
        "learnerId": state.get("learnerId"),
        "dayKey": day_key,
        "completedWindows": list(completed),
        "pendingBoost": dict(pending) if isinstance(pending, dict) else None,
        "completedLessons": int(state.get("completedLessons", 0)),
        "totalBonusXp": float(state.get("totalBonusXp", 0.0)),
    }


def power_up_status(
    now_value: Any,
    utc_offset_minutes: Any,
    state: dict[str, Any] | None = None,
    contract: dict[str, Any] | None = None,
) -> dict[str, Any]:
    contract = contract or load_contract()
    normalized = normalize_power_up_state(state, contract)
    current = window_for(now_value, utc_offset_minutes, contract)
    day_key = current["learnerDayKey"]
    completed = list(normalized["completedWindows"]) if normalized["dayKey"] == day_key else []
    preview = list(completed)
    if current["windowId"] not in preview:
        preview.append(current["windowId"])
    order = [item["id"] for item in _window_defs(contract)]
    preview = [item for item in order if item in preview]
    pending = normalized["pendingBoost"]
    return {
        "schema": "studysyndicate.reward-system.power-up-status.v1",
        "learnerId": normalized["learnerId"],
        "now": format_timestamp(parse_timestamp(now_value)),
        "utcOffsetMinutes": validate_offset(utc_offset_minutes),
        "dayKey": day_key,
        "currentWindow": current,
        "completedWindowsToday": completed,
        "distinctWindowsToday": len(completed),
        "pendingBoost": pending,
        "boostAppliedToNextLesson": float(pending["multiplier"]) if pending else 1.0,
        "nextLessonWouldUnlockMultiplier": multiplier_for(len(preview), contract),
        "everyWindowRewarded": True,
        "randomOddsUsed": False,
        "stacking": False,
        "unusedBoostExpires": False,
        "countsTowardMastery": False,
        "mayReplaceLearningEvidence": False,
    }


def complete_power_up_lesson(
    state: dict[str, Any] | None,
    completed_at_value: Any,
    utc_offset_minutes: Any,
    base_xp: float | None = None,
    contract: dict[str, Any] | None = None,
) -> dict[str, Any]:
    contract = contract or load_contract()
    power_ups = _power_ups(contract)
    bonus = power_ups.get("bonus") or {}
    normalized = normalize_power_up_state(state, contract)
    current = window_for(completed_at_value, utc_offset_minutes, contract)
    completed_at = parse_timestamp(completed_at_value)
    day_key = current["learnerDayKey"]
    completed = list(normalized["completedWindows"]) if normalized["dayKey"] == day_key else []
    if current["windowId"] not in completed:
        completed.append(current["windowId"])
    order = [item["id"] for item in _window_defs(contract)]
    completed = [item for item in order if item in completed]
    if base_xp is None:
        base = float(bonus["baseXp"])
    else:
        if isinstance(base_xp, bool) or not isinstance(base_xp, (int, float)) or float(base_xp) <= 0:
            raise RewardError("base xp must be a positive number")
        base = float(base_xp)
    applied = normalized["pendingBoost"]
    applied_multiplier = float(applied["multiplier"]) if applied else 1.0
    unlocked_multiplier = multiplier_for(len(completed), contract)
    boost = {
        "multiplier": unlocked_multiplier,
        "unlockedAt": format_timestamp(completed_at),
        "unlockedWindowId": current["windowId"],
        "unlockedDayKey": day_key,
        "validInNextWindowId": current["nextWindowId"],
        "validInNextWindowStartsAt": current["nextWindowStartsAt"],
        "expiresAt": None,
        "carriesUntilUsed": True,
    }
    bonus_xp = round(base * (applied_multiplier - 1.0), 2)
    awarded_xp = round(base * applied_multiplier, 2)
    new_state = {
        "schema": "studysyndicate.reward-system.power-up-state.v1",
        "learnerId": normalized["learnerId"],
        "dayKey": day_key,
        "completedWindows": completed,
        "pendingBoost": boost,
        "completedLessons": int(normalized["completedLessons"]) + 1,
        "totalBonusXp": round(float(normalized["totalBonusXp"]) + bonus_xp, 2),
    }
    return {
        "schema": "studysyndicate.reward-system.power-up-lesson.v1",
        "learnerId": normalized["learnerId"],
        "completedAt": format_timestamp(completed_at),
        "dayKey": day_key,
        "window": current,
        "baseXp": base,
        "appliedBoost": applied,
        "appliedMultiplier": applied_multiplier,
        "bonusXp": bonus_xp,
        "awardedXp": awarded_xp,
        "unlockedBoost": boost,
        "completedWindowsToday": completed,
        "distinctWindowsToday": len(completed),
        "state": new_state,
        "randomOddsUsed": False,
        "stacking": False,
        "unusedBoostExpires": False,
        "countsTowardMastery": False,
        "mayReplaceLearningEvidence": False,
    }


def validate_power_ups(contract: dict[str, Any]) -> dict[str, Any]:
    power_ups = _power_ups(contract)
    if power_ups.get("enabled") is not True:
        raise RewardError("power-ups must be enabled across the full local day")
    for flag in ("allDayCoverage", "everyWindowRewarded"):
        if power_ups.get(flag) is not True:
            raise RewardError(f"power-up contract must set {flag} to true")
    if power_ups.get("favoredWindowIds"):
        raise RewardError("power-up contract must not favor any window")
    if power_ups.get("stacking") is not False:
        raise RewardError("power-up boosts must not stack")
    if power_ups.get("streakPressure") is not False:
        raise RewardError("power-ups must not add streak pressure")
    if power_ups.get("unusedBoost") != "never-expires-carries-until-used":
        raise RewardError("unused boosts must never expire")
    if power_ups.get("unlockRule") != "complete-qualifying-lesson-in-any-window-unlocks-boost-for-next-window":
        raise RewardError("any window must be able to unlock the next-window boost")
    if power_ups.get("useRule") != "applies-automatically-to-next-qualifying-lesson-in-any-window":
        raise RewardError("boosts must apply to the next qualifying lesson in any window")

    windows = _window_defs(contract)
    seen: set[str] = set()
    total_hours = 0
    for index, item in enumerate(windows):
        window_id = item.get("id") if isinstance(item, dict) else None
        if not isinstance(window_id, str) or not window_id or window_id in seen:
            raise RewardError("each power-up window needs a unique non-empty id")
        seen.add(window_id)
        start_hour = item.get("startHour")
        end_hour = item.get("endHour")
        for value in (start_hour, end_hour):
            if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value < 24:
                raise RewardError(f"invalid power-up window hour for {window_id}")
        if start_hour == end_hour:
            raise RewardError(f"power-up window must have a positive length: {window_id}")
        total_hours += (end_hour - start_hour) % 24
        following = windows[(index + 1) % len(windows)]
        if end_hour != following["startHour"]:
            raise RewardError("power-up windows must be contiguous and cover the full local day")
    if total_hours != 24:
        raise RewardError("power-up windows must cover all 24 local hours")

    bonus = power_ups.get("bonus") or {}
    if bonus.get("mode") != "deterministic-earned-not-random":
        raise RewardError("power-up bonus must be deterministic and earned, not random")
    if bonus.get("randomOddsUsed") is not False:
        raise RewardError("power-up bonus must not use random odds")
    base_xp = bonus.get("baseXp")
    if isinstance(base_xp, bool) or not isinstance(base_xp, (int, float)) or float(base_xp) <= 0:
        raise RewardError("power-up base xp must be positive")
    tiers = bonus.get("tiers") or []
    if not isinstance(tiers, list) or not tiers:
        raise RewardError("power-up bonus needs deterministic tiers")
    previous_min = 0
    previous_multiplier = 1.0
    for tier in tiers:
        minimum = tier.get("minDistinctWindowsToday")
        multiplier = tier.get("multiplier")
        if isinstance(minimum, bool) or not isinstance(minimum, int) or minimum <= previous_min:
            raise RewardError("power-up tier thresholds must be increasing positive integers")
        if isinstance(multiplier, bool) or not isinstance(multiplier, (int, float)):
            raise RewardError("power-up tier multiplier must be numeric")
        if float(multiplier) < previous_multiplier or float(multiplier) <= 1.0:
            raise RewardError("power-up tier multipliers must not decrease and must exceed 1")
        previous_min = minimum
        previous_multiplier = float(multiplier)
    if tiers[0].get("minDistinctWindowsToday") != 1 or float(tiers[0].get("multiplier", 0)) < 1.5:
        raise RewardError("first window must earn at least a 1.5x deterministic boost")
    if previous_multiplier > 3.0:
        raise RewardError("power-up multiplier must not exceed 3x")
    if int(tiers[-1].get("minDistinctWindowsToday", 0)) > len(windows):
        raise RewardError("top power-up tier must be reachable within one local day")

    scenario = contract.get("examplePowerUpScenario")
    if not isinstance(scenario, dict) or not scenario.get("lessons"):
        raise RewardError("reward contract needs an example power-up scenario")
    state: dict[str, Any] | None = None
    lessons: list[dict[str, Any]] = []
    for step in scenario["lessons"]:
        result = complete_power_up_lesson(
            state, step["at"], scenario["utcOffsetMinutes"], scenario.get("baseXp"), contract
        )
        if result["window"]["windowId"] != step.get("windowId"):
            raise RewardError(f"example power-up window mismatch at {step['at']}")
        if float(step.get("expectedAppliedMultiplier", 0)) != result["appliedMultiplier"]:
            raise RewardError(f"example applied multiplier mismatch at {step['at']}")
        if float(step.get("expectedUnlockedMultiplier", 0)) != result["unlockedBoost"]["multiplier"]:
            raise RewardError(f"example unlocked multiplier mismatch at {step['at']}")
        if result["countsTowardMastery"] is not False:
            raise RewardError("power-up rewards must never count toward mastery")
        state = result["state"]
        lessons.append(result)
    return {"state": state, "lessons": lessons}


def validate_contract(contract: dict[str, Any] | None = None) -> dict[str, Any]:
    contract = contract or load_contract()
    if contract.get("schema") != "study-syndicate/reward-system/v1" or contract.get("version") != 1:
        raise RewardError("unexpected reward-system contract identity")
    entitlement = contract.get("entitlement") or {}
    if entitlement.get("sendsPerSenderPerLocalDay") != 1:
        raise RewardError("daily gift allowance must be exactly one send per sender local day")
    payload_kinds = entitlement.get("payloadKinds") or []
    if "gif" not in payload_kinds:
        raise RewardError("daily gift contract must accept gif payloads")
    day = contract.get("dayBoundary") or {}
    if day.get("unit") != "local-civil-day":
        raise RewardError("day boundary must be the local civil day")
    if day.get("senderAllowanceResetsAt") != "start-of-next-sender-local-day":
        raise RewardError("sender allowance must reset at the start of the next sender local day")
    if day.get("recipientClaimWindowEndsAt") != "start-of-day-after-next-recipient-local-day":
        raise RewardError("recipient claim window must end after the next recipient local day")
    window = contract.get("claimWindow") or {}
    if window.get("dependsOnSenderNextSend") is not False:
        raise RewardError("recipient claim window must not depend on the sender's next send")
    if float(window.get("minimumHours", 0)) < 24:
        raise RewardError("claim window minimum must be at least 24 hours")
    boundary = contract.get("rewardBoundary") or {}
    if boundary.get("countsTowardMastery") is not False:
        raise RewardError("rewards must never count toward mastery")
    if boundary.get("mayReplaceLearningEvidence") is not False:
        raise RewardError("rewards must never replace learning evidence")
    forbidden = set(boundary.get("forbiddenDarkPatterns") or [])
    for pattern in (
        "rolling-24h-cooldown",
        "expiry-at-sender-reset",
        "paid-streak-protection",
        "excluded-time-windows",
        "unfavorable-random-boost-odds",
        "random-boost-gamble",
        "expiring-unused-boost",
        "missed-window-penalty",
        "streak-loss-pressure",
    ):
        if pattern not in forbidden:
            raise RewardError(f"contract must explicitly forbid dark pattern: {pattern}")

    scenario = contract.get("exampleScenario") or {}
    example_gift = create_gift(
        scenario["senderId"],
        scenario["sentAt"],
        scenario["senderUtcOffsetMinutes"],
        scenario["recipients"],
        scenario.get("payloadKind", "gif"),
        contract,
    )
    example_power_up = validate_power_ups(contract)
    return {
        "contract": contract,
        "exampleGift": example_gift,
        "examplePowerUp": example_power_up,
    }


def _parse_recipient(text: str) -> dict[str, Any]:
    if ":" not in text:
        raise RewardError(f"recipient must be ID:UTC_OFFSET_MINUTES, got {text!r}")
    recipient_id, offset_text = text.rsplit(":", 1)
    try:
        offset = int(offset_text)
    except ValueError as exc:
        raise RewardError(f"recipient offset must be an integer: {text!r}") from exc
    return {"recipientId": recipient_id, "utcOffsetMinutes": offset}


def _print(payload: dict[str, Any]) -> None:
    print(json.dumps(payload, indent=2, sort_keys=True))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("validate-contract", help="validate the daily gift contract and example")

    status = sub.add_parser("status", help="report sender daily allowance status")
    status.add_argument("--at", required=True)
    status.add_argument("--offset", type=int, required=True)
    status.add_argument("--last-send")

    send = sub.add_parser("send", help="create one daily gift for a sender local day")
    send.add_argument("--sender", required=True)
    send.add_argument("--at", required=True)
    send.add_argument("--offset", type=int, required=True)
    send.add_argument("--recipient", action="append", required=True)
    send.add_argument("--payload-kind", default="gif")
    send.add_argument("--last-send")

    claim = sub.add_parser("claim", help="claim a saved daily gift as one recipient")
    claim.add_argument("--gift", required=True)
    claim.add_argument("--recipient", required=True)
    claim.add_argument("--at", required=True)

    pu_status = sub.add_parser("power-up-status", help="report the current local power-up window and boost")
    pu_status.add_argument("--at", required=True)
    pu_status.add_argument("--offset", type=int, required=True)
    pu_status.add_argument("--state")

    lesson = sub.add_parser(
        "complete-lesson",
        help="apply any pending power-up and unlock the next deterministic boost",
    )
    lesson.add_argument("--at", required=True)
    lesson.add_argument("--offset", type=int, required=True)
    lesson.add_argument("--base-xp", type=float)
    lesson.add_argument("--state")
    lesson.add_argument("--output")

    args = parser.parse_args(argv)

    if args.command == "validate-contract":
        validate_contract()
        print("REWARD_SYSTEM_CONTRACT: PASS")
        return 0
    if args.command == "status":
        result = sender_status(args.at, args.offset, args.last_send)
        _print(result)
        return 0
    if args.command == "send":
        if args.last_send is not None:
            allowance = sender_status(args.at, args.offset, args.last_send)
            if not allowance["canSend"]:
                raise RewardError(
                    "sender already used this local day's gift; next gift is available at "
                    f"{allowance['nextAvailableAt']}"
                )
        recipients = [_parse_recipient(item) for item in args.recipient]
        gift = create_gift(args.sender, args.at, args.offset, recipients, args.payload_kind)
        _print(gift)
        return 0
    if args.command == "claim":
        gift = json.loads(Path(args.gift).read_text(encoding="utf-8"))
        result = claim_gift(gift, args.recipient, args.at)
        _print(result)
        return 0
    if args.command == "power-up-status":
        state = json.loads(Path(args.state).read_text(encoding="utf-8")) if args.state else None
        _print(power_up_status(args.at, args.offset, state))
        return 0
    if args.command == "complete-lesson":
        state = json.loads(Path(args.state).read_text(encoding="utf-8")) if args.state else None
        result = complete_power_up_lesson(state, args.at, args.offset, args.base_xp)
        if args.output:
            Path(args.output).write_text(
                json.dumps(result["state"], indent=2, sort_keys=True) + "\n", encoding="utf-8"
            )
        _print(result)
        return 0
    raise RewardError(f"unknown command: {args.command}")


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
        print(f"reward system FAIL: {exc}", file=sys.stderr)
        raise SystemExit(1)
