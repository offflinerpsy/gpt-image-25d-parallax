"""Build source-textured depth planes from ordered matte / clean-plate image pairs."""
import argparse
import json
import tempfile
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageFilter, ImageOps


def read_image(path, size=None):
    with Image.open(path) as im:
        im = ImageOps.exif_transpose(im).copy()
    if size and im.size != size:
        if abs(im.width * size[1] / (im.height * size[0]) - 1) > 0.005:
            raise ValueError(f"{path}: aspect ratio differs from source. Re-export aligned to the full canvas.")
        im = im.resize(size, Image.Resampling.LANCZOS)
    return im


def read_matte(path, size):
    im = read_image(path, size)
    if "A" in im.getbands() and im.getchannel("A").getextrema()[0] < 255:
        alpha = im.getchannel("A")
    else:
        rgb = np.asarray(im.convert("RGB"))
        if np.mean(rgb.max(2) - rgb.min(2) > 15) > 0.02:
            raise ValueError(f"{path}: expected grayscale matte or cutout with an alpha channel.")
        alpha = im.convert("L")
    arr = np.asarray(alpha)
    if (arr < 12).mean() < 0.001 or (arr > 243).mean() < 0.001:
        raise ValueError(f"{path}: expected both a black background and a white subject.")
    # Model mattes often contain near-white/black noise in solid interiors.
    return alpha.point([max(0, min(255, round((v - 6) * 255 / 243))) for v in range(256)])


def build(source, cuts, output, long_edge, duration, travel):
    original = read_image(source).convert("RGB")
    w, h = original.size
    scale = min(1, long_edge / max(w, h))
    width, height = (2 * int(v * scale / 2) for v in (w, h))
    if min(width, height) < 16:
        raise ValueError("Image dimensions are too small for this render.")
    if output.exists():
        raise FileExistsError(f"Choose a new scene directory: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        stage = Path(tmp) / "scene"
        layers = stage / "layers"
        qa = stage / "qa"
        layers.mkdir(parents=True)
        qa.mkdir()
        remaining = original.copy()
        foregrounds = []
        for i, (mask_path, plate_path) in enumerate(cuts, 1):
            alpha = read_matte(mask_path, original.size)
            plate = read_image(plate_path, original.size).convert("RGB")
            fg = remaining.copy()
            fg.putalpha(alpha)
            fg.save(layers / f"cut-{i}.png")
            foregrounds.append(fg)
            # Restrict generative changes to the removed silhouette and its narrow fringe.
            fringe = max(4, min(25, round(min(w, h) * 0.021)))
            support = alpha.point(lambda v: 255 if v > 12 else 0)
            support = Image.fromarray(cv2.dilate(np.asarray(support),
                cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * fringe + 1, 2 * fringe + 1))))
            support = support.filter(ImageFilter.GaussianBlur(fringe / 3))
            remaining = Image.composite(plate, remaining, support)

        remaining.save(layers / "background.png")
        composite = remaining.convert("RGBA")
        for fg in reversed(foregrounds):
            composite.alpha_composite(fg)
        composite.convert("RGB").save(qa / "neutral.png")
        f = max(width, height)
        # Equal increments of inverse depth give evenly spaced screen displacements.
        items = [{"file": "background.png", "z": 4 * f}]
        for level, idx in enumerate(range(len(cuts), 0, -1), 1):
            inverse_depth = 0.25 + 0.75 * level / len(cuts)
            items.append({"file": f"cut-{idx}.png", "z": f / inverse_depth})
        cfg = dict(width=width, height=height, fps=60, duration=duration, focal_length=f,
                   base_zoom=1.015 + 2.2 * travel, vignette=0,
                   camera=dict(amp_x=width * travel, amp_y=height * travel * 0.19,
                               dolly_z=f * travel * 0.28, yaw_deg=0, pitch_deg=0),
                   layers=items, fx={"type": "none"})
        (stage / "scene_config.json").write_text(json.dumps(cfg, indent=2), encoding="utf-8")
        stage.rename(output)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source", type=Path, required=True)
    p.add_argument("--cut", metavar=("MATTE", "PLATE"), nargs=2, action="append", required=True,
                   help="Front to back. Each plate removes this cut from the preceding plate.")
    p.add_argument("--out", type=Path, required=True, help="A fresh scene directory.")
    p.add_argument("--long-edge", type=int, default=1920, help="Maximum render edge. Never upscale.")
    p.add_argument("--duration", type=float, default=4)
    p.add_argument("--travel", type=float, default=0.035, help="Lateral camera amplitude as a fraction of width.")
    a = p.parse_args()
    if not (16 <= a.long_edge <= 4096 and 0.25 <= a.duration <= 60 and 0 <= a.travel <= 0.12):
        p.error("Use a 16–4096 px edge, 0.25–60 s duration and travel from 0 to 0.12.")
    try:
        build(a.source, a.cut, a.out, a.long_edge, a.duration, a.travel)
    except (OSError, ValueError) as e:
        p.exit(1, f"{e}\n")
    print(a.out / "scene_config.json")


if __name__ == "__main__":
    main()
