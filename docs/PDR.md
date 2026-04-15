# filmvault — Product Definition Requirements (PDR)

> **Status:** draft v0.1 — 2026-04-15. Canonical document describing what filmvault is, who it is for, and what "done" looks like for each phase. Living document until v1.0 ships.
>
> **Companion docs:**
> - [architecture.md](architecture.md) — how it is built
> - [research.md](research.md) — why the technical choices were made, with citations
> - [../CLAUDE.md](../CLAUDE.md) — coding conventions + design principles (authoritative for style)
> - [../README.md](../README.md) — user-facing quickstart

---

## 1. Executive summary

filmvault is an open-source (MIT) command-line tool that takes any folder of video files and produces a structured, verified, compressed archive. It is **camera-agnostic**, **verifiable** (BLAKE3 + ASC MHL), **compression-aware** (AV1 with Film Grain Synthesis for archive, H.265 for proxies), and **local-first** (cloud is opt-in).

One tool, three honest modes:

| Mode              | Primary user                         | What the tool optimises for                        |
|-------------------|--------------------------------------|----------------------------------------------------|
| `offload` (Phase 1.5) | On-set DIT, day-of offload           | Speed, fail-safe verified copy, no re-encode       |
| `archive` (Phase 1)   | Solo filmmaker, long-term vault      | Size + verifiability + self-describing archive    |
| `finalize` (Phase 2)  | Post-production, project wrap        | Master-grade proxies, color-safe re-encode, cloud |

No mode pretends to be all three. Each has its own profile defaults, its own failure model, and its own acceptance criteria.

---

## 2. Problem statement

Filmmakers accumulate terabytes of footage across heterogeneous formats, drives, and cameras. The current market options are:

- **Commercial DIT tools** (Silverstack, Hedge, ShotPut Pro, YoYotta): closed, expensive, macOS-centric, GUI-only, camera-specific plugins that lag current camera releases. See [research.md §1](research.md#1-commercial-dit-tool-landscape).
- **Hand-rolled scripts** (rsync + bash): no verification semantics beyond byte equality; no HDR/color preservation guarantees; no MHL output; silent metadata loss on re-encode.
- **Cloud-only services** (Frame.io, LucidLink): good for collaboration, poor for multi-decade archival; high egress fees; single-vendor lock-in.

None of these simultaneously offer:

1. An **any-folder-in, any-destination-out** contract (no mount detection, no proprietary formats).
2. A **scientifically defensible compression pipeline** (per-profile VMAF/SSIMU2 targets; FGS for grainy material; full HDR + log metadata preservation).
3. A **self-describing output** (every archive folder contains enough metadata to be understood without filmvault).
4. A **scriptable CLI** that can be driven by other tools (CI, watch folders, render-farm post-hooks).
5. **MIT license** (no vendor risk, no EOL exposure).

filmvault fills exactly that gap.

---

## 3. Non-goals (what filmvault explicitly is not)

Stating non-goals up front prevents scope creep. These are revisited each phase; promotion to a goal requires an ADR.

- **Not a GUI.** CLI + library only. A separate GUI project may layer on top later; the CLI contract is the canonical interface.
- **Not a real-time playback tool.** Proxies are generated for review, but filmvault does not embed a player.
- **Not a color grading tool.** It preserves color; it does not modify it. No LUT application, no tone-mapping for delivery.
- **Not a collaboration / review platform.** No users, no comments, no sharing. Single-machine, single-operator.
- **Not a filesystem.** It writes to folders. ZFS / Btrfs / LTO management is the user's or a sibling tool's job.
- **Not a camera-RAW transcoder.** Cinema RAW (BRAW, R3D, ARRIRAW) is **copied verified**, never re-encoded to a different master. Proxy generation from RAW uses the vendor SDK via `ffmpeg` wrappers where available; the original RAW is always kept. See [research.md §2.3](research.md#23-cinema-raw-handling).
- **Not a 1:1 clone of Silverstack.** Feature parity is explicitly not a goal. filmvault's value is a different shape, not a cheaper version.

---

## 4. Target users (personas)

Three personas, each with a concrete one-line success outcome.

### 4.1 Yuna — solo documentary filmmaker ("long-term vault")

- Shoots Sony FX3 (XAVC S-I, S-Log3, 10-bit 4:2:2). 1-3 TB per project. Works from a home office on macOS.
- Has an external 8 TB HDD + a NAS. No LTO drive. Uses Backblaze B2 for off-site.
- Knows ffmpeg exists; does not want to learn its flags.
- **Success:** runs `filmvault process ~/Footage/ProjectX --output /Volumes/Vault --profile balanced`, walks away. Comes back to a folder that is 8 % of source size, has been verified byte-for-byte, has an MHL she could hand to another tool, and has proxies she can scrub in Resolve. She deletes the source only after filmvault reports *verified on two distinct destinations*.

### 4.2 Min — on-set DIT ("same-day offload")

- Works freelance on commercial shoots. BMPCC 6K (BRAW), Canon R5C (Canon Log 2), phones for BTS. 500 GB – 4 TB per day.
- Laptop + two USB-C SSDs + client hand-off drive. macOS or Windows.
- Needs speed. A 2-hour offload is acceptable; a 6-hour one is not. Cannot re-shoot the day.
- **Success:** runs `filmvault offload /Volumes/CFexpress --output /Volumes/OffloadA --mirror /Volumes/OffloadB --mhl`. Tool reads once, writes to two destinations, verifies each, emits MHL that client software ingests. Original cards only marked "safe to format" after both mirrors verify. No re-encode, no proxy generation on-set unless explicitly asked.

### 4.3 Jae — post-production archivist ("project finalize")

- Post house, Linux render farm + Windows edit bays. Archives completed projects: ProRes masters, DNxHR dailies, graded HDR10 / Dolby Vision deliverables.
- Needs to compress heavily *without* touching color metadata. If a stream was HDR10, the archive copy must still be tagged HDR10 or the tool must refuse. Ruined grades are unacceptable.
- **Success:** runs `filmvault finalize /projects/TVSpotA --output /archive/2026/Q2 --profile high --verify-roundtrip`. Tool re-encodes to AV1 + FGS, preserves all color primaries / transfer / matrix / mastering-display metadata, computes VMAF/SSIMU2 round-trip against source, refuses to certify any clip that falls below VMAF 96, and writes a per-clip certification into `manifest.json`.

These three personas together define the surface area; anything not serving one of them is a candidate for cut.

---

## 5. Value proposition

Five pillars. Every feature should trace back to one of these.

1. **A folder is the unit of work.** No mount magic, no camera auto-detection, no proprietary project database. The tool takes a path and gives back a path. This is intentionally boring and intentionally composable.
2. **Verifiable by default.** BLAKE3 on every file; ASC MHL sidecar; optional round-trip VMAF/SSIMU2 certification. See [research.md §4](research.md#4-archival-best-practices--verification).
3. **Compression with a published contract.** Each profile (`lossless`, `high`, `balanced`, `aggressive`) publishes a VMAF/SSIMU2 floor and a color-metadata guarantee. The tool refuses to produce an archive that does not meet its own contract.
4. **Self-describing output.** `manifest.json` + MHL XML + embedded codec metadata + a README in every archive folder. The archive is readable without filmvault installed.
5. **Composability over features.** Small Unix-shaped commands that can be pipelined. `scan | jq`, watch-folder wrappers, CI post-commit hooks — all trivial. The tool never demands to be the center of the workflow.

---

## 6. Success criteria (v1.0 acceptance)

v1.0 ships when **all** of the following hold:

- [ ] `scan`, `organize`, `compress`, `verify`, `process` implemented end-to-end.
- [ ] All four compression profiles produce output meeting their published VMAF/SSIMU2 floor on the filmvault test corpus (see §10).
- [ ] Full HDR10 + HLG + BT.2020 + log (S-Log3, V-Log, Canon Log 2/3, LogC3/4) color metadata survives re-encode round-trip on every profile except `aggressive` when `--allow-sdr-downconvert` is passed.
- [ ] `manifest.json` schema v1 frozen; MHL v2 output validated against `ascmhl` reference implementation.
- [ ] BLAKE3 verification parallelised; sustained 1 GB/s on a modern NVMe with AES-NI disabled (BLAKE3 is not AES-based but serves as a floor reference).
- [ ] Cross-platform: macOS 14+, Windows 11, Ubuntu 24.04 LTS all green in CI.
- [ ] Zero data-loss bugs reported across a 4-week external beta with >=5 filmmakers and >=20 TB processed.
- [ ] `docs/PDR.md`, `docs/architecture.md`, `docs/research.md`, `README.md`, `README.ko.md` all current.

v1.0 is explicitly **not**:

- ~~Cloud upload.~~ Phase 2.
- ~~Camera-specific plugins (DJI/RED/Sony metadata extraction).~~ Phase 2.
- ~~Interactive watch-folder mode.~~ Phase 2.
- ~~GUI.~~ Out of scope.

---

## 7. Phased roadmap

Each phase has an exit criterion. No phase starts until the previous one has shipped and been dogfooded.

### Phase 1 — Core archive pipeline (now through 2026-Q3)

**Exit:** `filmvault process <folder> --output <dest> --profile <name>` produces a verified archive folder meeting its profile contract on the test corpus.

- [x] Day 1 — project scaffold (Typer CLI, rich Console, test harness, lint + type gates)
- [x] Day 2 — `scan` (extension-based folder walk + Rich report)
- [ ] Day 3 — `external.py` (ffmpeg / ffprobe / rsync subprocess wrappers + version checks) + ffprobe-based scan upgrade
- [ ] Day 4-5 — `manifest.py` + `checksum.py` (BLAKE3 utils + manifest schema v1)
- [ ] Day 6-7 — `organize` (filename normalization + folder layout + manifest.json write)
- [ ] Day 8-10 — `compress` (ffmpeg wrapper + four profile configs + per-clip VMAF/SSIMU2 round-trip certification)
- [ ] Day 11 — `verify` (re-hash + compare against manifest + MHL validation)
- [ ] Day 12 — `process` composition + end-to-end integration tests
- [ ] Day 13-14 — color pipeline hardening: HDR10, HLG, log formats preserved; test corpus expansion
- [ ] Day 15 — cross-platform CI matrix green; alpha release

### Phase 1.5 — `offload` mode (2026-Q3, slot-in after core)

**Exit:** on-set DIT persona can offload a CFexpress card to two destinations, verify both, emit MHL, in under 2× the time of raw `cp`.

- `offload` command: read-once write-many, no re-encode, no proxy.
- Parallel hash + write pipeline.
- Progress UI (clips/sec, GB/sec, ETA).
- "Safe to format" reporting.

### Phase 2 — Cloud + plugins + color graduation (2026-Q4)

**Exit:** `upload` works; one camera-specific plugin (DJI Ronin 4D timestamp fix) ships as a reference.

- `upload` via rclone (S3, B2, Wasabi). Integrity round-trip (upload -> re-download a sample -> re-hash).
- Plugin system formalised (camera detection → metadata hook → filename hook).
- Dolby Vision profile 5 / 8 support in `finalize` mode (requires `dovi_tool` available on PATH).
- HDR10+ dynamic metadata passthrough.

### Phase 3 — Long tail (2027+)

Things explicitly considered but not committed:

- GUI layer (separate project).
- `restore` command (cloud → local, filter by project, selective decompress).
- Multi-destination cloud redundancy.
- Neural-codec experimentation (DCVC-DC / NVC) in a labs branch. See [research.md §5](research.md#5-emerging-techniques).

---

## 8. Compression profile contracts

The profile contract is the product's central promise. Each profile publishes:

1. The codec + container it will produce.
2. The quality floor it will certify before writing to disk.
3. The color-pipeline guarantee.
4. The approximate size ratio (honest range, not marketing number).
5. The conditions under which the profile refuses to run.

| Profile      | Codec / container | Quality floor                | Color guarantee              | Typical size ratio | Refuses when                                   |
|--------------|-------------------|------------------------------|------------------------------|---------------------|-----------------------------------------------|
| `lossless`   | FFV1 / MKV        | bit-identical (CRC verified) | stream-copy verbatim         | 30–50 % of source  | source has no color tag *and* strict mode on |
| `high`       | AV1 + FGS / MKV   | VMAF >= 96 *and* SSIMU2 >= 85 | full HDR10 + log round-trip  | 10–20 % of source  | round-trip falls below floor after 2 retries |
| `balanced`   | AV1 + FGS / MKV   | VMAF >= 93 *and* SSIMU2 >= 80 | full HDR10 + log round-trip  | 6–12 % of source   | round-trip falls below floor after 2 retries |
| `aggressive` | AV1 / MKV         | VMAF >= 88                   | HDR10 preserved; SDR downconvert requires explicit flag | 3–7 % of source | HDR source without `--allow-sdr-downconvert` |

**Numbers marked "typical" are corpus-dependent placeholders** until the test corpus (§10) is built. Final numbers ship with v1.0 and are cited in [research.md §6](research.md#6-profile-defaults--scientific-basis).

### 8.1 The `--verify-roundtrip` discipline

For `high`, `balanced`, and `aggressive`, filmvault can optionally (default **on** for `high` and `balanced`, **off** for `aggressive`):

1. Encode clip → write to scratch.
2. Decode scratch clip + source clip to synchronized raw frames.
3. Compute VMAF, SSIMU2, and (HDR only) ΔICtCp against source.
4. If below floor: re-encode at higher quality (CRF -= 2), up to 2 retries.
5. If still below floor: refuse, log, surface to user with a *Next:* action.
6. On pass: certify in `manifest.json` with metric values + encoder version + ffmpeg commit hash.

This is the filmvault differentiator. No commercial tool does it by default. See [research.md §1.7](research.md#17-two-pass-visual-verification).

---

## 9. User-journey requirements (what must be true on the CLI)

### 9.1 Error messages

Two lines minimum. Red for fatal, yellow for warning. Always state cause *and* next action. Example:

```
X Could not read /Volumes/Card01/clip-003.MOV — device is unreachable.
  Next: re-seat the card, or run `filmvault scan /Volumes/Card01` again.
```

### 9.2 Destructive actions

Announce reversibility *before* the prompt. Example:

```
! This will delete 247 source files from /Volumes/Card01.
  Undo: not possible. Two verified copies exist at /Vault/A and /Vault/B.
  Proceed? [y/N]
```

### 9.3 One question at a time

Interactive prompts ask one question. No "[a]ll/[n]one/[q]uit/[s]ome" four-way menus without explanation. See [CLAUDE.md §Design principles](../CLAUDE.md).

### 9.4 Progress

For any operation >= 5 seconds, show a rich progress bar with: current item, elapsed, ETA, throughput (GB/s for I/O-bound, clips/s for compute-bound). No silent work.

### 9.5 Dry-run

Every destructive command supports `--dry-run`. The dry-run output is exactly what `--yes` would do, minus the writes.

### 9.6 Machine-readable output

Every command supports `--json` to emit a structured result to stdout. This is the integration contract for watch folders, render-farm hooks, CI.

### 9.7 Logs

All operations log to `~/.filmvault/logs/YYYY-MM-DD.jsonl` with per-clip records. The log is the source of truth for post-hoc debugging; user-facing console is the summary.

---

## 10. Test corpus

filmvault's profile contracts are only meaningful if validated on a corpus that covers its target domain. Phase 1 ships with:

| Bucket                   | Source                                       | Count | Notes                                 |
|--------------------------|----------------------------------------------|-------|---------------------------------------|
| Cinema RAW               | synthetic BRAW + R3D + ARRIRAW samples       | 3     | vendor sample downloads               |
| ProRes / DNxHR           | Blackmagic ProRes samples + DNxHR test clips | 4     | 1080p + UHD, 4:2:2 + 4:4:4            |
| Consumer H.264 / H.265   | GoPro, iPhone ProRes, Sony FX3 XAVC S-I      | 6     | Rec.709 + S-Log3                      |
| HDR10                    | Harmonic / LG HDR10 test masters             | 3     | PQ, BT.2020, mastering metadata       |
| HLG                      | BBC HLG test footage                         | 2     | BT.2100-HLG                           |
| Dolby Vision profile 5   | Dolby sample clips                           | 2     | RPU metadata                          |
| Film grain / high noise  | 35 mm scan + ISO 12800 night footage         | 2     | for FGS validation                    |
| Edge cases               | VFR footage, mixed-framerate, partial files  | 3     | must not crash                        |

Corpus licensing must allow redistribution under CC-BY or similar. Non-redistributable vendor samples are referenced by download URL + checksum in `tests/corpus/MANIFEST.md` and fetched on CI.

---

## 11. Open questions

These are unresolved as of 2026-04-15. Each has a resolution owner + target date.

| # | Question                                                                    | Resolution target |
|---|-----------------------------------------------------------------------------|-------------------|
| Q1 | Should `aggressive` default allow SDR downconvert, or always require flag? | Day 10            |
| Q2 | Is AV1 lossless via SVT-AV1 production-ready in 2026, or stay on FFV1?     | Day 3 (research)  |
| Q3 | XPSNR as a tertiary metric alongside VMAF + SSIMU2, or drop?              | Day 8             |
| Q4 | Plugin system: Python entry points vs config-file-driven?                  | Phase 2 day 1     |
| Q5 | `offload` mode: spawn a sibling command or flag on `process`?              | Phase 1.5 day 1   |
| Q6 | Cloud upload: native (S3 SDK) vs always through rclone?                    | Phase 2 day 1     |
| Q7 | Dolby Vision profile 7 / 8.1: attempt, or restrict to profile 5?           | Phase 2           |
| Q8 | Manifest v1 schema: protobuf vs JSON Schema validation?                    | Day 4             |

---

## 12. Risks

| Risk                                                      | Likelihood | Impact   | Mitigation                                                    |
|-----------------------------------------------------------|------------|----------|---------------------------------------------------------------|
| SVT-AV1 FGS output incompatible with common players       | medium     | high     | certify playback on VLC, Resolve, Premiere, QuickTime in CI   |
| VMAF metric drift between libvmaf versions                | high       | medium   | pin libvmaf version in lock; cite version in every manifest   |
| Dolby Vision licensing complication for open-source       | medium     | medium   | profile 5 only (no RPU re-encode); delegate to `dovi_tool`   |
| Windows `robocopy` semantics differ from `rsync`          | high       | medium   | wrap both in `external.py`; integration test per OS          |
| BLAKE3 library ABI break in Python wheel                  | low        | high     | pin `blake3` minor version; include fallback to hashlib BLAKE2b with warning |
| User deletes source before verify completes               | medium     | fatal    | `--safe-delete` is the only delete path; requires two verified mirrors |
| HDR metadata silently dropped by ffmpeg future version    | low        | high     | ffprobe diff assertion in CI; pin ffmpeg major version in docs |

---

## 13. Glossary (plain language)

- **BLAKE3** — modern cryptographic hash, faster than SHA-256 on every platform. Used here for file integrity.
- **FGS** — Film Grain Synthesis. AV1 feature where grain is stripped before encoding and resynthesized on decode. Huge compression win for grainy content.
- **MHL** — Media Hash List (ASC). Industry standard XML sidecar recording per-file hashes. What DIT workflows hand to post.
- **VMAF** — Netflix's perceptual video quality metric. Reference implementation in `libvmaf`.
- **SSIMU2** — structural similarity metric tuned for 2020s content; often complements VMAF.
- **PQ / HLG** — the two HDR transfer functions. PQ is absolute-luminance (cinema), HLG is scene-referred (broadcast).
- **Rec.709 / BT.2020** — color gamut specifications. 709 is HD; 2020 is UHD/HDR.
- **Log** — camera-native transfer curve (S-Log3, V-Log, LogC, etc.). Wide dynamic range at the cost of needing a grade.

---

## 14. Document ownership

- **Canonical:** this file (`docs/PDR.md`).
- **Updates:** a PR touching this file must reference the triggering decision (commit hash, ADR, or issue number) and bump the date at the top.
- **Translation:** Korean mirror lives at `docs/PDR.ko.md` (deferred to Phase 1 exit). Divergence between English and Korean is resolved in favour of English.
