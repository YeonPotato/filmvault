# filmvault — Decision Registry

> **Status:** authoritative index of architecture decisions. Each entry has a stable ID (`A##`) that is the **only** form by which other documents / commits / code comments reference the decision.
>
> **Referencing contract:** other surfaces link by ID — e.g., `Verified by: A07`, `see A01`, `# filmvault: A11` — and never restate the decision body. If you need to update a decision, amend it here and bump the revision note; other surfaces pick it up by ID.
>
> **See also:**
> - [PDR.md](PDR.md) — product definition
> - [architecture.md](architecture.md) — how it is built
> - [research.md](research.md) — scientific basis + citations
> - [`~/.claude/CLAUDE.md`](../CLAUDE.md) § *Single Source per Decision*

---

## Status legend

- **Accepted** — committed; code implements or will implement.
- **Superseded by A##** — replaced; kept for history.
- **Provisional** — accepted for v1 but flagged for re-evaluation (linked R-question).

---

## Index

| ID  | Title                                                         | Status     | Traces to                        |
|-----|---------------------------------------------------------------|------------|----------------------------------|
| A01 | AV1 encoder is SVT-AV1 exclusively                            | Accepted   | research §1.1                    |
| A02 | Lossless target is FFV1 v3 in Matroska                        | Accepted   | research §1.4, §3.4.5           |
| A03 | Quality floors: VMAF NEG primary + SSIMULACRA2 + XPSNR       | Accepted   | research §1.3                    |
| A04 | Per-scene driver is Av1an (with ab-av1 as `--fast` fallback) | Provisional (R2) | research §1.2              |
| A05 | FGS default-on for live action, off for clean animation       | Provisional (R4) | research §1.1              |
| A06 | Two-pass visual certification on by default for high/balanced | Accepted   | research §1.7                    |
| A07 | FGS metric mode is denoised-reference; recorded in manifest   | Provisional (R1) | research §1.1, §1.7        |
| A08 | Always write complete CICP triplet on every output            | Accepted   | research §2.7.1                  |
| A09 | Refuse re-encode of log-flagged cinema footage without ack    | Accepted   | research §2.7.2                  |
| A10 | Dolby Vision is passthrough only; filmvault never originates  | Accepted   | research §2.3.3, §2.7.6          |
| A11 | MHL writer is `ascmhl` subprocess; BLAKE3 via parallel sidecar | Accepted  | research §3.2.1, §3.3            |
| A12 | Cloud upload is rclone subprocess; no SDK integration         | Accepted   | research §3.2.2                  |
| A13 | Verified copy uses filmvault's own BLAKE3 + fsync + cold-read | Accepted   | research §3.2.3, §3.5.1, §3.5.2 |
| A14 | Re-hash source after write to detect source-side drift        | Accepted   | research §3.1.1, §3.5.1          |
| A15 | Multi-destination cascading write + independent-session verify | Accepted  | research §3.5.3, §3.6.3          |
| A16 | Resumable `.filmvault-state.json` checkpoint every N files    | Accepted   | research §3.5.5                  |
| A17 | Manifest v1 is vendor-neutral JSON; archive survives filmvault | Accepted  | research §3.7.1                  |
| A18 | Archive folder always contains README.txt with verify recipe  | Accepted   | research §3.7.1                  |
| A19 | HDR→SDR tonemap is opt-in (`--tonemap`); default preserve-HDR | Accepted   | research §2.7.2                  |
| A20 | `lossless` profile is stream-copy or FFV1; never touches CICP | Accepted   | research §2.7.4                  |

---

## Decisions

### A01 — AV1 encoder is SVT-AV1 exclusively

**Accepted 2026-04-15.**

filmvault targets **SVT-AV1** as its only AV1 encoder. `libaom-av1` and `rav1e` are not supported paths in v1.

- **Why:** SVT-AV1 is mainline, has the cleanest FGS CLI (`--film-grain N`), is fast enough for archival-scale one-shot encodes, and is the basis of Netflix's production deployment. libaom's FGS requires an external grain table (two-pass workflow, friction). rav1e's photon-noise model is conceptually different and splits the testing surface.
- **What breaks on change:** every profile template in `src/filmvault/profiles.py` assumes SVT-AV1 flag grammar; `filmvault.external.ffmpeg()` version checks the `libsvtav1` minimum; the test corpus is calibrated against SVT-AV1 3.x outputs.
- **Revisit when:** AV2 reference encoder becomes practical (est. 2027+), or SVT-AV1 is deprecated upstream.

### A02 — Lossless target is FFV1 v3 in Matroska

**Accepted 2026-04-15.**

The `lossless` profile produces FFV1 v3 in MKV with `slicecrc=1`, `coder=1`, `context=1`, `g=1`, `slices=24`.

- **Why:** Library of Congress "Preferred Format" status since Dec 2023. RFC 9043. Decodable from every mainline ffmpeg since ~2003. Slicewise CRC makes bit rot *detectable*, not silently decoded.
- **Alternatives rejected:** H.265 lossless (MPEG-LA patent surface), AV1 lossless (SVT-AV1 3.0 shipped it but no archival institution has committed — revisit in Phase 2, see R5), ProRes 4444 XQ (not lossless; ~5:1 visually lossless only), JPEG 2000 MXF (slower, larger, FFV1 has overtaken institutional adoption).
- **What breaks on change:** archive folder layout, `manifest.json.clips[].archive_encoded_path` extension, long-term decode compatibility assumptions in README templates.

### A03 — Quality floors: VMAF NEG primary, SSIMULACRA2 secondary, XPSNR tertiary

**Accepted 2026-04-15.**

Per-profile quality contract:

| Profile      | VMAF NEG ≥ | SSIMULACRA2 ≥ | XPSNR (recorded) |
|--------------|------------|---------------|-------------------|
| `high`       | 96         | 85            | ✓                 |
| `balanced`   | 93         | 80            | ✓                 |
| `aggressive` | 88         | 75            | ✓                 |
| `lossless`   | n/a (bit-identical) | n/a     | ✓ (sanity)        |

- **Why:** single-metric bets break. Netflix shifted to multi-metric with NEG after VMAF-hacking work surfaced. VMAF NEG drives CRF search (widely understood, hacking-resistant). SSIMULACRA2 co-certifies — large VMAF↔SSIMU2 divergence flags sharpening / upscaling artifacts. XPSNR is recorded for future forensics without being a gate.
- **Thresholds justified by:** Cloudinary SSIMU2 spec (80 = "not noticeable in side-by-side"); industry VMAF consensus (95+ broadcaster-grade, 93 very good streaming, 88 acceptable).
- **What breaks on change:** every cert line in `manifest.json.clips[].certification`; CI corpus pass/fail thresholds; README profile table copy.

### A04 — Per-scene driver is Av1an (with ab-av1 as `--fast` fallback)

**Provisional 2026-04-15 — revisit after R2.**

`high` and `balanced` profiles use Av1an for per-scene target-quality CRF search. `--fast` flag falls back to ab-av1 whole-file search. `aggressive` and `lossless` bypass per-scene (no benefit).

- **Why:** Netflix Dynamic Optimizer reports 15–25 % BD-rate savings on multi-shot content; Av1an is the open-source Dynamic-Optimizer-shaped tool. Cost is ~2–4× encode time — acceptable for one-shot archival.
- **Provisional because:** Av1an's wins are published on streaming ladders. The gap against a well-tuned whole-file CRF for archival one-shot encodes is unmeasured on our corpus. R2 resolves before v1.0.
- **What breaks on change:** `compress` command orchestration; external tool requirement (`av1an` binary on PATH); per-scene metric aggregation in manifest.

### A05 — FGS default-on for live action, off for clean animation

**Provisional 2026-04-15 — revisit after R4.**

SVT-AV1 `--film-grain=8` for live-action, `=4` for animation with intentional grain, `=0` for clean CGI / flat cartoon. Scanner emits a classification hint; `compress` honours it.

- **Why:** Netflix reports 66 % bitrate reduction for grainy filmic content; on clean digital source the FGS win collapses to 0–5 % and synthesized grain becomes an artifact. Per-SVT-AV1 FGS appendix recommendations.
- **Provisional because:** the animation classifier (R4) is not yet implemented. Until then, `compress` defaults conservatively to `=8` unless user overrides via `--no-fgs` or `--film-grain N`.
- **What breaks on change:** profile templates; FGS metric-mode calibration (A07 depends on whether FGS was on).

### A06 — Two-pass visual certification on by default for `high` and `balanced`

**Accepted 2026-04-15.**

For `high` and `balanced`: after encode, decode back to raw, compute VMAF-NEG + SSIMULACRA2 + XPSNR against source (or denoised-reference per A07), retry with CRF -= 2 up to 2× if below floor. Write all scores + sampled frame indices + final CRF to `manifest.json.clips[].certification`.

- **Why:** this is filmvault's *differentiator*. No commercial tool certifies the output. Certification is the only thing that makes "verify before delete" (CLAUDE.md design principle 2) actually meaningful.
- **Cost:** 15–40 % of encode time; retry rate < 5 % expected once CRF search is tuned.
- **Disabled for:** `lossless` (bit-identical, no metric needed), `aggressive` (contract explicitly does not promise visual fidelity beyond the floor; user opted in to review-quality).
- **What breaks on change:** `manifest.json` schema (certification block); encoder retry loop in `compress`; test corpus acceptance thresholds.

### A07 — FGS metric mode is denoised-reference

**Provisional 2026-04-15 — revisit after R1.**

When FGS is on, the two-pass certification loop computes VMAF / SSIMU2 against the **denoised intermediate** (not the raw source). The `manifest.json.clips[].certification.fgs_metric_mode` field records this as `"denoised_reference"`.

- **Why:** FGS decodes *different* grain than source grain. Running VMAF naively on FGS output systematically underscores the encode. Denoised-reference is cleaner than "FGS-off for measurement" but adds a denoise pass to the pipeline.
- **Provisional because:** R1 is to empirically pick between denoised-reference and FGS-off-for-measurement on real grainy corpus (35 mm scan, ISO 6400 digital, Ronin 4D ProRes). v1.0 ships with whichever wins.
- **What breaks on change:** the `fgs_metric_mode` enum in manifest v1; whether the denoise intermediate is persisted or regenerated.

### A08 — Always write complete CICP triplet on every output

**Accepted 2026-04-15.**

Every re-encoded output carries explicit `color_primaries`, `color_trc`, `colorspace`, `color_range` flags on the ffmpeg command line **and** mirrored in the encoder's own param string (`-svtav1-params color-primaries=...` / `-x265-params colorprim=...`). MDCV and MaxCLL are re-injected explicitly; ffmpeg does not auto-forward them on re-encode.

- **Why:** unflagged output (`color_primaries=unspecified` etc.) triggers player-dependent guessing. BT.601 SD re-encoded without flags and viewed in a BT.709-guessing player shifts flesh tones green. BT.2020 HDR unflagged is catastrophic.
- **What breaks on change:** every profile's ffmpeg template; the `color` module's pre/post-encode diff assertion; manifest's `clips[].color` block.

### A09 — Refuse re-encode of log-flagged cinema footage without explicit ack

**Accepted 2026-04-15.**

When the scanner detects (camera Make/Model matches a known log-capable cinema body) AND (container NCLC = 1/1/1 Rec.709), filmvault **refuses** any re-encode path until the user passes `--source-is-log <curve>` or `--assume-rec709` explicitly.

- **Why:** every log curve (S-Log3, V-Log, N-Log, Canon Log 2/3, LogC3/4, RED Log3G10) is invisibly mis-flagged at the container level. Re-encoding log material as if it were Rec.709 bakes the wrong tonality in and is **irrecoverable after the source is deleted**.
- **What breaks on change:** `scan`'s camera-model database; `compress`'s refusal path; new CLI flag surface.

### A10 — Dolby Vision is passthrough only; filmvault never originates

**Accepted 2026-04-15.**

filmvault can stream-copy Dolby Vision RPU metadata via `dovi_tool`. It **never generates** new Dolby Vision RPU. Source DV Profile 5 re-encodes are refused; Profile 7/8.1/8.4 re-encodes extract RPU, re-encode base layer, re-inject RPU (three-step pipeline). On an AV1 output path, DV Profile 10 is flagged provisional and prefers HEVC.

- **Why:** DV is proprietary; MIT licensing prevents origination. The March 2026 Dolby-vs-Snapchat AV1 lawsuit adds uncertainty to AV1 DV distribution even for passthrough.
- **What breaks on change:** compliance/licensing posture; the DV source-type matrix in research.md §2.7.6.

### A11 — MHL writer is `ascmhl` subprocess; BLAKE3 via parallel sidecar

**Accepted 2026-04-15.**

For ASC MHL v2 XML with xxh128 / C4 / MD5 / SHA1, filmvault calls `ascmhl` as a subprocess. For BLAKE3, filmvault writes a **parallel sidecar** XML (e.g., `asc-mhl/0001_ingest.blake3.xml`) in the same schema but with the BLAKE3 hash function, until the ASC MHL XSD is extended to accept it. Upstream PR to `ascmitc/mhl` is planned (R16).

- **Why:** ASC MHL v2 XSD allows md5/sha1/xxh64/xxh3/xxh128/c4 only. BLAKE3 is not in spec. Not-writing-BLAKE3 means giving up filmvault's hashing advantage; writing-BLAKE3-as-non-standard-MHL breaks interop with Silverstack / OffShoot / ShotPut Pro / YoYotta. Dual-write is the only path that gives both.
- **What breaks on change:** `manifest.py` MHL wiring; subprocess dependency list; upstream-PR expectation.

### A12 — Cloud upload is rclone subprocess; no SDK integration

**Accepted 2026-04-15. Activates Phase 2.**

All cloud upload (S3 Glacier, B2, Wasabi, etc.) goes through `rclone` invoked as a subprocess. filmvault does not integrate any cloud SDK directly.

- **Why:** rclone handles ~70 backends with one auth surface, has `bisync` with checksum compare, and is battle-tested. Reimplementing is anti-value.
- **What breaks on change:** the `upload` command; rclone version requirement (1.65+ for additional-checksum S3).

### A13 — Verified copy uses filmvault's own BLAKE3 + fsync + cold-read engine

**Accepted 2026-04-15.**

filmvault does **not** delegate verified copying to `rsync --checksum` or `robocopy /V`. It uses its own read-write-readback engine: write → `fsync` → reopen with `O_DIRECT` (Linux) / `F_NOCACHE` (macOS) / `FILE_FLAG_NO_BUFFERING` (Windows) → hash cold-read with BLAKE3 → compare.

- **Why:** rsync's `--checksum` is a pre-transfer compare only; rsync has documented large-file corruption modes (Gentoo / TrueNAS threads). Naive hash-after-write hits page cache, not disk. Cold-read is the only defense against silent RAM/cable corruption mid-copy.
- **What breaks on change:** `external.py` boundary (rsync still used for orchestration of parallel writes, but not as the verification authority); `checksum.py` cold-read primitives; cross-platform `os.open` flag wrapper.

### A14 — Re-hash source after write to detect source-side drift

**Accepted 2026-04-15.**

After destination verification passes, filmvault re-reads the **source** and re-hashes it. If the source hash changed vs the hash computed at read time, the copy is flagged suspicious — the source was mutating during the copy.

- **Why:** Pomfort Silverstack's "source verification during copy" model, proven in practice. Catches bad SATA cables, flaky card readers, source drives on the edge of failure. A 10-line implementation cost for a major correctness improvement.
- **What breaks on change:** `verify.py` re-hash flow; the "safe to format" signal semantics.

### A15 — Multi-destination cascading write + independent-session verify

**Accepted 2026-04-15. Activates Phase 1.5 (`offload` mode).**

One source read pass → N parallel destination writes → N + 1 verifications (one per destination, plus a re-hash of source per A14). "Safe to delete source" requires that verification ran in a **separate session** from the write (so transient RAM/cable faults don't pollute both the write and the verify with the same wrong bytes).

- **Why:** Hedge's cascading-transfer pattern, plus a defense against the Toy Story 2 anti-pattern (both copies corrupt identically because source was corrupt in RAM).
- **What breaks on change:** `offload` command data flow; session-boundary semantics in `safe-delete`.

### A16 — Resumable `.filmvault-state.json` checkpoint every N files

**Accepted 2026-04-15.**

filmvault writes a `.filmvault-state.json` in the destination folder after every N files or every chunk-size threshold. On crash / Ctrl-C, re-running resumes from the last checkpoint without re-reading the source card.

- **Why:** ShotPut Pro's documented session-loss weakness. Re-running from scratch wears source media and burns verification time.
- **N default:** every 5 files or every 5 GB written, whichever comes first. Tuneable via `--checkpoint-every`.
- **What breaks on change:** the state-file schema; the resume code path's interaction with `.filmvault/logs/`.

### A17 — Manifest v1 is vendor-neutral JSON; archive survives filmvault disappearing

**Accepted 2026-04-15.**

`manifest.json` is JSON (not protobuf, not sqlite, not a proprietary binary format). Schema version is explicit (`schema_version: 1`). All fields are self-describing — a future reader with only `b3sum`, `ffprobe`, and a text editor must be able to verify the archive without the filmvault binary.

- **Why:** filmvault's target users keep archives for decades. Tying archive legibility to tool availability is the same mistake that killed many proprietary DIT formats.
- **What breaks on change:** every writer / reader of manifest.json; migration strategy for v2.
- **Note:** R16 (manifest schema: JSON Schema validation vs protobuf) is closed in favour of JSON Schema validation of JSON. Protobuf is rejected — not human-readable.

### A18 — Archive folder always contains README.txt with verify recipe

**Accepted 2026-04-15.**

Every archive folder gets a generated `README.txt` containing:

- filmvault version + profile used.
- ffmpeg / SVT-AV1 / libvmaf version strings.
- Exact ffmpeg command used per profile on each clip (with absolute paths redacted).
- Manual verification recipe: `blake3sum raw/*.MOV` and expected hashes.
- Link to the filmvault project.

- **Why:** operationalizes the self-describing-archive promise. An archivist 15 years from now can verify without any filmvault tooling.
- **What breaks on change:** `organize.py` README-template writer; template updates on version bumps.

### A19 — HDR → SDR tonemap is opt-in (`--tonemap`); default is preserve-HDR

**Accepted 2026-04-15.**

No profile — including `aggressive` — automatically tonemaps PQ / HLG to Rec.709. Users must pass `--tonemap` explicitly (or `--allow-sdr-downconvert` for `aggressive` which is also opt-in).

- **Why:** silently tonemapping HDR to SDR destroys the user's grade. This is the same category of failure as silently dropping HDR metadata (A08). A loud refusal is safer than a helpful guess.
- **Exception:** H.265 proxies are always tonemapped to Rec.709 SDR (proxies are editorial reference, not archival). Proxies are clearly marked `proxy=true` in manifest, and deleting source based on proxy verification alone is refused by the code path.
- **What breaks on change:** CLI flag surface; proxy vs archive path split in `compress`.

### A20 — `lossless` profile is stream-copy or FFV1; never touches CICP or HDR metadata

**Accepted 2026-04-15.**

The `lossless` profile takes two forms:

1. **Stream-copy** (`-c:v copy -c:a copy`) when source is already in an archival-compatible container. All CICP, MDCV, CLL, RPU, HDR10+ JSON passes through verbatim.
2. **FFV1 transcode** (A02) when source format is incompatible with long-term archival. Color metadata is set on output to match source exactly.

Either way, the `lossless` contract is: the decoded output is bit-for-bit identical to the decoded source (for stream-copy) or mathematically lossless (for FFV1).

- **Why:** a user choosing `lossless` is signalling "I care most about fidelity, size is secondary." The profile must not make any lossy decisions for them — including color pipeline decisions.
- **Refuses when:** container-level `colr` and stream CICP disagree — user must resolve the container/stream mismatch upstream before filmvault will accept it.
- **What breaks on change:** the `lossless` profile's ffmpeg template; the refusal path for CICP mismatch.

---

## Revision log

- **2026-04-15** — Initial promotion of D1–D20 from `docs/research.md §4` to stable-ID registry. No semantic changes; this is the authoritative location going forward. A04, A05, A07 flagged provisional pending R-questions.
