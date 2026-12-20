# Reward System — Daily Gifts on Correct Local-Day Rules

Status: canonical reward-system doctrine for StudySyndicate motivational rewards.

## The problem with rolling daily timers

A rolling 24-hour cooldown is not a daily reward. It ties the next allowance to the exact moment of the
previous send. A sender who sends at 23:59 must wait until 23:59 the next day. If the same reset also ends
the companion's chance to accept, the companion gets about 60 seconds. The reward becomes a race against
the clock. That is not holistic. It punishes late senders and their companions for the calendar.

## The correct rules

The machine-readable contract is [`content/rewards/daily-gift-reward.v1.json`](../content/rewards/daily-gift-reward.v1.json).
The deterministic engine is [`scripts/reward-system.py`](../scripts/reward-system.py).

1. **Sender allowance resets on the sender's local calendar day.** One sender gets one daily gift per local
   day, for example a GIF. The allowance returns at 00:00 of the next sender local day. It does not wait 24
   hours from the last send.
2. **A late send does not shrink the recipient window.** Each recipient claim window runs from the send time
   through the end of the recipient's next local day. The window ends at the exclusive start of the
   following recipient local day.
3. **Every recipient gets more than 24 hours.** A gift sent at 23:59 is still claimable through the whole
   next local day. The minimum claim window is 24 hours by contract.
4. **The claim window is not tied to the sender.** The sender's next send reset and the recipient's claim
   window are separate rules. The sender may send a new gift at 00:00 while companions still claim
   yesterday's gift.
5. **Time zones belong to each actor.** The sender's day key uses the sender's UTC offset. Each recipient's
   claim window uses that recipient's UTC offset.
6. **Claims are idempotent.** A claimed gift returns `already-claimed`. A recipient cannot be charged or
   missed twice.
7. **Rewards are not mastery.** Gift state is participation and motivation only. It never counts toward mastery,
   never replaces learning evidence, and never becomes public skill proof.
8. **No dark patterns.** The contract forbids rolling 24-hour cooldowns, expiry at the sender reset, paid
   streak protection, hidden expiry, loss framing, and manufactured scarcity.

## Worked example

Sender at UTC-05:00 sends a GIF at `2026-12-20T23:59:00-05:00`.

| Actor | Local send day | Sender next gift | Claim window ends |
| --- | --- | --- | --- |
| Sender (UTC-05:00) | 2026-12-20 | 2026-12-21 00:00 (1 minute later) | n/a |
| Companion A (UTC-05:00) | 2026-12-20 | n/a | 2026-12-22 00:00 (24 hours 1 minute) |
| Companion B (UTC+09:00) | 2026-12-21 | n/a | 2026-12-23 00:00 +09:00 |

## Power-up windows: reward every period

Duolingo-style power-ups offer a morning window and an evening window, then skip the rest of the day. The
boost is also an unfavorable random roll for 1.5x, 2x, or 3x. The odds are not in the learner's favor, the
skipped periods give no reason to return, and learners turn away and deny their own streaks. That is not
immersive. StudySyndicate uses full-day, deterministic power-up windows instead.

1. **Every window pays.** Four contiguous windows cover all 24 local hours: morning (05:00–11:00),
   afternoon (11:00–17:00), evening (17:00–23:00), and night (23:00–05:00). No window is skipped and no
   window is favored.
2. **Any window unlocks the next-window boost.** A qualifying lesson in any window unlocks a boost for the
   next window, including the night window that wraps past midnight.
3. **The boost is deterministic, never a random roll.** The multiplier is earned from the learner's own
   distinct windows practiced that local day: one window unlocks 1.5x, two unlock 2x, and three or more
   unlock 3x. The rule is visible before the lesson. No random odds exist.
4. **A boost applies to the next qualifying lesson in any window.** It is consumed once and never stacks.
5. **Unused boosts never expire.** An unused boost never expires and never punishes a missed window. It
   stays banked and applies to the next qualifying lesson on any later day or window, so there is no loss
   framing and no streak pressure.
6. **Multipliers reward, not master.** Bonus XP is motivational state only and never counts toward mastery.

Worked example (learner at UTC-05:00, base 10 XP): morning lesson at 08:00 earns 10 XP and unlocks 1.5x;
afternoon lesson at 12:30 uses 1.5x for 15 XP and unlocks 2x; evening lesson at 19:00 uses 2x for 20 XP and
unlocks 3x; night lesson at 23:30 uses 3x for 30 XP and unlocks 3x.

## Commands

```bash
python scripts/reward-system.py validate-contract
python scripts/reward-system.py power-up-status --at 2026-12-20T08:00:00-05:00 --offset -300
python scripts/reward-system.py complete-lesson --at 2026-12-20T08:00:00-05:00 --offset -300 --output PATH_TO_STATE.json
python scripts/reward-system.py status --at 2026-12-20T23:59:00-05:00 --offset -300
python scripts/reward-system.py send --sender learner-sender --at 2026-12-20T23:59:00-05:00 --offset -300 --recipient companion-a:-300 --recipient companion-b:540
python scripts/reward-system.py claim --gift PATH_TO_GIFT.json --recipient companion-a --at 2026-12-21T12:00:00-05:00
python scripts/validate-reward-system.py
python tests/test_reward_system.py
```

## Boundary with the gameful study doctrine

This reward system sits on top of the existing study mechanics. A gift may celebrate a learner's verified
activity or participation. It cannot fabricate completion, capability, or mastery, and it cannot pressure a
learner into practice. The reward is a gift, not a debt.
