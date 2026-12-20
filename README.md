# StudySyndicate

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

Local-first study app for multimedia flashcards, recall drills, weak-area tracking, adaptive practice,
and evidence-oriented software-skills work.

## Purpose

StudySyndicate helps learners build their own study system instead of relying on rigid flashcard tools.
It supports text, image, audio, and video-based cards, tracks weak areas, recommends targeted practice,
and turns public software-skill claims into repeatable evidence-backed exercises.

## Core Features

- Local-first storage model
- PMP domain and competency mapping
- Multimedia flashcards
- Reusable voice, image, and video media nodes
- Portable media bundles with integrity-checked saved files
- Scenario-based exercises
- Free recall with rubric-based scoring
- Weak-area dashboard
- Spaced repetition scheduling
- SQL/Rust/software-foundations practice
- Arrays/algorithms mastery practice
- Multi-language Practice Workbench
- Import/export support

## MVP Stack

- Vite
- React
- TypeScript
- Dexie.js
- IndexedDB
- ts-fsrs

The browser shell is now scaffolded with Vite/React/TypeScript. Dexie/IndexedDB persistence remains a
separate product sprint rather than being silently introduced by the Practice Workbench.

## Browser App

Install dependencies and run the local application with:

```bash
npm install
npm run dev
```

Lint and build the production bundle with:

```bash
npm run lint
npm run build
```

`dist/` and `node_modules/` are generated/ignored outputs and must not be committed.

## Storage Model

Primary structured data should use IndexedDB through Dexie.js. Browser localStorage should only be used
for lightweight preferences. Binary image/audio/video assets are local files/blobs referenced by reusable
media nodes; they are never embedded directly inside prompt or response records.

The current Practice Workbench intentionally keeps attempt text in component state until the persistence
contract is implemented; it does not invent a competing storage model.

## Domain Model

Model the app around a factored abstraction so actors, relationships, and components remain explicit as the
study engine grows. Start with durable actors such as learners, sources, concepts, prompts, responses,
sessions, attempts, and media; connect them through typed relationships; and attach content, scoring,
scheduling, provenance, and UI details as components. See [`docs/DOMAIN_MODEL.md`](docs/DOMAIN_MODEL.md)
and [`src/domain/factored.ts`](src/domain/factored.ts).

## YouTube Playlist Source Ingestion

YouTube playlists can become first-class study fodder without making StudySyndicate maintain a second
YouTube scraper. `yt-dlp` owns YouTube page parsing and continuation behavior; StudySyndicate invokes that
extractor, records its runtime version, and normalizes the result into the repository's generic `source`
actors, ordered `contains` relationships, `source-ref` metadata, descriptions, and provenance.

On Windows, install the extractor when needed with:

```powershell
winget install --id yt-dlp.yt-dlp -e
```

Then import a playlist with one command:

```bash
python scripts/source-ingest-youtube.py "https://www.youtube.com/playlist?list=PLAYLIST_ID"
```

The default full mode does not download video media. It writes both canonical normalized JSON and a
spreadsheet-ready UTF-8 CSV projection under the ignored `local-study-exports/` directory:

- `local-study-exports/youtube-playlist-<playlist-id>.json`
- `local-study-exports/youtube-playlist-<playlist-id>.csv`

Use `--mode flat` for a faster playlist census when full per-video metadata is unnecessary. The CSV is a
projection of the normalized JSON contract, not an independent source schema. The contract and pinned donor
references live in [`content/learning/source-import.v1.json`](content/learning/source-import.v1.json) and
[`harness/sources/youtube-playlist-donor.v1.json`](harness/sources/youtube-playlist-donor.v1.json).

Validate the contribution without network access using the committed synthetic fixture:

```bash
python scripts/validate-source-ingestion.py
python tests/test_youtube_source_ingestion.py
```

Imported sources can seed study guidance and later concept/exercise derivation, but source metadata itself is
not learner evidence and does not imply mastery.

## Multimodal Media and Voice Nodes

Audio, images, and video are first-class reusable `media` actors. A flashcard attaches them through
`uses-media` relationships plus `media-usage` components, so the same voice explanation or visual can be
reused without duplicating the binary asset.

Spoken audio carries a transcript and language. Meaningful images carry alt text. Generated voice nodes
retain provenance and source-text integrity metadata without storing credentials.

Full media portability is part of the local-first floor: a bundle carries `study.json`, `manifest.json`,
and SHA-256-addressed binary assets. See [`docs/MULTIMODAL_MEDIA.md`](docs/MULTIMODAL_MEDIA.md) and
[`content/media/multimodal-media-contract.v1.json`](content/media/multimodal-media-contract.v1.json).

Validate the contract and bundle behavior with:

```bash
python scripts/validate-multimodal-media.py
python scripts/test-media-bundle.py
```

Pack or validate a concrete bundle with:

```bash
python scripts/media-bundle.py pack --descriptor media-source.json --assets-root assets --study-json study.json --output study-media.zip
python scripts/media-bundle.py validate study-media.zip
```

## PMP Study System Doctrine

StudySyndicate is a study system, not merely a flashcard app: `source-note` -> `atomic-concept` ->
`exercise-variants` -> `review-attempts` -> `mastery-weakness-map` -> `recommended-practice-queue`.
The canonical architecture and MVP contract are defined in [`docs/PMP_STUDY_SYSTEM.md`](docs/PMP_STUDY_SYSTEM.md)
with a machine-readable companion at [`content/pmp/mvp-spec.v1.json`](content/pmp/mvp-spec.v1.json).

Validate the doctrine and MVP spec with:

```bash
python scripts/validate-pmp-doctrine.py
```

## Software Foundations Practice

Resume-visible software skill claims have a dedicated practice contract with **SQL as the primary lane**,
**Rust as the secondary lane**, and a smaller maintenance lane for other public claims. Skills move from
`exposed` to `practicing` to `defensible` through no-AI reconstruction, explanation, and mastery gates.

See [`docs/software/SQL_RUST_FOUNDATIONS.md`](docs/software/SQL_RUST_FOUNDATIONS.md) and
[`content/software/sql-rust-foundations.v1.json`](content/software/sql-rust-foundations.v1.json).

Validate the foundations pack with:

```bash
python scripts/validate-software-foundations.py
```

## Arrays and Algorithms Mastery

Arrays have a dedicated evidence-oriented track beginning with **Two Sum front to back**: correct brute
force, complement reasoning, hash-map optimization, edge-case defense, complexity explanation, blank-file
no-AI reconstruction, and transfer.

See [`docs/software/ARRAYS_MASTERY.md`](docs/software/ARRAYS_MASTERY.md),
[`content/software/arrays-mastery.v1.json`](content/software/arrays-mastery.v1.json), and
[`practice/arrays/two_sum.py`](practice/arrays/two_sum.py).

Validate the contract and run the kata harness with:

```bash
python scripts/validate-arrays-mastery.py
python tests/test_two_sum.py
```

## Practice Workbench

The browser Practice Workbench is the visual renderer for the study contracts, not a second curriculum
authority. A session is configured through a modal with four explicit dimensions:

- study target
- facet (`understand`, `implement`, `test`, `explain`, or `docs`)
- language/runtime
- study mode (`guided`, `docs-assisted`, or `mastery`)

The workbench renders **premise -> workspace -> feedback** as draggable panels. The editor deliberately
remains usable as a plain text/Notepad-style surface when richer language services are unavailable.

Two Sum is rendered from [`harness/problems/two-sum.v1.json`](harness/problems/two-sum.v1.json).
The arrays roadmap is sourced from `content/software/arrays-mastery.v1.json`, and SQL/Rust exercises are
sourced from the existing foundations pack. Runner capability and failure semantics are owned by [`harness/practice-workbench.v1.json`](harness/practice-workbench.v1.json).

The language registry currently includes Python, Rust, SQL, C, JavaScript, TypeScript, Java, and Lua.
A language appearing in the UI does **not** imply that browser execution exists. Guest failures must be
caught/received by the runner adapter and normalized to an `ExecutionOutcome`; the React shell must stay
usable. For embedded Lua, a raised Lua error is caught by the host and returned as `runtime-error` rather
than becoming a host-shell crash.

Direct browser `eval`/`new Function` learner-code execution is not approved at this floor.

Validate the workbench contract with:

```bash
python scripts/validate-practice-workbench.py
python tests/test_practice_workbench_contract.py
```

## Operational Harness

The repository has a tracked operational harness for agents and operators. Start at
[`harness/README.md`](harness/README.md), inspect the repo with `python scripts/harness.py inspect`, and
select a workflow with `python scripts/harness.py workflows`.

The harness also treats technologies presented on **ParallaxPort** as versioned study fodder. The source
snapshot is [`harness/sources/parallaxport-claims.v1.json`](harness/sources/parallaxport-claims.v1.json)
and the generated human queue is
[`harness/reports/PARALLAXPORT_STUDY_FODDER.md`](harness/reports/PARALLAXPORT_STUDY_FODDER.md).
Public claims create practice priority; they do not count as mastery proof.

For guided problem mechanics:

```bash
python scripts/harness.py start guided-study
python scripts/study-problem.py render two-sum --mode guided --format comments
```

Run the harness validation floor with:

```bash
python scripts/harness.py validate --level quick
python scripts/harness.py validate --level full
```

Full validation expects Node dependencies to be installed and includes the application lint/build.

## Seed Study Content

The first reusable study pack captures fraction-comparison mental models: landmark comparisons,
gap-from-one reasoning, residuals, common-numerator scaling, and an exact cross-multiplication fallback.
See [`docs/mental-math/FRACTION_COMPARISON.md`](docs/mental-math/FRACTION_COMPARISON.md) and
[`content/mental-math/fraction-comparison.v1.json`](content/mental-math/fraction-comparison.v1.json).

Validate that seed content with:

```bash
python scripts/validate-mental-math-content.py
```

## Reward System

Daily gift rewards (for example, GIFs) use correct local-day rules instead of a rolling 24-hour cooldown.
The sender allowance resets at 00:00 of the next sender local day, so a send at 23:59 never pushes the next
send to 23:59 the next day. Each recipient claim window runs through the end of the recipient's next local
day, so companions keep more than 24 hours to accept. Rewards are motivational state only; they never count
as mastery evidence.

Power-ups cover all 24 local hours in four windows (morning, afternoon, evening, night). Every window pays.
A qualifying lesson in any window unlocks a deterministic boost for the next window: 1.5x after one window,
2x after two windows, and 3x after three or more distinct windows that day. There are no random odds, boosts
do not stack, and unused boosts never expire.

See [`docs/REWARD_SYSTEM.md`](docs/REWARD_SYSTEM.md) and
[`content/rewards/daily-gift-reward.v1.json`](content/rewards/daily-gift-reward.v1.json).

```bash
python scripts/reward-system.py validate-contract
python scripts/reward-system.py status --at 2026-12-20T23:59:00-05:00 --offset -300
python scripts/reward-system.py power-up-status --at 2026-12-20T08:00:00-05:00 --offset -300
python scripts/reward-system.py complete-lesson --at 2026-12-20T08:00:00-05:00 --offset -300 --output PATH_TO_STATE.json
python scripts/validate-reward-system.py
python tests/test_reward_system.py
```

## Upstream MoonWake Skill Adapters

StudySyndicate carries thin project skill adapters that look upstream at the MoonWake repository instead of
copying its skills. The pin lives in
[`harness/upstream/moonwake-skills.v1.json`](harness/upstream/moonwake-skills.v1.json); adapters live in
`.agents/skills/<name>/SKILL.md` and `.claude/commands/<name>.md`. The `/twelfth-gear` and `/12th-gear`
shortcuts resolve to MoonWake's canonical `skills/twelfth-gear/SKILL.md` at the pinned commit.

```bash
python scripts/upstream-skill.py list
python scripts/upstream-skill.py show twelfth-gear
python scripts/upstream-skill.py verify twelfth-gear
python scripts/upstream-skill.py sync
python scripts/validate-upstream-skills.py
python tests/test_upstream_skills.py
```

Canonical skill text stays in MoonWake. MoonWake-owned helper scripts and receipts exist only in a MoonWake
checkout; an adapter or invocation is not proof that a workflow ran.

## UI Principles

- Keep primary actions obvious and close to the current study context.
- Recite the premise before context-dependent questions or code.
- Make study mode and runner capability visible; never imply mastery or execution from appearance alone.
- Favor calm, task-oriented screens over decorative chrome.
- Use compact dashboards that expose progress, weak areas, and next actions without requiring navigation.
- Preserve a plain-text fallback even when richer editors or language services are introduced.
- Drag-and-drop may change presentation, never source authority, grading, or runner semantics.
- Let media presentation be context-sensitive: audio-first, visual-first, multimodal, or text fallback.
- Design empty states as setup guides so the first study loop is clear.

## Repository Hygiene

Keep the default branch clean and avoid committing generated artifacts, dependency folders, local
environment files, editor-specific state, user media bundles, or local study attempts. In particular,
`node_modules/`, `dist/`, `local-study-exports/`, and `media-bundles/` remain machine-local/generated.

## Repository Files

Key operational/application paths include:

- `package.json` — browser app scripts and dependencies.
- `src/App.tsx` — Practice Workbench shell and draggable panel surface.
- `src/components/PracticeModal.tsx` — target/facet/language/mode session configuration.
- `src/practice/` — UI practice catalog, capability registry binding, execution outcomes, and types.
- `harness/practice-workbench.v1.json` — canonical language/runner/UI capability contract.
- `harness/workflows/PRACTICE_WORKBENCH.md` — workbench operating workflow.
- `harness/skills/runner-adapter/SKILL.md` — bounded procedure for adding execution adapters.
- `scripts/validate-practice-workbench.py` — cross-file workbench validator.
- `tests/test_practice_workbench_contract.py` — language/runner/modal/drag-drop contract tests.
- `docs/DOMAIN_MODEL.md` / `src/domain/factored.ts` — factored study-domain authority.
- `content/learning/source-import.v1.json` / `scripts/source-ingest-youtube.py` — external source normalization and YouTube adapter boundary.
- `docs/MULTIMODAL_MEDIA.md` / `content/media/multimodal-media-contract.v1.json` — media authority.
- `docs/PMP_STUDY_SYSTEM.md` / `content/pmp/mvp-spec.v1.json` — PMP study-system authority.
- `docs/software/SQL_RUST_FOUNDATIONS.md` / `content/software/sql-rust-foundations.v1.json` — SQL/Rust authority.
- `docs/software/ARRAYS_MASTERY.md` / `content/software/arrays-mastery.v1.json` — arrays authority.
- `harness/problems/two-sum.v1.json` — canonical premise-first Two Sum packet.
- `.ai/WORK_QUEUE.md` — deterministic repository coordination frontier.
- `docs/REWARD_SYSTEM.md` / `content/rewards/daily-gift-reward.v1.json` / `scripts/reward-system.py` — daily gift reward-system authority and engine.
- `harness/upstream/moonwake-skills.v1.json` / `scripts/upstream-skill.py` — pinned MoonWake upstream skill adapters and resolver.

## License

This project is licensed under the [MIT License](LICENSE).
