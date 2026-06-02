"""
Auto-detect and extract animation frames from a sprite sheet.

Algorithm:
  1. Background = top-left pixel colour.
  2. Find horizontal row segments by scanning a narrow left slice for
     near-zero density rows (avoids interference from body-part columns).
  3. In each row segment find column segments (full-width scan).
  4. Walk segments left-to-right; stop when the gap to the next segment
     exceeds 1.5× the running average sprite width — that gap marks the
     boundary between the main animation and body-part/variant columns.
  5. Skip any animation that resolves to ≤1 frame (static sprites).
  6. Make background pixels transparent and scale to SCALE×.

Results are cached under frames/<stem>/ so extraction runs once.
"""

import os
from pathlib import Path
import numpy as np
from PIL import Image

SCALE       = 4
MIN_WIDTH = 28  # px — filters text labels and tiny fragments
MAX_GAP   = 10  # px — intra-frame gaps are 1-9px; body-part gaps are 11px+


def _find_row_segments(mask: np.ndarray) -> list[tuple[int, int]]:
    """Return (r_start, r_end) pairs for contiguous non-empty rows.
    Uses a left-slice (first 40 % of columns) to ignore body-part noise."""
    width = mask.shape[1]
    left_slice = mask[:, : max(1, int(width * 0.4))]
    row_sums = left_slice.sum(axis=1)

    # A row is a gap if it has fewer than 1% of the slice width in filled pixels.
    # Fixed small counts (1-2px) are sprite-border noise, not real content.
    gap_threshold = max(2, left_slice.shape[1] // 100)
    segs: list[tuple[int, int]] = []
    in_seg = False
    for i, v in enumerate(row_sums):
        if v > gap_threshold and not in_seg:
            in_seg = True
            start = i
        elif v <= gap_threshold and in_seg:
            in_seg = False
            segs.append((start, i - 1))
    if in_seg:
        segs.append((start, len(row_sums) - 1))
    return segs


def _find_col_segments(mask: np.ndarray, r0: int, r1: int) -> list[tuple[int, int]]:
    sub = mask[r0 : r1 + 1, :]
    col_sums = sub.sum(axis=0)
    segs: list[tuple[int, int]] = []
    in_seg = False
    for i, v in enumerate(col_sums):
        if v > 0 and not in_seg:
            in_seg = True
            start = i
        elif v == 0 and in_seg:
            in_seg = False
            segs.append((start, i - 1))
    if in_seg:
        segs.append((start, len(col_sums) - 1))
    return [(c0, c1) for c0, c1 in segs if c1 - c0 + 1 >= MIN_WIDTH]


def _contiguous_frames(segs: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """Keep segments from the left until a gap > MAX_GAP pixels."""
    if not segs:
        return []
    result = [segs[0]]
    for c0, c1 in segs[1:]:
        if c0 - result[-1][1] - 1 > MAX_GAP:
            break
        result.append((c0, c1))
    return result


def _make_transparent(img: Image.Image, bg_rgb: tuple[int, int, int]) -> Image.Image:
    rgba = img.convert("RGBA")
    data = np.array(rgba)
    is_bg = (
        (data[:, :, 0] == bg_rgb[0])
        & (data[:, :, 1] == bg_rgb[1])
        & (data[:, :, 2] == bg_rgb[2])
    )
    data[is_bg, 3] = 0
    return Image.fromarray(data)


def _shared_trim(arrays: list[np.ndarray]) -> tuple[int, int]:
    """Return (top, bottom) row indices to apply uniformly across all frames.

    Scans every frame together so the crop is identical for all — this
    preserves per-frame vertical offsets (e.g. a jump arc) as transparent
    padding rather than destroying them with per-frame tight-cropping.

    A row is trimmed only if it is an artifact in EVERY frame:
      - fully transparent in all frames, OR
      - contains only near-black pixels (max channel < 40) in all frames.
    """
    height = arrays[0].shape[0]

    def all_artifact(row: int) -> bool:
        for arr in arrays:
            alpha_row = arr[row, :, 3]
            opaque = alpha_row > 0
            if not opaque.any():
                continue  # transparent in this frame — keep checking others
            if not bool((arr[row, :, :3][opaque].max(axis=1) < 40).all()):
                return False  # real content in at least one frame → keep row
        return True  # artifact or empty in every frame

    top = 0
    while top < height and all_artifact(top):
        top += 1
    bottom = height
    while bottom > top and all_artifact(bottom - 1):
        bottom -= 1
    return top, bottom


def extract(sheet_path: str, scale: int = SCALE) -> list[list[str]]:
    """Return list of animations; each animation is a list of PNG file paths.

    Results are cached under frames/<sheet_stem>/. Pass scale to override."""
    sheet_path = Path(sheet_path)
    cache_dir = Path(__file__).parent / "frames" / sheet_path.stem
    marker = cache_dir / ".done"

    if marker.exists():
        # Load from cache
        anims: list[list[str]] = []
        for anim_dir in sorted(cache_dir.iterdir()):
            if not anim_dir.is_dir():
                continue
            frames = sorted(str(p) for p in anim_dir.glob("*.png"))
            if len(frames) > 1:
                anims.append(frames)
        return anims

    # Extract
    cache_dir.mkdir(parents=True, exist_ok=True)
    img = Image.open(sheet_path)
    arr = np.array(img.convert("RGBA"))
    bg_rgb = tuple(arr[0, 0, :3].tolist())
    mask = np.any(arr[:, :, :3] != np.array(bg_rgb), axis=2).astype(int)

    row_segs = _find_row_segments(mask)
    anim_idx = 0
    anims: list[list[str]] = []

    for r0, r1 in row_segs:
        col_segs = _find_col_segments(mask, r0, r1)
        frames_cols = _contiguous_frames(col_segs)
        if len(frames_cols) <= 1:
            continue  # skip static / single-frame rows

        anim_dir = cache_dir / f"anim_{anim_idx:02d}"
        anim_dir.mkdir(exist_ok=True)
        frame_paths: list[str] = []

        # Build all transparent arrays first so we can compute a shared trim.
        raw = []
        for c0, c1 in frames_cols:
            crop = img.crop((c0, r0, c1 + 1, r1 + 1))
            raw.append(np.array(_make_transparent(crop, bg_rgb)))

        top, bottom = _shared_trim(raw)

        for fi, arr in enumerate(raw):
            trimmed = Image.fromarray(arr[top:bottom])
            w, h = trimmed.size
            scaled = trimmed.resize((w * scale, h * scale), Image.NEAREST)
            path = str(anim_dir / f"frame_{fi:02d}.png")
            scaled.save(path)
            frame_paths.append(path)

        anims.append(frame_paths)
        anim_idx += 1

    marker.touch()
    return anims


def load_anim_sets(sheet_path: str) -> dict[str, list[str]]:
    """Return {anim_name: [frame_path, ...]} for all multi-frame animations."""
    anims = extract(sheet_path)
    return {f"anim_{i:02d}": frames for i, frames in enumerate(anims)}
