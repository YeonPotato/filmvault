# filmvault

> 폴더를 스캔해서 영상을 구조화된 아카이브로 정리하고, 무결성 검증을 포함해 압축합니다.

어떤 폴더든 영상 파일을 감지해서 일관된 구조로 재배치하고, 장기 보관에 적합한 검증된 압축본을 생성하는 커맨드라인 도구예요.

**상태:** Alpha. 활발히 개발 중. API와 파일 레이아웃은 변경될 수 있어요.

[English docs](README.md)

## 왜 만드나요

영상 작업자는 흩어진 폴더·드라이브에 수 테라바이트의 원본을 쌓아갑니다. 상용 DIT 툴은 비싸고, 폐쇄적이며, 특정 카메라에 묶여 있어요. filmvault는 이렇게 다릅니다:

- **카메라 독립적.** 어떤 폴더의 영상이든 동작해요. ffprobe로 영상 여부를 판단합니다.
- **검증 가능.** 모든 복사본에 BLAKE3 해시가 찍히고, ASC Media Hash List(MHL)로 기록돼요.
- **압축 인지형.** 아카이브는 AV1 + Film Grain Synthesis, 프록시는 H.265 — 현재 모범 관행을 따라요.
- **로컬 우선.** 기본 오프라인 동작. 클라우드는 선택.
- **최소 의존.** 파이썬 하나 + 시스템 도구(ffmpeg, rsync/robocopy, rclone) 뿐.

## 설치

Python 3.13+ 와 [uv](https://docs.astral.sh/uv/) 필요.

```bash
# 소스에서 설치 (알파)
git clone https://github.com/YeonPotato/filmvault.git
cd filmvault
uv sync

# 실행
uv run filmvault --help
```

`PATH`에 있어야 할 시스템 도구:

- `ffmpeg` / `ffprobe`
- `rsync` (macOS·Linux) 또는 `robocopy` (Windows)
- `rclone` (선택, 클라우드 업로드용)
- `exiftool` (선택, 카메라 메타데이터용)

## 사용법

### 빠른 시작

```bash
# 폴더 안을 바꾸지 않고 내용만 확인
filmvault scan /path/to/videos

# 구조화된 아카이브 레이아웃으로 재배치
filmvault organize /path/to/videos --output /path/to/archive

# AV1 + Film Grain Synthesis 로 아카이브 압축
filmvault compress /path/to/archive --profile balanced

# 위 세 단계를 한 번에
filmvault process /path/to/videos --output /path/to/archive
```

### 출력 구조

`organize` 후 프로젝트 폴더 모양:

```
2026-04-15_ProjectName/
    raw/              # 원본. 일관된 이름 규칙으로 리네임
    proxies/          # 1080p H.265 검토용
    archive/          # AV1 + Film Grain Synthesis
    manifest.json     # BLAKE3 체크섬 + 메타데이터
    MHL/              # ASC Media Hash List XML
```

### 압축 프로파일

| 프로파일     | 코덱          | 목표 VMAF   | 원본 대비 크기 |
|--------------|---------------|-------------|----------------|
| `lossless`   | FFV1 / MKV    | 무손실      | 약 50%         |
| `high`       | AV1 + FGS     | 96 이상     | 약 15%         |
| `balanced`   | AV1 + FGS     | 93 이상     | 약 8%          |
| `aggressive` | AV1 + FGS     | 88 이상     | 약 5%          |

## 설계 원칙

1. 작업 단위는 "폴더" 하나입니다. 자동 마운트 감지 같은 마법 없음 — 처리할 대상을 명시적으로 지정해요.
2. 파괴적 동작은 확인 단계를 거치고, 가능하면 되돌릴 수 있어야 해요.
3. 에러 메시지는 "원인 + 다음에 할 일"을 함께 알려줘요.
4. 자기 설명적 아카이브 — 모든 아카이브 폴더는 도구 없이도 이해할 수 있는 메타데이터를 포함해요.
5. 벤더 락인 없음. 표준만 사용: ASC MHL, MKV, AV1, FFV1.

## 로드맵

- [ ] `scan` — 폴더 내 영상 파일 감지·보고
- [ ] `organize` — 파일명·폴더 구조 정규화
- [ ] `compress` — 프록시·아카이브 복사본 생성
- [ ] `verify` — BLAKE3 해시 재검증
- [ ] `upload` — rclone 통한 클라우드 업로드 (Phase 2)
- [ ] 카메라별 플러그인 (DJI, Blackmagic, RED, Sony)
- [ ] `ab-av1` 기반 장면별 CRF

## 기여

초기 단계 프로젝트입니다. 초기 MVP 이후에 이슈·아이디어·PR을 환영합니다.

## 라이선스

[MIT](LICENSE)
