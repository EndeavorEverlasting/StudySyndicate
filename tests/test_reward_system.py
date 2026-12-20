#!/usr/bin/env python3
"""Behavior tests for the daily gift reward system."""
from __future__ import annotations

import copy
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / "scripts" / "reward-system.py"
SPEC = importlib.util.spec_from_file_location("reward_system", MODULE)
assert SPEC is not None and SPEC.loader is not None
reward = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(reward)


class RewardSystemTests(unittest.TestCase):
    def setUp(self):
        self.contract = reward.load_contract()

    def gift(self):
        scenario = self.contract["exampleScenario"]
        return reward.create_gift(
            scenario["senderId"],
            scenario["sentAt"],
            scenario["senderUtcOffsetMinutes"],
            scenario["recipients"],
            scenario["payloadKind"],
            self.contract,
        )

    def test_contract_validates_and_example_is_deterministic(self):
        validated = reward.validate_contract(self.contract)
        self.assertEqual(
            "gift-learner-sender-20261220", validated["exampleGift"]["giftId"]
        )

    def test_late_send_still_resets_sender_at_next_local_midnight(self):
        status = reward.sender_status(
            "2026-12-20T23:59:00-05:00", -300, "2026-12-20T23:59:00-05:00"
        )
        self.assertFalse(status["canSend"])
        self.assertEqual("2026-12-21T00:00:00-05:00", status["nextAvailableAt"])

    def test_sender_can_send_again_one_minute_later_at_midnight(self):
        status = reward.sender_status(
            "2026-12-21T00:00:00-05:00", -300, "2026-12-20T23:59:00-05:00"
        )
        self.assertTrue(status["canSend"])
        self.assertEqual("2026-12-21", status["dayKey"])

    def test_previous_day_send_does_not_block_new_day(self):
        status = reward.sender_status(
            "2026-12-21T08:00:00-05:00", -300, "2026-12-20T08:00:00-05:00"
        )
        self.assertTrue(status["canSend"])
        self.assertEqual("2026-12-20", status["lastSendDayKey"])

    def test_duplicate_send_same_local_day_is_rejected_by_cli(self):
        result = subprocess.run(
            [
                sys.executable,
                str(MODULE),
                "send",
                "--sender",
                "learner-sender",
                "--at",
                "2026-12-20T23:59:00-05:00",
                "--offset",
                "-300",
                "--recipient",
                "companion-a:-300",
                "--last-send",
                "2026-12-20T00:01:00-05:00",
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        self.assertNotEqual(0, result.returncode)
        self.assertIn("next gift is available at 2026-12-21T00:00:00-05:00", result.stderr)

    def test_late_send_gives_recipient_full_next_local_day(self):
        recipients = {item["recipientId"]: item for item in self.gift()["recipients"]}
        companion_a = recipients["companion-a"]
        companion_b = recipients["companion-b"]
        self.assertEqual("2026-12-22T00:00:00-05:00", companion_a["claimableUntil"])
        self.assertGreater(companion_a["claimableForHours"], 24)
        self.assertFalse(companion_a["claimWindowDependsOnSenderNextSend"])
        self.assertEqual("2026-12-23T00:00:00+09:00", companion_b["claimableUntil"])
        self.assertGreater(companion_b["claimableForHours"], 24)

    def test_claim_window_outlives_sender_next_send(self):
        gift = self.gift()
        allowance = reward.sender_status(
            "2026-12-20T23:59:00-05:00", -300, "2026-12-20T23:59:00-05:00"
        )
        companion_a = gift["recipients"][0]
        self.assertGreater(companion_a["claimableUntil"], allowance["nextAvailableAt"])

    def test_claim_in_next_local_day_succeeds(self):
        result = reward.claim_gift(
            self.gift(), "companion-a", "2026-12-21T23:59:59-05:00"
        )
        self.assertEqual("claimed", result["status"])
        self.assertEqual("2026-12-21T23:59:59-05:00", result["claimedAt"])
        self.assertFalse(result["countsTowardMastery"])

    def test_claim_at_exclusive_end_is_expired(self):
        result = reward.claim_gift(
            self.gift(), "companion-a", "2026-12-22T00:00:00-05:00"
        )
        self.assertEqual("expired", result["status"])

    def test_claim_before_send_and_unknown_recipient(self):
        early = reward.claim_gift(
            self.gift(), "companion-a", "2026-12-20T23:00:00-05:00"
        )
        self.assertEqual("not-yet-sent", early["status"])
        unknown = reward.claim_gift(
            self.gift(), "stranger", "2026-12-21T12:00:00-05:00"
        )
        self.assertEqual("not-a-recipient", unknown["status"])

    def test_claimed_gift_is_already_claimed(self):
        claimed = reward.claim_gift(
            self.gift(), "companion-a", "2026-12-21T12:00:00-05:00"
        )
        self.assertEqual("claimed", claimed["status"])
        gift = self.gift()
        gift["recipients"][0]["claimedAt"] = claimed["claimedAt"]
        again = reward.claim_gift(gift, "companion-a", "2026-12-21T13:00:00-05:00")
        self.assertEqual("already-claimed", again["status"])

    def test_gift_is_motivational_state_only(self):
        gift = self.gift()
        self.assertFalse(gift["countsTowardMastery"])
        self.assertFalse(gift["mayReplaceLearningEvidence"])

    def test_invalid_inputs_fail_closed(self):
        with self.assertRaises(reward.RewardError):
            reward.parse_timestamp("2026-12-20T23:59:00")
        with self.assertRaises(reward.RewardError):
            reward.sender_status("2026-12-20T23:59:00-05:00", 2000)
        with self.assertRaises(reward.RewardError):
            reward.create_gift(
                "sender",
                "2026-12-20T23:59:00-05:00",
                -300,
                [{"recipientId": "a", "utcOffsetMinutes": 0},
                 {"recipientId": "a", "utcOffsetMinutes": 0}],
            )
        with self.assertRaises(reward.RewardError):
            reward.create_gift(
                "sender",
                "2026-12-20T23:59:00-05:00",
                -300,
                [{"recipientId": "a", "utcOffsetMinutes": 0}],
                payload_kind="video",
            )

    def test_cli_status_send_and_claim_round_trip(self):
        status = subprocess.run(
            [
                sys.executable, str(MODULE), "status",
                "--at", "2026-12-20T23:59:00-05:00", "--offset", "-300",
            ],
            cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
        )
        self.assertEqual(0, status.returncode, status.stderr)
        status_payload = json.loads(status.stdout)
        self.assertTrue(status_payload["canSend"])
        self.assertEqual("2026-12-20", status_payload["dayKey"])

        with tempfile.TemporaryDirectory() as tmp:
            sent = subprocess.run(
                [
                    sys.executable, str(MODULE), "send",
                    "--sender", "learner-sender",
                    "--at", "2026-12-20T23:59:00-05:00",
                    "--offset", "-300",
                    "--recipient", "companion-a:-300",
                ],
                cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
            )
            self.assertEqual(0, sent.returncode, sent.stderr)
            gift = json.loads(sent.stdout)
            gift_path = Path(tmp) / "gift.json"
            gift_path.write_text(json.dumps(gift), encoding="utf-8")
            claimed = subprocess.run(
                [
                    sys.executable, str(MODULE), "claim",
                    "--gift", str(gift_path),
                    "--recipient", "companion-a",
                    "--at", "2026-12-21T12:00:00-05:00",
                ],
                cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
            )
            self.assertEqual(0, claimed.returncode, claimed.stderr)
            self.assertEqual("claimed", json.loads(claimed.stdout)["status"])

    def test_power_up_windows_cover_all_24_hours(self):
        expected = (
            ["night"] * 5
            + ["morning"] * 6
            + ["afternoon"] * 6
            + ["evening"] * 6
            + ["night"]
        )
        for hour, window_id in enumerate(expected):
            stamp = f"2026-12-20T{hour:02d}:30:00-05:00"
            self.assertEqual(
                window_id,
                reward.window_for(stamp, -300, self.contract)["windowId"],
                stamp,
            )
        wrapped = reward.window_for("2026-12-20T02:00:00-05:00", -300, self.contract)
        self.assertEqual("night", wrapped["windowId"])
        self.assertEqual("2026-12-19T23:00:00-05:00", wrapped["startsAt"])
        self.assertEqual("2026-12-20T05:00:00-05:00", wrapped["endsAt"])
        self.assertEqual("morning", wrapped["nextWindowId"])

    def test_every_window_unlocks_the_next_window_boost(self):
        state = None
        applied = []
        unlocked = []
        next_windows = []
        for stamp in (
            "2026-12-20T08:00:00-05:00",
            "2026-12-20T12:30:00-05:00",
            "2026-12-20T19:00:00-05:00",
            "2026-12-20T23:30:00-05:00",
        ):
            result = reward.complete_power_up_lesson(state, stamp, -300, 10, self.contract)
            applied.append(result["appliedMultiplier"])
            unlocked.append(result["unlockedBoost"]["multiplier"])
            next_windows.append(result["window"]["nextWindowId"])
            state = result["state"]
        self.assertEqual([1.0, 1.5, 2.0, 3.0], applied)
        self.assertEqual([1.5, 2.0, 3.0, 3.0], unlocked)
        self.assertEqual(["afternoon", "evening", "night", "morning"], next_windows)
        self.assertEqual(30.0, result["awardedXp"])
        self.assertEqual(35.0, state["totalBonusXp"])

    def test_power_up_multiplier_is_deterministic_not_random(self):
        bonus = self.contract["powerUps"]["bonus"]
        self.assertFalse(bonus["randomOddsUsed"])
        first = reward.complete_power_up_lesson(
            None, "2026-12-20T08:00:00-05:00", -300, 10, self.contract
        )
        second = reward.complete_power_up_lesson(
            None, "2026-12-20T08:00:00-05:00", -300, 10, self.contract
        )
        self.assertEqual(first, second)
        self.assertFalse(first["randomOddsUsed"])
        self.assertFalse(first["stacking"])
        self.assertFalse(first["unusedBoostExpires"])

    def test_boost_carries_without_expiry_across_a_missed_window_and_new_day(self):
        morning = reward.complete_power_up_lesson(
            None, "2026-12-20T08:00:00-05:00", -300, 10, self.contract
        )
        self.assertIsNone(morning["appliedBoost"])
        self.assertEqual(1.5, morning["unlockedBoost"]["multiplier"])
        later = reward.complete_power_up_lesson(
            morning["state"], "2026-12-21T12:30:00-05:00", -300, 10, self.contract
        )
        self.assertEqual(1.5, later["appliedMultiplier"])
        self.assertIsNone(later["appliedBoost"]["expiresAt"])
        self.assertTrue(later["appliedBoost"]["carriesUntilUsed"])
        self.assertEqual("2026-12-20", later["appliedBoost"]["unlockedDayKey"])
        self.assertEqual(15.0, later["awardedXp"])
        self.assertEqual(5.0, later["bonusXp"])
        self.assertEqual(["afternoon"], later["completedWindowsToday"])
        self.assertEqual(1.5, later["unlockedBoost"]["multiplier"])

    def test_boost_is_consumed_once_and_never_stacks(self):
        first = reward.complete_power_up_lesson(
            None, "2026-12-20T08:00:00-05:00", -300, 10, self.contract
        )
        second = reward.complete_power_up_lesson(
            first["state"], "2026-12-20T08:30:00-05:00", -300, 10, self.contract
        )
        self.assertEqual(1.5, second["appliedMultiplier"])
        self.assertEqual(15.0, second["awardedXp"])
        self.assertEqual(["morning"], second["completedWindowsToday"])
        self.assertEqual(1.5, second["unlockedBoost"]["multiplier"])
        third = reward.complete_power_up_lesson(
            second["state"], "2026-12-20T12:00:00-05:00", -300, 10, self.contract
        )
        self.assertEqual(1.5, third["appliedMultiplier"])
        self.assertEqual(15.0, third["awardedXp"])
        self.assertEqual(2.0, third["unlockedBoost"]["multiplier"])

    def test_power_up_status_previews_next_boost(self):
        status = reward.power_up_status(
            "2026-12-20T08:00:00-05:00", -300, None, self.contract
        )
        self.assertEqual("morning", status["currentWindow"]["windowId"])
        self.assertIsNone(status["pendingBoost"])
        self.assertEqual(1.0, status["boostAppliedToNextLesson"])
        self.assertEqual(1.5, status["nextLessonWouldUnlockMultiplier"])
        self.assertTrue(status["everyWindowRewarded"])
        self.assertFalse(status["countsTowardMastery"])
        self.assertFalse(status["randomOddsUsed"])

    def test_power_up_reward_never_counts_toward_mastery(self):
        result = reward.complete_power_up_lesson(
            None, "2026-12-20T08:00:00-05:00", -300, 10, self.contract
        )
        self.assertFalse(result["countsTowardMastery"])
        self.assertFalse(result["mayReplaceLearningEvidence"])

    def test_power_up_contract_rejects_excluded_windows_and_random_odds(self):
        gap = copy.deepcopy(self.contract)
        gap["powerUps"]["windows"][1]["endHour"] = 18
        with self.assertRaises(reward.RewardError):
            reward.validate_contract(gap)
        random_odds = copy.deepcopy(self.contract)
        random_odds["powerUps"]["bonus"]["randomOddsUsed"] = True
        with self.assertRaises(reward.RewardError):
            reward.validate_contract(random_odds)
        favored = copy.deepcopy(self.contract)
        favored["powerUps"]["favoredWindowIds"] = ["morning"]
        with self.assertRaises(reward.RewardError):
            reward.validate_contract(favored)
        with self.assertRaises(reward.RewardError):
            reward.complete_power_up_lesson(
                None, "2026-12-20T08:00:00-05:00", -300, 0, self.contract
            )

    def test_power_up_cli_round_trip_persists_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            state_path = Path(tmp) / "power-state.json"
            first = subprocess.run(
                [
                    sys.executable, str(MODULE), "complete-lesson",
                    "--at", "2026-12-20T08:00:00-05:00", "--offset", "-300",
                    "--output", str(state_path),
                ],
                cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
            )
            self.assertEqual(0, first.returncode, first.stderr)
            first_payload = json.loads(first.stdout)
            self.assertEqual(1.5, first_payload["unlockedBoost"]["multiplier"])
            self.assertTrue(state_path.is_file())
            status = subprocess.run(
                [
                    sys.executable, str(MODULE), "power-up-status",
                    "--at", "2026-12-20T12:30:00-05:00", "--offset", "-300",
                    "--state", str(state_path),
                ],
                cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
            )
            self.assertEqual(0, status.returncode, status.stderr)
            status_payload = json.loads(status.stdout)
            self.assertEqual("afternoon", status_payload["currentWindow"]["windowId"])
            self.assertEqual(1.5, status_payload["boostAppliedToNextLesson"])
            self.assertEqual(2.0, status_payload["nextLessonWouldUnlockMultiplier"])
            second = subprocess.run(
                [
                    sys.executable, str(MODULE), "complete-lesson",
                    "--at", "2026-12-20T12:30:00-05:00", "--offset", "-300",
                    "--state", str(state_path), "--output", str(state_path),
                ],
                cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
            )
            self.assertEqual(0, second.returncode, second.stderr)
            second_payload = json.loads(second.stdout)
            self.assertEqual(1.5, second_payload["appliedMultiplier"])
            self.assertEqual(15.0, second_payload["awardedXp"])
            self.assertEqual(2.0, second_payload["unlockedBoost"]["multiplier"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
