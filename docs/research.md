# filmvault — Research Notes & Citations

> **Status:** draft v0.1 — 2026-04-15. Scientific and industry basis for every non-trivial decision in [PDR.md](PDR.md) and [architecture.md](architecture.md). Written so a contributor can audit a design choice and follow the trail to a primary source.
>
> **House rule:** every factual claim is followed by an inline citation `[Title](URL)`. Claims without citations are either (a) common knowledge, (b) logical consequence of cited claims, or (c) a bug — flag them.

---

## Table of contents

- [1. Modern video compression for archival](#1-modern-video-compression-for-archival)
- [2. HDR and log color-space preservation](#2-hdr-and-log-color-space-preservation)
- [3. Tool landscape and archival best practices](#3-tool-landscape-and-archival-best-practices)
- [4. Synthesized decisions for filmvault](#4-synthesized-decisions-for-filmvault)
- [5. Open research questions](#5-open-research-questions)
- [6. Bibliography (consolidated)](#6-bibliography-consolidated)

---

## 1. Modern video compression for archival

### 1.1 AV1 + Film Grain Synthesis (FGS)

#### How it works

FGS is a two-stage trick. At encode time the source is **denoised**, the smoother residual is compressed (grain is high-entropy noise that wastes bits no matter the codec), and a **parametric model** of the original grain is written into the bitstream as side data. At decode time the bitstream is decoded into a clean picture and the parametric grain is **synthesized and added back** per-frame, per-block. The parametric model is tiny (bytes, not bits-per-pixel). This mechanism was specified for AV1 by [Norkin and Birkbeck at DCC 2018](https://norkin.org/pdf/DCC_2018_AV1_film_grain.pdf), now productized at scale.

The step change for grainy material comes from the fact that grain dominates a traditional codec's bit budget once source quality is high enough. Netflix's [July 2025 production writeup](https://netflixtechblog.com/av1-scale-film-grain-synthesis-the-awakening-ee09cfdff40b) measured one reference title at **8274 kbps (plain AV1) → 2804 kbps (AV1+FGS)** for the same perceived quality — a 66 % reduction purely from moving grain out of the transform coefficients and into a decoder-side PRNG.

#### Encoder support in 2026

| Encoder | FGS encode support | Notes |
|---|---|---|
| **SVT-AV1** | Full, via `--film-grain N` (0–50) | [Appendix-Film-Grain-Synthesis.md](https://gitlab.com/AOMediaCodec/SVT-AV1/-/blob/master/Docs/Appendix-Film-Grain-Synthesis.md). Default denoise pipeline on. Recommended **8 for live-action, 4 for hand-drawn animation** with any grain. |
| **libaom** | Present, via external grain table (`--film-grain-table=`). Harder to drive from a CLI; two-pass workflow. |  |
| **rav1e** | `--photon-noise N` plus `--photon-noise-chroma`. Conceptually similar, uses ISO/photon-count model. |  |

**Decision:** SVT-AV1 is the only sane choice for filmvault. It is mainline, fast enough for archival-scale one-shot encodes, has the cleanest FGS CLI, and Netflix's deployment is built on an SVT-AV1 derivative.

#### Failure modes

- **Visible 32×32 tiling.** AV1 synthesizes grain by selecting 32×32 blocks from a 64×64 template and tiling them. [Norkin's original paper and the AOMedia technical report](https://aomedia.org/docs/CWG-C051o_TR_AOMedia_film_grain_synthesis_technology_v2.pdf) admit that "transitions between 32×32 grain blocks may become visible" on pre-compressed or low-pass-filtered grain; optional overlap is the mitigation.
- **Non-grainy CGI / flat cartoon.** FGS adds noise where none existed. On perfectly clean material the synthesized grain is an artifact, not a restoration. Disable (`--film-grain 0`) for animation with no intentional grain.
- **Detail loss from denoise.** `--film-grain-denoise` (on by default at nonzero grain) removes fine structure with the grain. Test in/out on your actual material; Netflix keeps a human-in-the-loop on hero titles.
- **Metric breakage.** VMAF and SSIMU2 compare pixel-level against the source. The decoded FGS output has *different* grain than the source. Running VMAF naively on FGS output [systematically underscores the encode](https://github.com/alexheretic/ab-av1/issues/139). Options: (a) compute metrics against the denoised-source intermediate, (b) disable FGS while measuring and re-enable for the shipping encode, (c) accept a NEG-style metric penalty and calibrate.

#### Expected size win for filmvault profiles

Public numbers on grainy filmic content converge on **40–70 %** savings vs plain AV1 at matched perceived quality, with ~66 % a common midpoint. On clean digital source the win collapses to 0–5 %. **filmvault should expose FGS as per-profile, default on for `high`/`balanced`/`aggressive`, and auto-disable when the scanner reports source grain below a threshold** (standard deviation of a high-pass residual is a cheap proxy).

### 1.2 Per-shot / per-scene CRF optimization

#### Prior art

Netflix's [Dynamic Optimizer (2018)](https://netflixtechblog.com/dynamic-optimizer-a-perceptual-video-encoding-optimization-framework-e19f1e3a277f) is the canonical reference: split the video at shot boundaries, encode each shot at many (CRF, resolution) points, build the rate–distortion convex hull per shot, then stitch shots along a trellis by equal-Lagrangian-slope. Reported **25 % BD-rate savings** on multi-shot content vs a single fixed CRF. The modern Netflix pipeline extends this to AV1+FGS, as confirmed in their [AV1 at 30 % streaming post](https://netflixtechblog.com/av1-now-powering-30-of-netflix-streaming-02f592242d80).

#### Open-source tooling

- **[ab-av1](https://github.com/alexheretic/ab-av1)** (v0.11.2, Mar 2026). Not per-shot. Does a sample-based binary CRF search against a VMAF target for the *whole file*. Fast, practical, the right tool for a single-CRF profile.
- **[Av1an](https://rust-av.github.io/Av1an/Features/TargetQuality.html)**. Scene-detects via `av-scenechange`, chunks, encodes per chunk with per-chunk target-quality CRF search. Open-source Dynamic-Optimizer-shaped tool. Supports SVT-AV1, rav1e, libaom, x265; supports VMAF, SSIMU2, XPSNR as targets.
- Segment-based uniform CRF (split every N seconds, re-encode) is a poor man's version. **Avoid**: bitrate flapping at segment boundaries on I-frame re-alignment.

#### Cost reality

Per-shot adds roughly **2–4×** encode time over single-pass single-CRF (sample encodes + one final pass), but filmvault is explicitly one-shot-read-many. A 3× encode-time hit for a 15–25 % size win on multi-shot content is worth it for archival. For `lossless` it is meaningless (FFV1 is intra-only, no rate control). For `aggressive` the marginal win is smaller because the encoder is already giving up fidelity.

**Decision:** filmvault's `balanced` and `high` profiles use **Av1an per-scene** internally, with a `--fast` flag that falls back to ab-av1 whole-file search. Users do not need to know Av1an exists.

### 1.3 Quality metrics

#### The four that matter in 2026

| Metric | What it is | Best at | Breaks on |
|---|---|---|---|
| **VMAF (standard 0.6.1)** | ML fusion of VIF/ADM/motion, trained on Netflix subjective data | HD/UHD natural content, codec comparisons | Sharpened/contrast-boosted content (overscores), [cartoons](https://github.com/Netflix/vmaf), upscaled content, FGS-decoded output |
| **VMAF NEG** | Same, with enhancement-gain component removed | Content that may have been sharpened | Still [hackable via gamma + unsharp ~24 %](https://www.researchgate.net/publication/353170948); not a silver bullet |
| **SSIMULACRA2** | Multi-scale SSIM in XYB color space + asymmetric artifact maps | Medium-to-low fidelity comparisons, images, AV1/AVIF tuning | Frame-only by default; temporal artifacts invisible; slow without GPU impl |
| **XPSNR** | Perceptually-weighted PSNR, Fraunhofer | Video-native (uses temporal), UHD VVC/AV1, near-realtime | Not as strong as VMAF on HD; less tuning data; less tooling |

#### Thresholds that mean something

[Cloudinary's SSIMULACRA2 spec](https://github.com/cloudinary/ssimulacra2): **90+ = "cannot distinguish from original at 1:1"**, 80+ = "distortion not noticeable in side-by-side" (treated as visually lossless for video), 70–90 high, 50–70 medium. For video a common rule of thumb lowers visually-lossless to ~80 due to temporal masking ([Codec Wiki SSIMU2](https://wiki.x266.mov/docs/metrics/SSIMULACRA2)).

VMAF thresholds in industry use: **95+ = broadcaster-grade / transparent**, 93 = very good streaming, 88 = acceptable streaming, < 80 = visible degradation.

#### filmvault certification strategy

Don't bet on one metric. Netflix themselves [shifted toward multi-metric with NEG](https://netflixtechblog.com/toward-a-better-quality-metric-for-the-video-community-7ed94e752a30) after VMAF-hacking work surfaced. The [2025 ISO/IEC SC29/AG5 evaluations](https://arxiv.org/html/2406.13712v1) confirm VMAF and XPSNR now rank similarly for VVC UHD, and SSIMU2 wins on low-to-mid fidelity compares.

1. Drive CRF search with **VMAF NEG** (widely understood, industry-aligned, hackability partially mitigated).
2. **Verify** with **SSIMULACRA2** on a frame sample. A large divergence between the two flags sharpening/upscaling artifacts that VMAF alone hides.
3. Record both scores plus XPSNR in the manifest so archives remain legible if one metric falls out of favor.
4. Profile targets are **VMAF NEG** thresholds (96 / 93 / 88), not standard VMAF. State this in the profile docs.

### 1.4 Truly lossless codecs for archival

#### FFV1 v3 in Matroska

The only credible answer. [RFC 9043](https://www.loc.gov/preservation/digital/formats/fdd/fdd000341.shtml) specifies FFV1 v3. Library of Congress **upgraded FFV1 / MKV to "Preferred Format"** in December 2023, codifying what archives had already been doing: [BFI, Cinémathèque Française, NYPL, British Library, meemoo, Austrian Mediathek, Indiana University](https://blogs.loc.gov/thesignal/2023/12/embracing-ffv1-matroska-container-preferred/).

Critical v3 features:

- **Slicewise CRC** (`slicecrc=1`) — every slice carries a CRC, so bit-rot is *detectable*, not silently decoded into a corrupted frame.
- **Multithreaded encode/decode via slices** — parallelism without intra-frame dependency hazards.
- **Intra-only** with `-g 1` — every frame seekable, no GOP corruption cascade.
- **Embedded framemd5 / MKV attachments** for external fixity.

#### Alternatives and why they lose

| Candidate | Status for filmvault |
|---|---|
| **Huffyuv** | Legacy, no integrity primitives, no standardization body. Reject. |
| **H.265 lossless** (`-x265-params lossless=1`) | Works, but lossless HEVC is an uncommon decode path and MPEG-LA patent surface is nonzero. Not an archival language. |
| **AV1 lossless** | [SVT-AV1 v3.0 (March 2025) added lossless support](http://aomedia.org/blog%20posts/SVT-AV1-V3_0-is-Now-Available/) via `-svtav1-params lossless=1`. **Too new** for archival commitment. No archive institution uses it. Promising for filmvault v2; not v1. |
| **ProRes 4444 XQ** | [Not lossless — ~5:1 visually lossless](https://www.gammaraydigital.com/blog/prores-or-how-we-learned-stop-worrying-and-love-compression). Vendor-controlled. Reject for `lossless`; acceptable as input source. |
| **JPEG 2000 / J2K MXF** | Slower encode/decode, larger files; FFV1 has caught up and overtaken institutional adoption. |

FFV1 is in mainline FFmpeg and decodable from every FFmpeg version since ~0.4.9 (2003). IETF RFC, not a corporate spec. A 50-year bet that FFmpeg-or-successor still decodes FFV1 is the strongest available bet. ProRes depends on Apple; H.265 depends on MPEG-LA; AV1 depends on AOMedia (reasonable but shorter track record).

### 1.5 Emerging techniques (do not ship in v1)

#### Neural codecs

[**DCVC-RT (CVPR 2025)**](https://arxiv.org/abs/2502.20762) is the headline: 100+ fps 1080p encode/decode, 21 % bitrate reduction vs H.266 VTM, rate-controllable via QP in a single model. The decode side *requires the same neural network weights* used to encode. **This is the disqualifier for archival:** an archive must be decodable 25 years from now against a specification, not against a `.pth` file and a PyTorch version. Revisit when (if) a neural codec is ISO-standardized with a frozen reference decoder. [GIViC (Bristol, 2025)](https://www.simalabs.ai/resources/real-time-neural-codecs-2025-dcvc-rt-givic-4k-simabit-workflows) shares the same deployment-risk profile.

#### LCEVC (MPEG-5 Part 2)

[V-Nova maintains the reference LCEVCdec (BSD-3) and an FFmpeg encoder bridge](https://docs.v-nova.com/technologies/mpeg-5.lcevc). [Encoder licensing (August 2025)](https://v-nova.com/lcevc-enhanced-video/lcevc-video-sdk/) is non-free for commercial use. LCEVC is an **enhancement layer over another codec** — it makes AV1 or HEVC smaller at a given quality, does not replace either. Useful for streaming; irrelevant for an archival master because you would still need the base layer, and archivists prefer single-layer bitstreams.

#### VVC / H.266

[Fraunhofer VVenC](https://github.com/fraunhoferhhi/vvenc) is real, mainline, and produces **~33 % better compression than HEVC and ~25 % better than AV1 at UHD** on standardized tests. But encode complexity is 10–20× HEVC, MPEG-LA-class patent pool licensing terms apply, browser support is negligible, and [hardware decode shipped only in late 2024 (Intel Lunar Lake, MediaTek Pentonic)](https://en.wikipedia.org/wiki/Versatile_Video_Coding). For filmvault the royalty-free constraint alone rules it out as a default archive format. Monitor.

#### AV2

[AOMedia released the AV2 draft spec in early 2026](https://www.cnx-software.com/2026/02/03/aomedia-av2-video-codec-draft-specification-release-and-a-quick-try-at-the-reference-implementation/), claiming **~38–40 % bitrate reduction over AV1** at matched quality plus improved lossless and FGS and native 4:2:2 / 4:4:4. Reference encoder is slow; production encoders 12–24 months out; hardware decode 2027-plus. AV2 is filmvault v2's headline profile, not v1's.

### 1.6 Profile defaults & scientific basis

All commands assume a 10-bit pipeline (`yuv420p10le`) with preserved BT.709 / BT.2020 color metadata. All archive copies are in Matroska. Commands are *starting points*, not final flag sets — they are driven through `filmvault.external.ffmpeg()` with explicit color flags per the [ASWF Encoding Guidelines](https://academysoftwarefoundation.github.io/EncodingGuidelines/EncodeAv1.html).

#### `lossless` — FFV1 v3 / MKV

```
ffmpeg -i <in> -map 0 -dn \
  -c:v ffv1 -level 3 -coder 1 -context 1 -g 1 \
  -slices 24 -slicecrc 1 \
  -c:a flac -compression_level 8 \
  -f matroska <out>.mkv
```

Flags justified by [AMIA's ffmprovisr recipes](https://amiaopensource.github.io/ffmprovisr/) and [Library of Congress RFS 2024–2025](https://www.loc.gov/preservation/resources/rfs/RFS%202024-2025.pdf).

#### `high` — AV1 / MKV, VMAF-NEG ≥ 96

```
ffmpeg -i <in> -c:v libsvtav1 -pix_fmt yuv420p10le \
  -preset 4 -crf 20 \
  -svtav1-params tune=0:film-grain=8:film-grain-denoise=0:enable-qm=1:qm-min=0 \
  -c:a libopus -b:a 192k -f matroska <out>.mkv
```

Driven by Av1an per-scene with VMAF-NEG target 96. Preset 4 per the [SVT-AV1 preset analysis](https://wiki.x266.mov/blog/svt-av1-fourth-deep-dive-p1). `tune=0` is subjective-quality tune (PSY updates merged from [svt-av1-psy](https://github.com/BlueSwordM/svt-av1-psyex) into mainline v3.0). `film-grain=8` per [SVT-AV1 FGS appendix](https://gitlab.com/AOMediaCodec/SVT-AV1/-/blob/master/Docs/Appendix-Film-Grain-Synthesis.md). `film-grain-denoise=0` preserves detail — filmvault relies on its own denoise-audit step, not the encoder's.

#### `balanced` — AV1 / MKV, VMAF-NEG ≥ 93 (DEFAULT)

```
ffmpeg -i <in> -c:v libsvtav1 -pix_fmt yuv420p10le \
  -preset 6 -crf 28 \
  -svtav1-params tune=0:film-grain=8:enable-qm=1:qm-min=0 \
  -c:a libopus -b:a 160k -f matroska <out>.mkv
```

Per-scene Av1an, VMAF-NEG target 93. Preset 6 at ~20× speed of preset 2 with near-equivalent metric scores per [OTTVerse's preset sweep](https://ottverse.com/analysis-of-svt-av1-presets-and-crf-values/). Av1an will adjust CRF per scene.

#### `aggressive` — AV1 / MKV, VMAF-NEG ≥ 88

```
ffmpeg -i <in> -c:v libsvtav1 -pix_fmt yuv420p10le \
  -preset 8 -crf 34 \
  -svtav1-params tune=0:film-grain=6 \
  -c:a libopus -b:a 128k -f matroska <out>.mkv
```

filmvault's CLI output for this profile must include the phrase *"watchable review copy, not master"* and refuse to run alongside deletion of source unless `high` or `lossless` was also emitted.

#### Animation override

Scanner-classified animation/CGI with low grain: swap `film-grain=8` → `4` (hand-drawn with grain) or `0` (clean CGI). Justified by [SVT-AV1 FGS appendix](https://gitlab.com/AOMediaCodec/SVT-AV1/-/blob/master/Docs/Appendix-Film-Grain-Synthesis.md) and the [Codec Wiki animation deep dive](https://wiki.x266.mov/blog/svt-av1-deep-dive).

### 1.7 Two-pass visual verification (filmvault differentiator)

#### The proposition

filmvault does not trust its own encoder. For every archive copy:

1. Encode source → AV1 archive at target CRF.
2. Decode the archive back to raw.
3. Compute VMAF-NEG + SSIMULACRA2 (sampled) + XPSNR against the **source** (or, when FGS is on, against the pre-FGS-denoised intermediate — see §1.1 failure modes).
4. If any metric falls below its certified profile threshold: re-encode with CRF reduced by 2 and repeat, max 3 attempts.
5. Write all scores + sampled frame indices + final CRF into `manifest.json`.
6. Cross-sign the manifest with BLAKE3 + an ASC MHL entry referencing both source and archive hashes.

#### Cost

Decode + metric cost is small relative to encode. VMAF+NEG on CPU is ~0.3× realtime for 1080p24; SSIMU2 on sampled frames (every 30th) is minutes per hour of material with [a GPU implementation like Vship](https://wiki.x266.mov/blog/turbo-metrics-performance); XPSNR is [near-realtime at 1080p24](https://wiki.x266.mov/docs/metrics/XPSNR). Total verification overhead: **15–40 %** of encode time. Retry rate should be under 5 % once CRF search is tuned.

#### Manifest entry shape

```json
{
  "archive_file": "A001_C003_0714XY_archive.mkv",
  "source_hash_blake3": "9f8c…",
  "archive_hash_blake3": "3b2a…",
  "profile": "balanced",
  "encoder": { "name": "SVT-AV1", "version": "3.0.2", "preset": 6, "crf": 26, "film_grain": 8 },
  "certification": {
    "target_metric": "vmaf_neg",
    "target_value": 93.0,
    "measured": {
      "vmaf_neg": { "mean": 94.3, "p1": 91.7, "frames_sampled": 4312 },
      "ssimulacra2": { "mean": 82.1, "p1": 77.5, "frames_sampled": 144 },
      "xpsnr_y": { "mean": 41.8 }
    },
    "fgs_metric_mode": "denoised_reference",
    "retry_count": 0,
    "certified": true
  },
  "mhl_xml": "A001_C003_0714XY.mhl"
}
```

The `fgs_metric_mode` field is the honest disclosure that FGS-decoded pixels are **not** expected to match source pixels; the metric was computed against the denoised intermediate. This is the point of self-describing output.

This step is filmvault's differentiator against `handbrake`, `ffmpeg` scripts, and `ab-av1` used standalone: **none of them certify the output**, and certification is the only thing that makes "verify before delete" meaningful.

---

## 2. HDR and log color-space preservation

Silent loss of HDR metadata or misinterpretation of a log curve is filmvault's worst failure mode — a user's grade is usually irrecoverable.

### 2.1 Log formats and their color science

Every log curve below is recorded into an otherwise ordinary MP4 / MOV / MKV / MXF container, **usually flagged as Rec.709**. The container almost never carries the actual log curve name. Detection is out-of-band: either the user tells filmvault, or filmvault infers from camera Make/Model metadata via exiftool. The NCLC / `colr` / CICP triplet inside the stream is actively *wrong* for log material in most camera outputs.

#### 2.1.1 Sony S-Log3 / S-Gamut3 / S-Gamut3.Cine

- **Curve**: S-Log3 is a logarithmic transfer function designed by Sony, approximately matching Cineon density response. Paired with S-Gamut3 or S-Gamut3.Cine ([Sony S-Gamut3.Cine / S-Log3 Technical Summary](https://pro.sony/s3/cms-static-content/uploadfile/06/1237494271406.pdf)).
- **Container signalling**: XAVC and MPEG recordings tag the file as "full range" but there is **no in-stream flag identifying S-Log3**. The NCLC atom is typically Rec.709 primaries — a *lie* for the pixel data. Detection relies on exiftool maker-note tags (`Sony:PictureProfile`, `Sony:Gamma`, `Sony:GammaMod`) or the model string ([Sony ExifTool tags](https://exiftool.org/TagNames/Sony.html)).
- **If assumed Rec.709**: flat, milky, greenish, low-contrast. A subsequent re-encode bakes the wrong tonality in. **Recoverable only if the original file is still on disk** — applying the correct S-Log3 → linear → Rec.709 transform on the re-encoded output cannot restore lost highlight/shadow resolution.

#### 2.1.2 Panasonic V-Log / V-Gamut

- **Curve**: V-Log piecewise function with cut point ~0.181; V-Gamut wide RGB primaries with D65 white point ([Panasonic V-Log/V-Gamut Reference Manual](https://pro-av.panasonic.net/en/cinema_camera_varicam_eva/support/pdf/VARICAM_V-Log_V-Gamut.pdf)).
- **Container signalling**: same pattern as Sony. Detection through exiftool (`Panasonic:Gamma`, `Panasonic:PhotoStyle`) or model-string inference.

#### 2.1.3 Nikon N-Log

- **Curve**: Paired with BT.2020 primaries ([N-Log Video Technical Guide](https://download.nikonimglib.com/archive6/sFZ6O00iGRhF06nynV8533WFzX47/TG_N-Log_Edit_(En)01.pdf)).
- **Container signalling**: H.265 10-bit N-Log recordings from Z8/Z9 carry BT.2020 primaries in CICP, but transfer is **not flagged as N-Log** (no such CICP value exists) — usually written as unspecified or BT.709.

#### 2.1.4 Canon Log 2 and Log 3

- **Curves**: C-Log2 higher-DR log (~16 stops, C300 III/C500 II/C70/R5C); C-Log3 gentler (~14 stops). Paired with Cinema Gamut or BT.2020.
- **Container signalling**: XF-AVC and MP4 do not expose the log curve through CICP. Canon writes the curve name into proprietary metadata readable via exiftool (`Canon:CanonLogVersion`).

#### 2.1.5 RED Log3G10 / REDWideGamutRGB

- **Curve**: Log3G10 encodes mid grey at 1/3 and 10 stops above mid grey into normalised 1.0. Paired with REDWideGamutRGB ([RED White Paper on REDWideGamutRGB and Log3G10](https://docs.red.com/955-0187/PDF/915-0187%20Rev-C%20%20%20RED%20OPS,%20White%20Paper%20on%20REDWideGamutRGB%20and%20Log3G10.pdf)).
- **Container signalling**: `.R3D` is a RAW container — filmvault must NOT re-encode RAW. Exported ProRes/DNxHR from RED workflows is also usually tagged Rec.709 even when it carries Log3G10 pixels.

#### 2.1.6 ARRI LogC3 (AWG3) and LogC4 (AWG4)

- **LogC3**: ALEXA Classic / XT / Mini / SXT / LF / 65. **Exposure-index dependent**: the mathematical curve shifts with EI; naive decoding without EI yields a ~1-stop error ([ARRI LogC4 specification](https://www.arri.com/resource/blob/278790/bea879ac0d041a925bed27a096ab3ec2/2022-05-arri-logc4-specification-data.pdf)).
- **LogC4**: ALEXA 35 and newer. EI-independent (major design improvement), 12-bit, paired with AWG4.
- **Container signalling**: ARRI writes curve name + EI into MXF/MOV metadata but not CICP. exiftool surfaces ARRI-specific tags.

#### 2.1.7 The general rule

Every log format above is **invisibly mis-flagged** at the container level. filmvault cannot rely on `color_trc` to tell it the file is log-encoded. It must either:

- Detect log via exiftool maker-note tags + camera model heuristics, OR
- Ask the user to declare the source type before any re-encode, OR
- Refuse to re-encode any file whose `color_trc` is BT.709 *and* whose Make/Model matches a known log-capable cinema camera without explicit user ack.

### 2.2 HDR transfer functions

Unlike log, HDR transfer functions *are* supposed to be flagged in the stream through the CICP triplet defined by [ISO/IEC 23091-2 / ITU-T H.273](https://www.standards.iteh.ai/catalog/standards/iso/59b20967-3cff-4729-b2b5-cd4612a7c5c4/iso-iec-23091-2-2025).

#### 2.2.1 HLG (ARIB STD-B67 / BT.2100 HLG)

- **Standard**: Hybrid Log-Gamma, ARIB STD-B67, ratified inside [ITU-R BT.2100](https://www.itu.int/rec/R-REC-BT.2100). Backward-compatible with SDR gamma by design.
- **ffmpeg CICP**: `color_primaries=bt2020` (9), `color_trc=arib-std-b67` (18), `colorspace=bt2020nc` (9) ([ffmpeg HLG discussion](https://github.com/HandBrake/HandBrake/issues/921)).
- **Metadata requirement**: none — HLG is self-describing.

#### 2.2.2 PQ (SMPTE ST.2084 / BT.2100 PQ)

- **Standard**: Perceptual Quantiser, [SMPTE ST.2084](https://ieeexplore.ieee.org/document/7291452), used by HDR10, HDR10+, Dolby Vision.
- **ffmpeg CICP**: `color_primaries=bt2020` (9), `color_trc=smpte2084` (16), `colorspace=bt2020nc` (9).
- **Metadata requirement**: PQ content *should* carry mastering display + MaxCLL/MaxFALL to be "HDR10" compliant.

#### 2.2.3 "In the stream" vs "told to the decoder"

- AV1: CICP triplet lives in the **Sequence Header OBU** and (for MaxCLL/MDCV) in **Metadata OBUs** ([AV1 HDR10+ specification](https://aomediacodec.github.io/av1-hdr10plus/)).
- HEVC: **VUI parameters (SPS)** for CICP plus **SEI messages** for MDCV and MaxCLL/MaxFALL.
- Containers: MP4 `colr`, Matroska `Colour`. **When container and stream disagree, players disagree about which to trust** — Chrome/Android have historically preferred container; Apple/VLC preferred stream. filmvault must set both consistently.

### 2.3 HDR metadata types

#### 2.3.1 HDR10 static metadata

- **Fields**: MaxCLL (max content light level, cd/m²), MaxFALL (max frame-average light level), mastering display primaries + min/max mastering display luminance.
- **Location**: HEVC SEI (`mastering_display_colour_volume`, `content_light_level`); AV1 `METADATA_TYPE_HDR_MDCV` and `METADATA_TYPE_HDR_CLL` OBUs; MP4 `mdcv` + `clli` boxes.
- **Stream copy**: `ffmpeg -c:v copy` preserves HEVC SEI for HDR10 when remuxing, but container-level `mdcv`/`clli` boxes are only written if ffmpeg sees them in the input container — some transcoders strip them. Safer: `-bsf:v hevc_metadata` or explicitly re-pass `-master_display` / `-max_cll` ([Code Calamity HDR10 guide](https://codecalamity.com/encoding-uhd-4k-hdr10-videos-with-ffmpeg/)).
- **Re-encode**: ffmpeg does **NOT** auto-forward MDCV/CLL metadata into a new encode. Must be read via `ffprobe -show_frames -select_streams v:0 -show_entries frame=side_data` from the first frame and re-injected on the encoder command line.

#### 2.3.2 HDR10+ dynamic metadata

- Per-frame / per-scene tone-mapping hints. SMPTE ST.2094-40.
- **Extraction**: `ffmpeg -i input.mkv -c:v copy -bsf:v hevc_mp4toannexb -f hevc - | hdr10plus_tool extract -o metadata.json -` ([quietvoid/hdr10plus_tool](https://github.com/quietvoid/hdr10plus_tool)).
- **Re-injection**: x265 `--dhdr10-info metadata.json`; SVT-AV1 requires a build with `enable-hdr10plus`, accepts JSON via `hdr10plus-json=...` in `-svtav1-params` ([SVT-AV1 HDR parameter docs](https://github.com/juliobbv-p/svt-av1-hdr/blob/main/Docs/Parameters.md)).
- **AV1 carriage**: standardised as an ITU-T T.35 metadata OBU per the [AV1 HDR10+ spec](https://aomediacodec.github.io/av1-hdr10plus/). 2026: SVT-AV1 3.x supports it; libaom support is partial.

#### 2.3.3 Dolby Vision

- **Profiles in the wild**:
  - Profile 5: single-layer HEVC IPT-PQ-C2 (streaming; not backward compatible with HDR10).
  - Profile 7: dual-layer HEVC (UHD Blu-ray) with BL+EL+RPU.
  - Profile 8.1: single-layer HEVC BL+RPU, HDR10 compatible (most common modern delivery).
  - Profile 8.4: single-layer HEVC BL+RPU, HLG compatible.
  - Profile 10.x: AV1 BL+RPU, HDR10 or HLG compatible.
- **RPU metadata**: per-frame tone mapping + trim pass. Lives in NAL units (HEVC) or ITU-T T.35 OBUs (AV1). Extract/manipulate via [dovi_tool](https://github.com/quietvoid/dovi_tool) (MIT, Rust).
- **ffmpeg survival**: `-c:v copy` preserves RPU when remuxing HEVC in MKV/MP4. Re-encoding HEVC via libx265 requires extracting RPU, encoding the base layer, then re-inserting the RPU — a three-step pipeline. For AV1, dovi_tool added AV1 RPU parsing (profile 10) in 2024-2025.
- **Licensing implication for filmvault**: Dolby Vision is proprietary. An MIT-licensed tool can *pass through* RPU but should not *create* new DV metadata without a license. In March 2026 [Dolby sued Snapchat alleging AV1 infringes Dolby patents](https://news.slashdot.org/story/26/03/27/2129219/av1s-open-royalty-free-promise-in-question-as-dolby-sues-snapchat-over-codec), adding uncertainty. **filmvault must treat any re-encode of Dolby Vision sources as downgrade-to-HDR10 by default, with loud warning.**

### 2.4 The color primaries / transfer / matrix 3-tuple

#### 2.4.1 What the three fields mean

- `color_primaries` (ISO/IEC 23091-2 clause 8.1): RGB primaries. BT.709 (=1), BT.2020 (=9), DCI-P3 (=11/12), BT.601 PAL (=5) / NTSC (=6).
- `color_trc` (clause 8.2): OETF/EOTF. BT.709 gamma (=1), sRGB (=13), PQ (=16), HLG (=18), Linear (=8).
- `colorspace` / matrix (clause 8.3): RGB→YCbCr matrix. BT.709 (=1), BT.601 (=6), BT.2020 NCL (=9), BT.2020 CL (=10), Identity (=0).

These three are **independent**. BT.2020 primaries with BT.709 matrix is a real (broken) combination that exists in the wild ([Wikipedia: Coding-independent code points](https://en.wikipedia.org/wiki/Coding-independent_code_points)).

#### 2.4.2 Container storage

- **MP4 / MOV**: `colr` atom with subtype `nclx` (three uint16 CICP + range flag) or legacy `nclc`. QuickTime-native files often use `nclc`; players cross-ignore each other's conventions ([Logik forum gamma issues](https://forum.logik.tv/t/gamma-issues-with-mov-colorspace-metadata-in-quicktimes-nclc-tags/1352)).
- **Matroska / WebM**: `Colour` master element with `MatrixCoefficients`, `TransferCharacteristics`, `Primaries`, plus `MasteringMetadata` and `MaxCLL/MaxFALL`.
- **Stream-level duplication**: HEVC SPS VUI, AVC SPS VUI, AV1 Sequence Header OBU. **Always write both container and stream consistently.**

#### 2.4.3 ffmpeg flag surface

```
-color_primaries {bt709|bt2020|smpte431|smpte432|bt601|...}
-color_trc       {bt709|smpte2084|arib-std-b67|linear|iec61966-2-1|...}
-colorspace      {bt709|bt2020nc|bt2020c|smpte170m|...}
-color_range     {tv|pc}                     # limited (16-235) vs full (0-255)
-master_display  "G(x,y)B(x,y)R(x,y)WP(x,y)L(max,min)"    # chromaticities *50000, luminance *10000
-max_cll         "MaxCLL,MaxFALL"
```

Pass these as *output options* (after `-i` and before the output filename). For libx265, mirror via `-x265-params "colorprim=…:transfer=…:colormatrix=…:master-display=…:max-cll=…"`. For SVT-AV1, mirror via `-svtav1-params "color-primaries=9:transfer-characteristics=16:matrix-coefficients=9:mastering-display=…:content-light=…"` ([SVT-AV1 HDR parameters](https://github.com/juliobbv-p/svt-av1-hdr/blob/main/Docs/Parameters.md)).

#### 2.4.4 What happens when missing or wrong

- **Unflagged BT.709 from libx264**: a "bare" encode emits `color_primaries=unspecified`, `color_trc=unspecified`, `colorspace=unspecified`. Players then guess: most assume BT.709 for ≥720p and BT.601 for SD. A BT.601 SD master re-encoded without flags and viewed in a BT.709-guessing player gets **flesh tones shifted green** ([Canva engineering: a journey through color space with FFmpeg](https://www.canva.dev/blog/engineering/a-journey-through-colour-space-with-ffmpeg/)).
- **Unflagged BT.2020 HDR**: catastrophic. Players default to BT.709 Rec.1886 SDR and the image looks dim, desaturated, gamma-shifted.
- **Primaries lied**: tagging an S-Log3 file as BT.709 primaries is what Sony cameras already do; every grading tool silently assumes it is wrong. Consumer players show it literally.

### 2.5 Practical detection and verification

#### 2.5.1 ffprobe — primary signal

```bash
ffprobe -v error -select_streams v:0 \
  -show_entries stream=codec_name,pix_fmt,color_space,color_transfer,color_primaries,color_range,field_order \
  -show_entries frame=side_data_list \
  -read_intervals "%+#1" \
  -of json input.mov
```

Fields: `color_primaries`, `color_transfer`, `color_space`, `color_range`. Per-frame `side_data_list`: `Mastering display metadata`, `Content light level metadata`, `Dolby Vision Metadata`, `Dolby Vision Configuration Record`, `HDR Dynamic Metadata SMPTE2094-40 (HDR10+)` ([HDR detection via ffprobe](https://www.probe.dev/resources/hdr-video-analysis-workflows)).

#### 2.5.2 MediaInfo cross-check

Reads both container and stream, flags mismatches, exposes Dolby Vision profile/level cleanly (fields `HDR_Format`, `transfer_characteristics`, `colour_primaries`, `matrix_coefficients`, `HDR_Format/String` naming like "Dolby Vision, Version 1.0, Profile 8.1"). Use as a second opinion when ffprobe's `side_data_list` is empty but the file is suspected HDR.

#### 2.5.3 exiftool for camera-written log metadata

exiftool reads manufacturer maker notes that ffprobe cannot see. Sony `Gamma`, Panasonic `Gamma`, Canon `CanonLogVersion`, Nikon `PictureControlData`, ARRI ancillary MXF data. This is the **only** reliable way to detect S-Log3 / V-Log / C-Log2 / C-Log3 / N-Log in a container that claims Rec.709.

#### 2.5.4 Automated pipeline-break detection

After every re-encode:

1. Run ffprobe on source and output, diff the CICP triplet + `side_data_list`. Any loss of MDCV/CLL/RPU without a matching explicit user downgrade flag is a **hard fail**.
2. Compute a linear-light pixel delta: decode a sample of frames from both, apply declared EOTF, convert to linear, compare in PSNR/SSIM or VMAF. Large delta with matching CICP tags indicates encode-time colour processing went wrong.
3. Record both the diff and the delta in `manifest.json`.

### 2.6 AV1 specifics

#### 2.6.1 SVT-AV1 flag surface (as of 3.x, 2025-2026)

```
-c:v libsvtav1 \
-svtav1-params "preset=6:crf=24:\
color-primaries=9:\
transfer-characteristics=16:\
matrix-coefficients=9:\
color-range=0:\
mastering-display=G(0.265,0.69)B(0.15,0.06)R(0.68,0.32)WP(0.3127,0.329)L(1000.0,0.005):\
content-light=1000,400:\
enable-hdr=1"
```

- CICP values use the ISO/IEC 23091-2 integer codes. SVT-AV1 also accepts string names in recent builds.
- `mastering-display`: chromaticities as float (not ffmpeg's `_50000` integer form). SVT-AV1 converts internally.
- HDR10+ JSON: with `enable-hdr10plus` build flag, `hdr10plus-json=/path/to/metadata.json` ([SVT-AV1 HDR docs](https://github.com/juliobbv-p/svt-av1-hdr/blob/main/Docs/Parameters.md)).

#### 2.6.2 libaom-av1

Writes CICP into the Sequence Header OBU when ffmpeg `-color_primaries` / `-color_trc` / `-colorspace` are set. Mastering display and MaxCLL via `-master_display` and `-max_cll`. HDR10+ support present but less mature than SVT-AV1 ([Encode/AV1 ffmpeg wiki](https://trac.ffmpeg.org/wiki/Encode/AV1), [AOMedia CICP wiki](https://github.com/AOMediaCodec/libavif/wiki/CICP)).

#### 2.6.3 Dolby Vision on AV1

Standardised (DV profile 10.x over AV1); dovi_tool supports profile 10 RPU parsing; recent HandBrake/SVT-AV1-HDR forks support encode. For an MIT-licensed CLI: **do not originate DV RPU**. Passthrough existing RPU is legally safer. The March 2026 Dolby-vs-Snapchat lawsuit means filmvault should not advertise DV creation as a feature.

#### 2.6.4 Known bugs / misbehaviour

- SVT-AV1 pre-1.8 wrote `transfer-characteristics=2 (unspecified)` when given HLG input via certain pipelines. Fixed in 2.x.
- ffmpeg `av1_qsv` (Intel QSV) had no `-*_params` style surface for mastering display ([intel/libvpl#87](https://github.com/intel/libvpl/issues/87)); filmvault prefers libsvtav1 for HDR until hardware encoders catch up.
- MediaInfo ≤ 22.x did not display AV1 HDR metadata correctly ([MediaInfo#597](https://github.com/MediaArea/MediaInfo/issues/597)); ffprobe is the primary verifier.
- HLG tagged as `arib-std-b67` may be rewritten as `bt2020-10` by some muxers if built against older headers — always verify on output.

### 2.7 filmvault rules (the synthesis)

#### 2.7.1 Must always do

1. **Run ffprobe + exiftool on every source** before deciding what to do. Record both outputs into `manifest.json`.
2. **Copy the complete CICP triplet** from source to every re-encoded output: `color_primaries`, `color_trc`, `colorspace`, `color_range`. Set explicitly on the encoder command line. Never let "unspecified" propagate to output.
3. **Copy HDR10 static metadata verbatim** when source has it: extract MDCV + MaxCLL/MaxFALL from the first-frame `side_data_list`, pass via `-master_display` / `-max_cll`, mirror in the encoder's param string.
4. **Extract HDR10+ JSON** via `hdr10plus_tool extract` when present, feed back into SVT-AV1/x265 on encode.
5. **Preserve Dolby Vision RPU** on stream-copy paths. If re-encoding, extract RPU via dovi_tool, encode base layer, re-inject RPU. If unable, emit a warning and degrade to HDR10 (profile 8.1 → HDR10) with explicit user consent.
6. **Write a verification manifest**: source CICP + HDR metadata hash, output CICP + HDR metadata hash. Fail the archive if they disagree unexpectedly.
7. **Emit a WARNING (not error) when source has `color_trc=unspecified`**: the source was authored ambiguously; filmvault cannot save the user from bad upstream tagging but must announce it.

#### 2.7.2 Must never do

1. **Never silently re-encode log-flagged footage.** A camera model matching a known log-capable cinema body + NCLC triplet `1/1/1` is a strong signal. Pause, show detected state, require explicit ack.
2. **Never drop HDR metadata on re-encode.** If the encoder cannot carry the metadata, refuse the encode.
3. **Never convert HDR to SDR without an explicit `--tonemap` flag.** No automatic PQ→Rec.709 ever.
4. **Never auto-downgrade Dolby Vision to HDR10** without announcing and asking.
5. **Never call libx264 / libx265 / libsvtav1 without CICP flags.** A bare encode creates mis-tagged output.
6. **Never delete the source file** after a re-encode whose ffprobe diff shows CICP/HDR metadata loss.

#### 2.7.3 Must warn about

- Source `color_trc=unspecified` on content ≥1080p.
- Source is BT.709-flagged but camera Make/Model implies log.
- Dolby Vision profile 5 source → output loses grade; offer 8.1/8.4 conversion via dovi_tool if a reference HDR10 layer exists.
- HDR10+ present but the chosen encoder build lacks `enable-hdr10plus`.
- Container `colr` disagrees with stream VUI/SPS/OBU.
- `color_range=unspecified` — assume `tv` but flag it.
- ARRI LogC3 source without EI metadata — decoding off by up to a stop.

#### 2.7.4 Profile-specific rules

| Profile | Video path | Colour handling |
|---------|------------|-----------------|
| `lossless` | stream-copy only, no re-encode | Pass through CICP, MDCV, CLL, RPU, HDR10+ JSON verbatim. Refuse if container-level `colr` and stream disagree — user must resolve first. |
| `high` | AV1 archive (SVT-AV1 preset 4, CRF ~18, 10-bit) | Preserve full CICP triplet, MDCV, CLL, HDR10+. Pass DV RPU via dovi_tool re-injection. Refuse if source is DV Profile 5 without fallback layer. |
| `balanced` | AV1 archive (preset 6, CRF ~24) | Same metadata discipline as `high`. |
| `aggressive` | AV1 archive (preset 8, CRF ~32) | Same metadata discipline. HDR→SDR tonemap allowed only with `--tonemap` flag; default is still preserve-HDR. |
| proxy (any profile) | H.265 Rec.709 SDR | Tonemap HDR→SDR *expected* at proxy time (editorial reference). Stamp proxy CICP as BT.709/BT.709/BT.709 limited range, mark `proxy=true` in `manifest.json`. Never delete source based on proxy verification alone. |

#### 2.7.5 Reference ffmpeg invocations

**Stream copy with full HDR10 preservation (lossless profile):**
```bash
ffmpeg -i source.mkv \
  -map 0 -c copy \
  -bsf:v hevc_metadata=... \
  archive.mkv
```

**AV1 re-encode of HDR10 source (high/balanced):**
```bash
ffmpeg -i source.mkv \
  -c:v libsvtav1 \
  -preset 4 -crf 18 \
  -pix_fmt yuv420p10le \
  -color_primaries bt2020 -color_trc smpte2084 -colorspace bt2020nc -color_range tv \
  -svtav1-params "tune=0:enable-hdr=1:\
color-primaries=9:transfer-characteristics=16:matrix-coefficients=9:\
mastering-display=G(0.265,0.69)B(0.15,0.06)R(0.68,0.32)WP(0.3127,0.329)L(1000.0,0.005):\
content-light=1000,400" \
  -c:a copy \
  archive.mkv
```

**HLG source, AV1 re-encode:**
```bash
ffmpeg -i source.mkv \
  -c:v libsvtav1 \
  -preset 6 -crf 24 \
  -pix_fmt yuv420p10le \
  -color_primaries bt2020 -color_trc arib-std-b67 -colorspace bt2020nc -color_range tv \
  -svtav1-params "color-primaries=9:transfer-characteristics=18:matrix-coefficients=9" \
  archive.mkv
```

#### 2.7.6 Source → filmvault action matrix

| Source type | filmvault action | Warns about |
|-------------|------------------|-------------|
| SDR Rec.709 H.264/H.265 | AV1 re-encode, CICP=1/1/1, limited range | `color_trc=unspecified` on source |
| HDR10 HEVC with MDCV+CLL | AV1 re-encode with full MDCV+CLL carried | Missing MDCV triggers hard warning |
| HDR10+ HEVC | Extract JSON → re-encode SVT-AV1 with HDR10+ | Encoder build without `enable-hdr10plus` |
| HLG BT.2100 | AV1 re-encode with CICP=9/18/9 | None if well-flagged |
| Dolby Vision Profile 5 | **Refuse re-encode**, offer passthrough + HDR10 derived layer | No backward-compatible HDR10 layer exists |
| Dolby Vision Profile 7 | dovi_tool convert to 8.1, re-encode with RPU re-injection | Loss of enhancement layer |
| Dolby Vision Profile 8.1 | Re-encode HEVC with dovi_tool RPU re-injection | If target is AV1, warn about Profile 10 maturity |
| Dolby Vision Profile 8.4 (HLG compatible) | Re-encode with RPU + HLG CICP | Player compatibility for DV-8.4 is niche |
| DV Profile 10 AV1 | Stream copy preferred; re-encode requires AV1-DV tooling | AV1-DV ecosystem maturity (2026) |
| S-Log3 / V-Log / N-Log / C-Log2/3 / LogC3/4 | **Refuse re-encode without explicit `--source-is-log` ack** | Camera Make/Model + NCLC=1/1/1 heuristic |
| RED R3D RAW | Out of re-encode scope | RED RAW should stream-copy or be excluded |
| ProRes / DNxHR tagged Rec.709 but camera=cinema body | Treat as log, see above | As above |
| Source CICP all `unspecified` | Refuse any re-encode until user declares | Ambiguous source is not archivable safely |

---

## 3. Tool landscape and archival best practices

### 3.1 Commercial DIT / offload tools

#### 3.1.1 Silverstack XT / Silverstack Lab (Pomfort)

- **Version:** 9.0 (2025) introduced a unified Offload / Backup / Transcode / Upload "workflow" pipeline replacing separate wizards.
- **Price (2026):** Silverstack Lab annual subscription **€1,199/yr**; Silverstack Offload Manager **USD $139 / EUR €119 per year** or **USD $35 / EUR €29 per project**.
- **Platforms:** macOS primary; Windows for Offload Manager. Silverstack Lab is macOS-only.
- **Verified copy:** XXH64 default; MD5, SHA1, C4ID, XXH3, XXH128 available. Source verification runs in parallel with destination verification (third hash read-back on source after write, to detect source drift during copy).
- **MHL:** writes ASC MHL v2 per-card; chain-of-custody correctly populated.
- **Cloud:** Silverstack Lab offloads straight to Frame.io, Sony Ci, and a growing list of cloud destinations in the same pipeline.
- **Camera-aware:** extensive plugin library (ARRI ALEXA 35, RED V-Raptor, Sony Venice 2, Blackmagic URSA Cine 12K, Canon C400/C80, ProRes RAW).
- **Weaknesses:** macOS-centric; opinionated project-database model; yearly price ceiling out of reach for solo filmmakers.

Refs: [Silverstack Lab](https://pomfort.com/silverstacklab/), [9.0 update](https://pomfort.com/article/major-updates-in-version-9-0-meet-the-next-evolution-of-silverstack-lab-and-xt/), [Offload Manager](https://pomfort.com/offloadmanager/), [Silverstack Lab Store](https://pomfort.com/store/silverstacklab/subscription/), [MHL checksum verification](https://kb.pomfort.com/silverstack/silverstack-hands-on/offloadandbackup/mhl-checksum-verification/), [Source verification](https://pomfort.com/article/how-source-verification-helps-identify-underlying-problems-in-your-copy-process/).

#### 3.1.2 Hedge / OffShoot (Hedge.video)

- **Version:** 24.x, rebranded "Hedge" → "OffShoot" in 2024; split into three tiers. Canister 24.2.6 (Feb 2025) fixed tape-indexing crashes.
- **Price (2026):** OffShoot Solo (iPad) $49, OffShoot $149, **OffShoot Pro $249** perpetual + 1 yr updates.
- **Platforms:** macOS + Windows.
- **Verified copy:** xxHash default; writes ASC MHL and transfer logs; cascading multi-destination transfers.
- **Cloud:** via sibling apps Mimiq (file-sync) and Canister (tape).
- **Camera-aware:** format-aware, thinner than Silverstack; Codex HDE / ProRes RAW gated to Pro tier.
- **Weaknesses:** community-tracked crash history on weird filenames, tape-index stalls, missing-source races (all fixed in 24.2.3–24.2.6). Perpetual-license-plus-paid-updates model drifting toward subscription.

Refs: [OffShoot product](https://hedge.co/products/offshoot), [Tier split](https://www.redsharknews.com/hedge-renames-flagship-app-to-offshoot-and-splits-it-into-tiers), [Canister releases](https://docs.hedge.video/canister/releases), [Hedge MHL blog](https://hedge.co/blog/asc-mhl).

#### 3.1.3 ShotPut Pro (Imagine Products)

- **Version:** ShotPut Pro 6.x macOS/Windows; ShotPut Studio is the premium bundle (PDF reports + automation). 2026 roadmap: "organization, control, QC tools" starting Q1.
- **Price (2026):** ShotPut Pro **$139 perpetual** (one of the last true perpetual licenses in this space); upgrade fees between majors.
- **Verified copy:** MD5, SHA1, xxHash64/128, C4. ASC MHL v2.
- **Cloud:** none in core (offload-only).
- **Weaknesses:** accuracy lags — published offload-time tests: ShotPut Pro within 8 %, Hedge within 1 % ([Film Drives comparison](https://filmdrives.com/blogs/blog/what-is-the-fastest-offload-software)). No resume after accidental close.
- **Strength for filmvault positioning:** proves a cheaper, no-cloud, offload-only tool still has a market.

Refs: [ShotPut Pro Mac](https://www.imagineproducts.com/product/shotput-pro/mac), [2026 roadmap](https://www.imagineproducts.com/news/blog/shotput-pro-shotput-studio-2025-highlights-and-a-first-look-at-whats-coming-in-2026/).

#### 3.1.4 YoYotta / YoYottaID

- **Version:** YoYotta v3 (ongoing; NAB 2026 demos).
- **Price (2026):** YoYottaID from **£160** (~$205) for basic offload; YoYotta LTFS (LTO support) **£360** (~$510). Bundled with mLogic mRack DIT LTO-8/9 hardware.
- **Platforms:** macOS only.
- **Verified copy:** xxHash / MD5; ASC MHL; integrated LTFS/LTO ingest.
- **Strength:** arguably the most mature LTO workflow in a DIT tool; used on high-end features for same-day LTO offload.
- **Weaknesses:** Mac-only; UI described as dated; tightly coupled to hardware vendors.

Refs: [YoYotta pricing](https://yoyotta.com/yoyotta/pricing.html), [YoYotta main](https://yoyotta.com/yoyotta/main.html).

#### 3.1.5 Where filmvault fits

The commercial stack has four gaps filmvault can credibly address:

1. **True open source + MIT.** None of the above can be read, forked, or scripted without a paid license. For student / non-profit / educational archivists this is often the only dealbreaker.
2. **CLI and scriptability as a first-class surface.** OffShoot Pro adds "scripting" only at the $249 tier; Silverstack has an SDK gated behind Lab. filmvault is CLI-native from day one.
3. **BLAKE3 as default.** No commercial tool supports BLAKE3 today (all ship xxHash + MD5 + SHA1 + C4). BLAKE3 is faster than SHA-2 on multi-core, already in ZFS, keyed/MAC-capable. filmvault can be the first MHL-producing tool where BLAKE3 is default.
4. **AV1 archive copies.** Commercial tools proxy to H.264/H.265/ProRes; none ship AV1 archive encoding with the quality/size tradeoffs filmvault targets.

### 3.2 Open-source adjacent projects

#### 3.2.1 `ascmhl` — the reference MHL implementation

- Python CLI + library (`mhllib`), maintained by the ASC MITC Advanced Data Management Subcommittee. GitHub: [ascmitc/mhl](https://github.com/ascmitc/mhl).
- Implements ASC MHL v2 read/write, per-file + aggregate hashes, chain-of-custody with `hashlist` history.
- **Supported hashes:** MD5, SHA1, XXH64, XXH3, XXH128, C4. **BLAKE3 is not supported** as of current main branch.
- **What it does well:** canonical XML output that other vendors actually read; `verify` command with per-history traversal.
- **What it does badly:** not performance-tuned; no parallel hashing; limited UX affordances.
- **filmvault implication:** call `ascmhl` as a subprocess for MHL read/write of non-BLAKE3 hashes, but write filmvault's own XML for BLAKE3 until/unless the spec is extended. **File an upstream PR** to add BLAKE3 — single most valuable contribution filmvault can make back.

Refs: [ascmhl GitHub](https://github.com/ascmitc/mhl), [ascmhl docs](https://ascmhl.readthedocs.io/), [MHL spec repo](https://github.com/ascmitc/mhl-specification).

#### 3.2.2 `rclone`

Production-grade cloud sync for S3 Glacier Deep Archive, B2, Wasabi, ~70 other backends. Bisync (v1.66+) supports `--compare size,modtime,checksum`; has `--ignore-listing-checksum`, `--no-slow-hash`, `--slow-hash-sync-only` for cold-storage backends where remote checksum retrieval is slow or billed. `rclone checksum` verifies a local tree against a sumfile — usable as post-write audit.

**filmvault implication:** the entire Phase 2 cloud-upload path is `rclone` as a subprocess. Do not reimplement S3/B2/GCS auth.

Refs: [rclone bisync](https://rclone.org/commands/rclone_bisync/), [rclone checksum](https://rclone.org/commands/rclone_checksum/), [BLAKE3 support issue (open)](https://github.com/rclone/rclone/issues/7765).

#### 3.2.3 `rsync` — do not use as primary verified-copy engine

Documented failure modes on large (10–80 GB) files: MD5 mismatches reported up to 35 % on Gentoo/TrueNAS forums; historical MD4 implementation bugs on files > 512 MB; `--checksum` is a pre-transfer compare only and does not guarantee post-write read-back. Rsync *does* whole-file-checksum during reconstruction, but if source is corrupt in RAM on read, both copies are corrupt identically and rsync will not notice. For archival-grade copies, filmvault drives its own read-write-readback pass using BLAKE3 + `os.fsync`.

Refs: [Gentoo mismatch thread](https://forums.gentoo.org/viewtopic-t-1018098.html), [TrueNAS corruption thread](https://www.truenas.com/community/threads/rsync-and-data-corruption.107862/), [rsync(1) man page](https://man7.org/linux/man-pages/man1/rsync.1.html).

#### 3.2.4 Reuse vs build

| Concern | Reuse | Build |
|---|---|---|
| MHL XML v1/v2 (MD5/SHA1/xxHash/C4) | Call `ascmhl` subprocess | — |
| MHL XML with BLAKE3 | — (not yet in spec) | filmvault writes sidecar XML + upstream PR |
| Cloud upload | `rclone` subprocess | — |
| Verified copy (BLAKE3 + read-back) | — | filmvault's own engine |
| Scan / organize / manifest.json | — | filmvault core |
| LTO/LTFS | Out of scope for MVP | Consider `ltfs` userspace in Phase 3 |

### 3.3 ASC MHL v2 specification

- **Status:** ASC MHL Specification v1.0 finalized 15 March 2022 by the ASC MITC Advanced Data Management Subcommittee. What is colloquially called "MHL v2" in this document refers to the ASC MHL specification (vs the legacy pre-ASC MHL v1 from Pomfort).
- **Hash functions allowed in the XSD:** `md5`, `sha1`, `xxh64`, `xxh3`, `xxh128`, `c4`. **BLAKE3 is not in the 2022 spec.** Adding it requires an ASC MITC spec amendment.
- **Structure:** XML with three main concepts:
  - `<hashlist>` — per-file hash entries captured at one moment in history (one ingest event).
  - History directory `/asc-mhl/` at the root containing numbered hashlists (`0001_…mhl`, `0002_…`) that cumulate chain-of-custody across moves / copies / re-verifies.
  - Per-file entries carry `<path>`, `<size>`, `<lastmodification>`, `<hash>`, `<action>` (`original`, `verify`, `failed`).
- **Sidecar only** — no in-container embedding in MKV/FFV1. MHL always lives beside the media as XML.
- **Interop reality:** Silverstack, OffShoot, ShotPut Pro, YoYotta all read/write ASC MHL v2 with xxHash64/xxHash128. Writing with BLAKE3 today breaks interop. **filmvault should dual-write**: canonical `xxh128` hashes *and* a BLAKE3 sidecar (e.g., `asc-mhl/0001_foo.blake3.xml`) until the spec is extended.

Refs: [MHL specification page](https://mediahashlist.org/mhl-specification/), [ASC MHL spec repo (XSD)](https://github.com/ascmitc/mhl-specification), [ASC MHL v1.0 PDF](https://cdn.theasc.com/ASCMHL_Specification_v1.0.pdf), [Hedge "MHLs the good, the bad and the better"](https://hedge.co/blog/asc-mhl), [IABM on MHL adoption](https://theiabm.org/asc-mhl-how-standardizing-the-media-transfer-process-helps-prevent-data-loss/).

### 3.4 Multi-decade archival best practices

#### 3.4.1 3-2-1 and its 2026 evolution

Classic rule (Peter Krogh, ~2005): 3 copies, 2 different media, 1 off-site. 2026 update is **3-2-1-1-0**: adds 1 immutable copy and 0 errors on restore test. filmvault's `manifest.json` + MHL + periodic `verify` is the "0 errors" substrate. Immutability is handled by cloud provider object-lock (S3 Glacier Compliance Lock, B2 Object Lock); filmvault just must not break those semantics on upload.

Ref: [3-2-1 for media workflows (MASV)](https://massive.io/content-security/3-2-1-backup-rule/).

#### 3.4.2 Bit-rot rates (real numbers)

- **CERN, 2007:** 2 GB × 3,000 nodes × every 2 h × 5 weeks = ~9.7×10¹⁶ bytes written. Silent corruption detected on 1.2×10⁻⁹ of bytes — roughly **1 corrupted byte per ~800 MB of write-read cycles** at infrastructure scale. Two-thirds persistent.
- **NetApp, ~1.5M production disks:** ~400,000 silent corruptions; 30,000 undetected by disk ECC — ~7.5 % of silent corruptions escape drive-level checksums.
- **Facebook, 2021 (Dixit et al.):** silent data corruption from CPU defects at fleet scale — RAM/CPU vector, not storage.

Refs: [CERN data integrity (Panzer-Steindel)](https://indico.cern.ch/event/13797/contributions/1362288/attachments/115080/163419/Data_integrity_v3.pdf), [Silent data corruption at scale (Dixit/Facebook)](https://arxiv.org/pdf/2102.11245), [Silent data corruption Wikipedia](https://en.wikipedia.org/wiki/Silent_data_corruption).

#### 3.4.3 ZFS / Btrfs scrub cadence

Monthly for normal workloads, weekly for critical pools. Without scrub, blocks not read for months are never verified. filmvault's `verify` command is the equivalent for non-ZFS destinations ([Understanding ZFS scrubs (Klara Systems)](https://klarasystems.com/articles/understanding-zfs-scrubs-and-data-integrity/)).

#### 3.4.4 Media longevity and 2026 cost-per-TB

| Medium | Native capacity | Retail $/TB (2026) | Expected life (manufacturer) | Realistic retention | Retrieval latency |
|---|---|---|---|---|---|
| HDD (CMR, 22–28 TB) | 22–28 TB | ~$15–20/TB | 5 y MTBF | 5–7 y if powered + scrubbed | instant |
| SSD (consumer QLC, unpowered) | 2–8 TB | ~$40–60/TB | — | 1–2 y unpowered before retention loss | instant |
| LTO-9 | 18 TB native (45 TB comp) | ~$22/TB at 720 TB, ~$39/TB at 360 TB | 30 y | 15–30 y climate-controlled | minutes |
| LTO-10 | 30–40 TB native | ~$28/TB at 720 TB, ~$51/TB at 360 TB | 30 y | 15–30 y | minutes |
| M-DISC Blu-ray | 25–100 GB | ~$50–100/TB small scale | 1,000 y (ISO/IEC 16963) | realistically 50–100 y; drive availability is the real risk | seconds |
| S3 Glacier Deep Archive | — | **$12/TB/yr** storage + restore + $0.09/GB egress | indefinite (provider-managed) | as long as you pay | 12–48 h restore |
| Backblaze B2 | — | **$72/TB/yr**; egress free up to 3× stored/month | indefinite | as long as you pay | seconds |
| Wasabi | — | **~$72/TB/yr**; no egress, no retrieval fees (90-day minimum retention) | indefinite | seconds |

LTO-9/10 per-TB is blended (drive amortization + media) from 2026 MagStor cost analysis; single-cartridge LTO-9 alone is under $10/TB but requires a $3,000–5,000 drive. M-DISC only for "put it in a safe and forget" with irreplaceable masters. Cloud cold storage is cheapest **if you never restore**; once you do, retrieval + egress can 10× annual cost. Wasabi's flat pricing (no egress) is often better for filmmakers expecting occasional full restores.

Refs: [LTO cost analysis (Archiware)](https://blog.archiware.com/blog/comparison-of-lto-and-cloud-storage-costs-for-media-archive/), [LTO.org LTO-9](https://www.lto.org/lto-9/), [S3 Glacier Deep Archive (Arq)](https://www.arqbackup.com/aws-glacier-pricing.html), [B2 vs Wasabi](https://www.backblaze.com/cloud-storage/comparison/backblaze-vs-wasabi), [B2 vs AWS Glacier IR](https://www.backblaze.com/cloud-storage/comparison/backblaze-vs-aws-gir), [MagStor LTO-8/9/10 analysis](https://magstor.com/blogs/news/i-m-looking-to-purchase-a-new-tape-library-for-backup-and-archive-what-is-the-most-cost-effective-drive-type-lto-8-lto-9-or-lto-10-where-can-i-find-a-cost-tb-analysis-of-different-systems).

#### 3.4.5 Archive-master codec choice

For **lossless preservation masters**, Library of Congress upgraded FFV1/MKV to "Preferred Format" in Dec 2023 (RFC 9043). AV1 is explicitly *not* an archival master codec — it is an efficient delivery codec. filmvault therefore splits "archive copy" into two concepts:

- **Preservation master**: FFV1/MKV, lossless. Very large files. filmvault's `lossless` profile.
- **Lossy archive copy**: AV1 in MKV, visually near-lossless. Good for long-tail viewing when the master is on LTO/cold cloud. filmvault's `high`/`balanced`/`aggressive` profiles.

### 3.5 Verification anti-patterns and real incidents

#### 3.5.1 "Verified by copying twice" fallacy

If the source file is corrupt in RAM at read time (non-ECC memory, bad SATA cable, driver bug), every destination hash is computed from the same already-wrong bytes. Both copies are identical to each other, MHL shows everything green, and the original-as-stored-on-card is silently lost. CERN 2007 quantifies this: ~10⁻⁹ bytes flip between physical storage and CPU even on enterprise gear.

**filmvault mitigation:** after writing destination, re-open source *and* destination as **cold reads** (bypass page cache via `O_DIRECT` on Linux / `F_NOCACHE` on macOS / `FILE_FLAG_NO_BUFFERING` on Windows), hash both, compare. Catches RAM-transient errors that a naive read-write-same-buffer hash will miss.

#### 3.5.2 Read-back without cache invalidation

Hashing the destination immediately after write without closing hits OS page cache, not disk. You are hashing RAM you just wrote. filmvault standard: `close()` → `fsync()` (or `FlushFileBuffers`) → reopen with no-cache flags → hash.

#### 3.5.3 Deleting source before off-site copy exists

Pixar *Toy Story 2* incident (1998): mistaken `rm -rf` on the production server, backed up nightly to tape, but the tape drive had silently stopped writing weeks earlier because the error log lived on the same full volume. Recovery only happened because a producer (Galyn Susman) had a personal copy at home.

**Principle:** never delete a source until at least two *independently readable* verified copies exist, and verification of both destinations happened *in separate sessions* so a single transient RAM/cable fault cannot pollute both. Refs: [TNW — Toy Story 2 deletion](https://thenextweb.com/news/how-pixars-toy-story-2-was-deleted-twice-once-by-technology-and-again-for-its-own-good), [4bis data-loss lessons](https://www.4bis.com/toy-story-data-loss/).

#### 3.5.4 Untested restores

RedShark "Three Data Backup Mistakes That Still Kill Productions" and Backblaze "10 Spooky Data Loss Stories" cite the same failure class: backups that ran cleanly for years but had never been restore-tested. 2026 3-2-1-1-0 formulation exists specifically to make this testing a rule.

**filmvault mitigation:** `filmvault verify` must work against the archive copy alone (not just source-vs-destination at copy time) and must be runnable as a scheduled re-verify months/years later. Refs: [RedShark backup mistakes](https://www.redsharknews.com/three-data-backup-mistakes-film-production), [Backblaze data loss stories](https://www.backblaze.com/blog/10-spooky-data-loss-stories/).

#### 3.5.5 ShotPut-style session loss on accidental close

Documented weakness: if the app closes mid-offload, the operator cannot tell what was already copied vs pending. Re-running re-reads the card (wear) and re-verifies everything (time). **filmvault mitigation:** write a resumable `.filmvault-state.json` in the destination folder after every N files / every chunk.

### 3.6 Positioning matrix

| Dimension | filmvault (target) | Silverstack Lab | OffShoot Pro | ShotPut Pro |
|---|---|---|---|---|
| License | MIT (OSS) | Commercial subscription | Commercial perpetual+updates | Commercial perpetual+upgrades |
| Platform | macOS, Linux, Windows (Python) | macOS only | macOS + Windows | macOS + Windows |
| Price (2026) | Free | €1,199/yr | $249 perpetual | $139 perpetual |
| Verified copy | Read-back BLAKE3 + source re-hash | Parallel source+dest (XXH/MD5/C4) | Cascading, xxHash | xxHash / MD5 / C4 |
| MHL output | ASC MHL v2 + BLAKE3 sidecar | ASC MHL v2 | ASC MHL v2 | ASC MHL v2 |
| Proxy generation | H.265 profile | Extensive (Lab) | Via EditReady | No |
| Archive-grade compression | AV1 + optional FFV1 master | ProRes proxies | None | None |
| Cloud upload | `rclone` (Phase 2) | Frame.io, Sony Ci native | Mimiq (sibling, paid) | None |
| Camera-specific plugins | Generic folder-agnostic | Large plugin library | Format-aware, narrower | Generic |
| Programmable (CLI / API) | CLI-first, scriptable | SDK in Lab tier only | Scripting in Pro tier only | Limited |
| HDR / color-aware | Yes (see §2) | Yes (LiveGrade integration) | Partial (clip review) | No |
| Open source | Yes | No | No | No |

#### 3.6.1 filmvault wins

- **Any folder, any OS, any camera.** Python + subprocess tools, no plugin ecosystem to maintain.
- **BLAKE3 default + MHL sidecar.** Neither commercial tool ships this.
- **Free and auditable.** Educational/archival orgs can read source, write plugins, embed in pipelines.
- **CLI-first.** No GUI lock-in; trivially drives from `cron`, `systemd`, Jenkins, CI.
- **Explicit folder-as-unit-of-work discipline.** No auto-mount magic.
- **Two-pass visual certification** (§1.7). No commercial tool does this.
- **HDR/log discipline** (§2.7). Tighter than Silverstack for open-source LogC/S-Log3 workflows.

#### 3.6.2 filmvault loses (honestly)

- **No camera plugins.** Silverstack's ARRI/RED/Sony/BMD metadata ingest is years of work filmvault will not match in v1.
- **No GUI.** DITs on high-end sets reject CLI on sight; filmvault's audience is not the feature-film DIT.
- **No color / dailies.** Silverstack Lab's LiveGrade + burn-in pipeline is out of filmvault's scope.
- **No paid support.** Productions with insurance requirements may need a support contract filmvault cannot provide.
- **LTO workflow.** YoYotta + `ltfs` is mature; filmvault will not beat it for same-day LTO offload in v1.

#### 3.6.3 filmvault should steal

- **Pomfort's "source verification during copy"** — hash source a second time after write completes to detect source-side drift. 10-line change, huge correctness improvement.
- **Hedge's cascading multi-destination transfer** — one read pass, N parallel destination writes, N+1 verifications.
- **ShotPut Pro's PDF report-per-job** — a one-page PDF with manifest summary is what producers actually file.
- **ascmhl's chain-of-custody numbering scheme** — `asc-mhl/0001_ingest.mhl`, `0002_verify.mhl`, `0003_archive.mhl`. Copy literally.

### 3.7 User-scenario minimum features

#### 3.7.1 Solo filmmaker long-term vault

Person archiving own short film 3 years after release onto LTO or cold cloud.

- **Must have:** `filmvault process <folder> --output <dest>`, BLAKE3 verify, MHL v2 sidecar, `manifest.json`, AV1 archive at CRF 20 10-bit, optional `rclone` push to Wasabi/B2. Self-documenting output (README.md with codec + tool versions embedded).
- **Must survive filmvault itself disappearing.** If user can run `b3sum` and `ffmpeg` they can verify and decode without filmvault ever again. Single most important design constraint, reason manifest is vendor-neutral JSON, not a proprietary DB.

#### 3.7.2 On-set DIT same-day offload

Runs during shoot with 2–6 cards per hour, on laptop, possibly without internet.

- **Must have:** fast (parallel BLAKE3 on multi-core beats xxHash128 single-threaded on 4+ core CPUs above ~2 GB files), resumable on crash, cascading copy to two destinations, source re-read verification, per-card PDF report, MHL v2 compatible with Silverstack/OffShoot readers (**dual-write XXH128**).
- **Must not have:** mandatory cloud, mandatory database, mandatory login. On-set = offline by default.
- **Credibility threshold:** write speed must saturate the slower of (source reader, destination writer). Benchmark against Hedge's published 1 % number and publish filmvault's own numbers in README.

#### 3.7.3 Post-production archivist project-finalization

Wraps finished project: consolidates scattered WIP drives, de-duplicates, produces canonical archive with provenance.

- **Must have:** `filmvault scan` produces complete inventory without writing; multi-source ingest; verified de-dupe (BLAKE3 match → keep one + manifest-record duplicate path); `verify` works months later; FFV1/MKV preservation master for OCN; `rclone` bisync to S3 Glacier Deep Archive with object lock.
- **Must not have:** automatic deletion. Archivists manually trigger `filmvault verify --remote` then prune by hand.
- **Credibility threshold:** re-verify 10-year-old archive with just `b3sum`, `ffprobe`, and the MHL sidecar — no filmvault binary required.

---

## 4. Synthesized decisions for filmvault

Each decision traces back to the section that justifies it. Change the decision → update the trace.

| # | Decision | Trace |
|---|---|---|
| **D1** | AV1 encoder: **SVT-AV1** exclusively (no libaom / rav1e) | §1.1 (encoder support table) |
| **D2** | Lossless target: **FFV1 v3 / MKV** with `slicecrc=1`, `coder=1`, `g=1` | §1.4, §3.4.5 |
| **D3** | Quality floors: **VMAF NEG primary** (96/93/88) + **SSIMULACRA2 secondary** (85/80/75) + **XPSNR tertiary** (record only) | §1.3 |
| **D4** | Per-scene driver: **Av1an** for `high`/`balanced`; `--fast` falls back to ab-av1 | §1.2 |
| **D5** | Film-grain default: **FGS on (`film-grain=8`) for live action**, auto-disable for animation per scanner classifier | §1.1 |
| **D6** | Two-pass visual certification is **ON by default** for `high` and `balanced`; OFF for `aggressive` and `lossless` | §1.7 |
| **D7** | FGS metric mode: **denoised reference** when FGS is on; record explicitly in `manifest.json` | §1.1, §1.7 |
| **D8** | Color: **always write complete CICP triplet** to output, re-inject MDCV/CLL/HDR10+ metadata on re-encode | §2.7.1 |
| **D9** | Log-flagged cinema-camera files: **refuse re-encode without explicit `--source-is-log` ack** | §2.7.2 |
| **D10** | Dolby Vision: **passthrough only**, never originate. Source-type-specific handling per §2.7.6 matrix | §2.3.3, §2.7.6 |
| **D11** | MHL writer: **subprocess `ascmhl`** for v2 XML with xxh128; **filmvault writes a parallel BLAKE3 sidecar** | §3.2.1, §3.3 |
| **D12** | Cloud upload: **subprocess `rclone`**, no SDK integration | §3.2.2 |
| **D13** | Verified copy: **filmvault's own read-back engine** (BLAKE3 + `fsync` + no-cache re-read), not `rsync --checksum` | §3.2.3, §3.5.1, §3.5.2 |
| **D14** | Source verification: **re-hash source after write completes** to detect source-side drift | §3.1.1 (Pomfort), §3.5.1 |
| **D15** | Multi-destination: **cascading write + independent-session verify** for "verified by two" contract | §3.5.3, §3.6.3 |
| **D16** | Resumability: **`.filmvault-state.json` checkpoint** every N files | §3.5.5 |
| **D17** | Manifest v1: **vendor-neutral JSON** with explicit schema version; archive survives filmvault disappearing | §3.7.1 |
| **D18** | Archive folder always contains **`README.txt`** with tool versions + manual verify instructions | §3.7.1 |
| **D19** | HDR→SDR tonemap is **opt-in** (`--tonemap`); default is preserve-HDR on all profiles including `aggressive` | §2.7.2 |
| **D20** | `lossless` profile is **stream-copy + FFV1 transcode option**; never touches CICP / HDR / DV | §2.7.4 |

---

## 5. Open research questions

Questions the v1.0 contributor team must resolve before the tag. Each has an owner domain and target phase.

| # | Question | Domain | Target |
|---|---|---|---|
| R1 | Grain-metric workaround selection. Denoised-reference vs FGS-off-for-measurement — empirical test on real grainy corpus (35 mm scan, ISO 6400 digital, Ronin 4D ProRes). | compress | Day 8 |
| R2 | Per-scene vs whole-file in practice. Av1an's reported 15–25 % win is on streaming ladders; against a good whole-file CRF target the margin shrinks. Measure before defaulting. | compress | Day 9 |
| R3 | SSIMULACRA2 sample rate. No published guidance on "how many frames per hour" gives a reliable video-level score. Empirical scatter analysis vs mean-over-all-frames. | quality | Day 8 |
| R4 | Animation classification. Cheap classifier to flip `film-grain=8 → 4 → 0`. High-pass energy variance is a leading proxy; threshold is empirical. | scan | Phase 2 |
| R5 | SVT-AV1 lossless viability. v3.0 shipped it; no archival institution has committed. Side-by-side compression ratio + decode speed + integrity primitives vs FFV1 on film scans. | profiles | Phase 2 |
| R6 | ASC MHL + FFV1 slicecrc overlap. Both provide integrity — belt-and-suspenders vs trimming. Consult an archivist. | manifest | Day 11 |
| R7 | Cloud silent compression. Some S3-class storage compresses on upload; FFV1 is incompressible; AV1+FGS is small; flag in Phase 2 upload design. | upload | Phase 2 |
| R8 | Dolby Vision AV1 (Profile 10) ecosystem maturity. dovi_tool parser support exists; SVT-AV1 forks have encode; mainstream support uneven. Prefer HEVC for DV output one more cycle. | color | Phase 2 |
| R9 | Dolby-vs-AV1 patent dispute (March 2026 lawsuit). Safe default: passthrough only. Revisit quarterly. | color / legal | Phase 2 |
| R10 | NCLC vs nclx in QuickTime .mov. Different vendors write different atoms. FCP, Resolve, Premiere, ffmpeg disagree. `manifest.json` should record both raw atom bytes if present. | color | Day 13 |
| R11 | Camera-specific log detection reliability. exiftool maker-note coverage varies by firmware. New bodies may produce Make/Model strings not in any heuristic table. User-maintained override list at `~/.config/filmvault/camera-log-map.toml`. | color / scan | Phase 2 |
| R12 | ARRI LogC3 exposure index. LogC3 decoding needs EI; MOV exports often strip it. Without EI, decoding off by up to one stop. filmvault can only refuse and tell user. | color | Day 13 |
| R13 | Color range handling across encoders. `color_range=pc` with `colorspace=bt709` is technically JPEG matrix; some encoders map incorrectly. CI coverage must include full-range sources. | color | Day 14 |
| R14 | libaom-av1 vs libsvtav1 CICP behaviour. Both write Sequence Header OBU CICP, but libaom's older behaviour of ignoring container flags appears in aomenc-via-ffmpeg-3.x-based distros. Always read back + compare. | color | Day 14 |
| R15 | MaxFALL "should be computed, not copied". Strictly a property of pixel data; re-encode with quality loss can change it. HDR10 spec permits copying verbatim; stricter ecosystems expect recomputation. Future opt-in flag. | color | Phase 2 |
| R16 | BLAKE3 in the ASC MHL XSD. 2022 spec allows md5/sha1/xxh64/xxh3/xxh128/c4 only. No public issue on `mhl-specification` repo as of research date. Whether MITC is considering BLAKE3 is unknown. Default to `xxh128` (interop) or `blake3` (strong hash)? | manifest | Day 4 |
| R17 | filmvault-community incident catalog. Public DIT-on-set incident reports with named root cause are hard to find in indexed sources; these circulate in closed DIT Slack groups. filmvault benefits from curating an anonymized incident log as adoption grows. | community | Phase 3 |

---

## 6. Bibliography (consolidated)

### Netflix / AV1 deployment

- [AV1 at Scale: Film Grain Synthesis, The Awakening — Netflix TechBlog, 2025](https://netflixtechblog.com/av1-scale-film-grain-synthesis-the-awakening-ee09cfdff40b)
- [AV1 — Now Powering 30 % of Netflix Streaming — Netflix TechBlog, 2025](https://netflixtechblog.com/av1-now-powering-30-of-netflix-streaming-02f592242d80)
- [Dynamic Optimizer — a perceptual video encoding optimization framework — Netflix TechBlog, 2018](https://netflixtechblog.com/dynamic-optimizer-a-perceptual-video-encoding-optimization-framework-e19f1e3a277f)
- [Toward a Better Quality Metric for the Video Community — Netflix TechBlog](https://netflixtechblog.com/toward-a-better-quality-metric-for-the-video-community-7ed94e752a30)

### Film Grain Synthesis

- [Film Grain Synthesis for AV1 Video Codec — Norkin & Birkbeck, DCC 2018](https://norkin.org/pdf/DCC_2018_AV1_film_grain.pdf)
- [AOMedia FGS Technical Report](https://aomedia.org/docs/CWG-C051o_TR_AOMedia_film_grain_synthesis_technology_v2.pdf)
- [SVT-AV1 Appendix: Film Grain Synthesis](https://gitlab.com/AOMediaCodec/SVT-AV1/-/blob/master/Docs/Appendix-Film-Grain-Synthesis.md)

### SVT-AV1

- [SVT-AV1 v3.0 Release — AOMedia, 2025](http://aomedia.org/blog%20posts/SVT-AV1-V3_0-is-Now-Available/)
- [Comparing SVT-AV1 Presets — OTTVerse](https://ottverse.com/analysis-of-svt-av1-presets-and-crf-values/)
- [SVT-AV1 v2.0–v3.0 Preset Analysis — Codec Wiki](https://wiki.x266.mov/blog/svt-av1-fourth-deep-dive-p1)
- [Encoding Animation with SVT-AV1 — Codec Wiki](https://wiki.x266.mov/blog/svt-av1-deep-dive)
- [SVT-AV1-PSY / svt-av1-psyex — BlueSwordM](https://github.com/BlueSwordM/svt-av1-psyex)
- [SVT-AV1 HDR parameters](https://github.com/juliobbv-p/svt-av1-hdr/blob/main/Docs/Parameters.md)

### Per-scene encoding

- [ab-av1 — Alex Heretic](https://github.com/alexheretic/ab-av1)
- [ab-av1 #139 — Discard synthesized film grain for VMAF](https://github.com/alexheretic/ab-av1/issues/139)
- [Av1an Target Quality Documentation](https://rust-av.github.io/Av1an/Features/TargetQuality.html)

### Quality metrics

- [VMAF project — Netflix](https://github.com/Netflix/vmaf)
- [Hacking VMAF and VMAF NEG (2021)](https://www.researchgate.net/publication/353170948_Hacking_VMAF_and_VMAF_NEG_vulnerability_to_different_preprocessing_methods)
- [SSIMULACRA2 — Cloudinary](https://github.com/cloudinary/ssimulacra2)
- [SSIMULACRA2 — Codec Wiki](https://wiki.x266.mov/docs/metrics/SSIMULACRA2)
- [Fast SSIMULACRA2 on GPUs — Codec Wiki](https://wiki.x266.mov/blog/turbo-metrics-performance)
- [XPSNR — Codec Wiki](https://wiki.x266.mov/docs/metrics/XPSNR)
- [Convex-hull Estimation using XPSNR for VVC (arXiv 2406.13712, 2024)](https://arxiv.org/html/2406.13712v1)

### Archival lossless

- [Library of Congress: Embracing FFV1 in Matroska as Preferred Format, 2023](https://blogs.loc.gov/thesignal/2023/12/embracing-ffv1-matroska-container-preferred/)
- [LoC Recommended Formats Statement 2024–2025](https://www.loc.gov/preservation/resources/rfs/RFS%202024-2025.pdf)
- [LoC: FF Video Codec 1 format description](https://www.loc.gov/preservation/digital/formats/fdd/fdd000341.shtml)
- [FFV1 — Wikipedia / RFC 9043](https://en.wikipedia.org/wiki/FFV1)
- [AMIA ffmprovisr — FFV1 recipes](https://amiaopensource.github.io/ffmprovisr/)

### Encoding guidelines

- [ASWF Open Review — Encoding Guidelines for AV1](https://academysoftwarefoundation.github.io/EncodingGuidelines/EncodeAv1.html)

### Emerging codecs

- [DCVC-RT (CVPR 2025)](https://arxiv.org/abs/2502.20762)
- [DCVC-RT project](https://dcvccodec.github.io/)
- [Real-Time Neural Codecs in 2025 — SimaBit](https://www.simalabs.ai/resources/real-time-neural-codecs-2025-dcvc-rt-givic-4k-simabit-workflows)
- [LCEVC — Wikipedia](https://en.wikipedia.org/wiki/LCEVC)
- [V-Nova LCEVC](https://docs.v-nova.com/technologies/mpeg-5.lcevc)
- [VVenC — Fraunhofer HHI](https://github.com/fraunhoferhhi/vvenc)
- [VVC — Wikipedia](https://en.wikipedia.org/wiki/Versatile_Video_Coding)
- [AOMedia AV2 Draft — CNX Software, 2026](https://www.cnx-software.com/2026/02/03/aomedia-av2-video-codec-draft-specification-release-and-a-quick-try-at-the-reference-implementation/)
- [AOMedia Newsletter Q4 2025](https://aomedia.org/newsletters/AOMedia-Newsletter-Q4-2025/)

### Professional codec comparisons

- [ProRes 4444 XQ — Gamma Ray Digital](https://www.gammaraydigital.com/blog/prores-or-how-we-learned-stop-worrying-and-love-compression)

### HDR / color primaries / CICP

- [ITU-R BT.2100](https://www.itu.int/rec/R-REC-BT.2100)
- [SMPTE ST.2084 (PQ)](https://ieeexplore.ieee.org/document/7291452)
- [ISO/IEC 23091-2:2025](https://www.standards.iteh.ai/catalog/standards/iso/59b20967-3cff-4729-b2b5-cd4612a7c5c4/iso-iec-23091-2-2025)
- [Coding-independent code points (Wikipedia)](https://en.wikipedia.org/wiki/Coding-independent_code_points)
- [Canva engineering: a journey through color space with FFmpeg](https://www.canva.dev/blog/engineering/a-journey-through-colour-space-with-ffmpeg/)
- [Logik forum: NCLC gamma issues](https://forum.logik.tv/t/gamma-issues-with-mov-colorspace-metadata-in-quicktimes-nclc-tags/1352)
- [Code Calamity: Encoding UHD HDR10 with ffmpeg](https://codecalamity.com/encoding-uhd-4k-hdr10-videos-with-ffmpeg/)
- [AV1 HDR10+ specification](https://aomediacodec.github.io/av1-hdr10plus/)
- [AOMedia CICP wiki](https://github.com/AOMediaCodec/libavif/wiki/CICP)
- [Encode/AV1 ffmpeg wiki](https://trac.ffmpeg.org/wiki/Encode/AV1)
- [HDR detection via ffprobe (Probe.dev)](https://www.probe.dev/resources/hdr-video-analysis-workflows)

### HDR metadata tools

- [hdr10plus_tool (quietvoid)](https://github.com/quietvoid/hdr10plus_tool)
- [dovi_tool (quietvoid)](https://github.com/quietvoid/dovi_tool)
- [HandBrake HLG issue #921](https://github.com/HandBrake/HandBrake/issues/921)
- [intel/libvpl#87 — QSV mastering display](https://github.com/intel/libvpl/issues/87)
- [MediaInfo#597](https://github.com/MediaArea/MediaInfo/issues/597)
- [Slashdot: Dolby sues Snapchat over AV1, March 2026](https://news.slashdot.org/story/26/03/27/2129219/av1s-open-royalty-free-promise-in-question-as-dolby-sues-snapchat-over-codec)

### Camera log format references

- [Sony S-Gamut3.Cine / S-Log3 Technical Summary](https://pro.sony/s3/cms-static-content/uploadfile/06/1237494271406.pdf)
- [Panasonic V-Log/V-Gamut Reference Manual](https://pro-av.panasonic.net/en/cinema_camera_varicam_eva/support/pdf/VARICAM_V-Log_V-Gamut.pdf)
- [Nikon N-Log Video Technical Guide](https://download.nikonimglib.com/archive6/sFZ6O00iGRhF06nynV8533WFzX47/TG_N-Log_Edit_(En)01.pdf)
- [RED White Paper: REDWideGamutRGB and Log3G10](https://docs.red.com/955-0187/PDF/915-0187%20Rev-C%20%20%20RED%20OPS,%20White%20Paper%20on%20REDWideGamutRGB%20and%20Log3G10.pdf)
- [ARRI LogC4 specification](https://www.arri.com/resource/blob/278790/bea879ac0d041a925bed27a096ab3ec2/2022-05-arri-logc4-specification-data.pdf)
- [ExifTool Sony tags](https://exiftool.org/TagNames/Sony.html)

### Commercial DIT tools

- [Silverstack Lab](https://pomfort.com/silverstacklab/)
- [Silverstack 9.0 update](https://pomfort.com/article/major-updates-in-version-9-0-meet-the-next-evolution-of-silverstack-lab-and-xt/)
- [Silverstack Lab Store](https://pomfort.com/store/silverstacklab/subscription/)
- [Pomfort Offload Manager](https://pomfort.com/offloadmanager/)
- [Pomfort MHL checksum verification](https://kb.pomfort.com/silverstack/silverstack-hands-on/offloadandbackup/mhl-checksum-verification/)
- [Pomfort source verification](https://pomfort.com/article/how-source-verification-helps-identify-underlying-problems-in-your-copy-process/)
- [Hedge OffShoot](https://hedge.co/products/offshoot)
- [OffShoot tier split — RedShark](https://www.redsharknews.com/hedge-renames-flagship-app-to-offshoot-and-splits-it-into-tiers)
- [Canister releases](https://docs.hedge.video/canister/releases)
- [Hedge MHL blog](https://hedge.co/blog/asc-mhl)
- [ShotPut Pro Mac](https://www.imagineproducts.com/product/shotput-pro/mac)
- [Imagine 2026 roadmap](https://www.imagineproducts.com/news/blog/shotput-pro-shotput-studio-2025-highlights-and-a-first-look-at-whats-coming-in-2026/)
- [YoYotta pricing](https://yoyotta.com/yoyotta/pricing.html)
- [YoYotta main](https://yoyotta.com/yoyotta/main.html)
- [Film Drives offload speed comparison](https://filmdrives.com/blogs/blog/what-is-the-fastest-offload-software)

### Open-source MHL / copy tools

- [ascmhl GitHub](https://github.com/ascmitc/mhl)
- [ascmhl docs](https://ascmhl.readthedocs.io/)
- [ASC MHL specification repo](https://github.com/ascmitc/mhl-specification)
- [ASC MHL v1.0 PDF](https://cdn.theasc.com/ASCMHL_Specification_v1.0.pdf)
- [MHL specification page](https://mediahashlist.org/mhl-specification/)
- [IABM on MHL](https://theiabm.org/asc-mhl-how-standardizing-the-media-transfer-process-helps-prevent-data-loss/)
- [rclone bisync](https://rclone.org/commands/rclone_bisync/)
- [rclone checksum](https://rclone.org/commands/rclone_checksum/)
- [rclone BLAKE3 issue](https://github.com/rclone/rclone/issues/7765)
- [rsync large-file corruption thread (Gentoo)](https://forums.gentoo.org/viewtopic-t-1018098.html)
- [rsync + TrueNAS corruption thread](https://www.truenas.com/community/threads/rsync-and-data-corruption.107862/)
- [rsync(1) man page](https://man7.org/linux/man-pages/man1/rsync.1.html)

### Data integrity and archival best practices

- [3-2-1 backup rule (MASV)](https://massive.io/content-security/3-2-1-backup-rule/)
- [ZFS scrubs (Klara Systems)](https://klarasystems.com/articles/understanding-zfs-scrubs-and-data-integrity/)
- [CERN data integrity paper (Panzer-Steindel, 2007)](https://indico.cern.ch/event/13797/contributions/1362288/attachments/115080/163419/Data_integrity_v3.pdf)
- [Silent data corruption at scale (Facebook/Dixit, 2021)](https://arxiv.org/pdf/2102.11245)
- [Silent data corruption (Wikipedia)](https://en.wikipedia.org/wiki/Silent_data_corruption)
- [TNW Toy Story 2 deletion](https://thenextweb.com/news/how-pixars-toy-story-2-was-deleted-twice-once-by-technology-and-again-for-its-own-good)
- [4bis Toy Story 2 lessons](https://www.4bis.com/toy-story-data-loss/)
- [RedShark three data backup mistakes](https://www.redsharknews.com/three-data-backup-mistakes-film-production)
- [Backblaze 10 spooky data loss stories](https://www.backblaze.com/blog/10-spooky-data-loss-stories/)

### Storage economics

- [LTO cost analysis (Archiware)](https://blog.archiware.com/blog/comparison-of-lto-and-cloud-storage-costs-for-media-archive/)
- [LTO.org LTO-9](https://www.lto.org/lto-9/)
- [LTO-8/9/10 cost analysis (MagStor)](https://magstor.com/blogs/news/i-m-looking-to-purchase-a-new-tape-library-for-backup-and-archive-what-is-the-most-cost-effective-drive-type-lto-8-lto-9-or-lto-10-where-can-i-find-a-cost-tb-analysis-of-different-systems)
- [S3 Glacier Deep Archive pricing (Arq)](https://www.arqbackup.com/aws-glacier-pricing.html)
- [B2 vs Wasabi](https://www.backblaze.com/cloud-storage/comparison/backblaze-vs-wasabi)
- [B2 vs AWS Glacier IR](https://www.backblaze.com/cloud-storage/comparison/backblaze-vs-aws-gir)

### Hashing performance

- [BLAKE3 vs xxHash (DevToolsPro)](https://devtoolspro.org/articles/sha256-alternatives-faster-hash-functions-2025/)
- [Performance of Hashing Algorithms (arXiv 2024)](https://arxiv.org/html/2407.08284v1)
