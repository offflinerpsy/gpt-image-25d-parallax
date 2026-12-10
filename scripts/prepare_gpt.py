"""Prepare aligned inputs for the 2.5D renderer using two OpenAI Image API edits."""
import argparse
import base64
import hashlib
import io
import json
import math
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from uuid import uuid4

from PIL import Image, ImageChops, ImageOps

ENDPOINT = "https://api.openai.com/v1/images/edits"
PROMPTS = {
    "matte": (
        "Trace an exact, aligned segmentation matte of {subject}. Fill its entire silhouette "
        "solid white, including all internal details. Make everything outside solid black. "
        "Match the framing, position and edges exactly. Keep fine edge antialiasing. "
        "No new objects, shadows, text, borders, camera changes or internal gray shading."
    ),
    "plate": (
        "Remove {subject} entirely, including traces of its silhouette, and reconstruct the "
        "background that was hidden behind it as a seamless photographic or illustrated clean "
        "plate consistent with the original. Preserve all other details, lighting, perspective, "
        "style and framing. No new subjects, camera movement, reframing, watermark or caption."
    ),
}


def png(image):
    buf = io.BytesIO()
    image.save(buf, format="PNG")
    return buf.getvalue()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def save_atomic(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temp:
        name = Path(temp.name)
        try:
            temp.write(data)
        except BaseException:
            name.unlink(missing_ok=True)
            raise
    try:
        os.replace(name, path)
    finally:
        name.unlink(missing_ok=True)


def edit(canvas_png, size, model, quality, prompt):
    key = os.environ.get("OPENAI_API_KEY")
    if not key:
        raise ValueError("Set OPENAI_API_KEY to use the OpenAI Image API.")
    fields = dict(model=model, prompt=prompt, size=f"{size[0]}x{size[1]}",
                  quality=quality, output_format="png", n="1")
    boundary = uuid4().hex
    parts = []
    for name, value in fields.items():
        header = f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n'
        parts.extend([header.encode(), value.encode(), b"\r\n"])
    header = (f'--{boundary}\r\nContent-Disposition: form-data; name="image[]"; '
              'filename="source.png"\r\nContent-Type: image/png\r\n\r\n')
    parts.extend([header.encode(), canvas_png, f"\r\n--{boundary}--\r\n".encode()])
    req = Request(ENDPOINT, data=b"".join(parts), headers={
        "Authorization": f"Bearer {key}", "Content-Type": f"multipart/form-data; boundary={boundary}"})
    try:
        with urlopen(req, timeout=600) as response:
            encoded = json.load(response)["data"][0]["b64_json"]
        return base64.b64decode(encoded, validate=True)
    except HTTPError as exc:
        rid = exc.headers.get("x-request-id", "unknown")
        raise ValueError(f"OpenAI returned HTTP {exc.code} (request ID {rid}).") from None
    except (KeyError, IndexError, TypeError) as exc:
        raise ValueError("OpenAI returned no PNG data.") from exc


def api_canvas(image):
    width, height = image.size
    if max(width, height) > 3 * min(width, height):
        raise ValueError("The API path supports aspect ratios between 1:3 and 3:1.")
    scale = math.sqrt(1024**2 / (width * height))
    scaled = tuple(round(v * scale) for v in image.size)
    size = [math.ceil(v / 16) * 16 for v in scaled]
    # A narrow rounding difference can place a legal 3:1 input outside the API limit.
    short = size.index(min(size))
    size[short] = max(size[short], math.ceil(max(size) / 48) * 16)
    canvas = Image.new("RGB", size)
    left, top = ((v - s) // 2 for v, s in zip(size, scaled))
    canvas.paste(image.resize(scaled, Image.Resampling.LANCZOS), (left, top))
    return canvas, (left, top, left + scaled[0], top + scaled[1])


def normalize(raw, stage, size, crop, original_size):
    with Image.open(io.BytesIO(raw)) as image:
        if image.format != "PNG" or image.size != size:
            raise ValueError(f"{stage}: API returned an unexpected canvas or file format.")
        rgba = image.convert("RGBA")
    if rgba.getchannel("A").getextrema() != (255, 255):
        raise ValueError(f"{stage}: expected an opaque image.")
    result = rgba.convert("RGB").crop(crop)
    if stage == "matte":
        red, green, blue = result.split()
        for channel in (green, blue):
            diffs = ImageChops.difference(red, channel).histogram()
            if sum(diffs[25:]) > 0.01 * sum(diffs):
                raise ValueError("matte: the API returned a color image.")
        result = result.convert("L")
        hist = result.histogram()
        total = sum(hist)
        if min(sum(hist[:32]), sum(hist[224:])) < 0.001 * total or sum(hist[32:224]) > 0.20 * total:
            raise ValueError("matte: expected a white silhouette on solid black.")
    return png(result.resize(original_size, Image.Resampling.LANCZOS))


def prepare(source, output, subject, model, quality):
    with Image.open(source) as image:
        image = ImageOps.exif_transpose(image)
        if image.convert("RGBA").getchannel("A").getextrema() != (255, 255):
            raise ValueError("Use an opaque source image for scene decomposition.")
        image = image.convert("RGB")
    canvas, crop = api_canvas(image)
    source_png = png(image)
    upload = png(canvas)
    config = digest(json.dumps([digest(source_png), digest(upload), subject, model, quality,
                                PROMPTS, 1], sort_keys=True).encode())
    output.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(output / ".gpt-layers.sqlite3", isolation_level=None, timeout=2)
    try:
        db.execute("CREATE TABLE IF NOT EXISTS cache (stage TEXT PRIMARY KEY, hash TEXT NOT NULL)")
        for stage in ("source", "matte", "plate"):
            db.execute("BEGIN IMMEDIATE")
            run = db.execute("SELECT hash FROM cache WHERE stage='config'").fetchone()
            if run and run[0] != config:
                raise ValueError("Source or settings changed. Choose a new output directory.")
            if not run:
                if any((output / f"{s}.png").exists() for s in ("source", "matte", "plate")):
                    raise ValueError("Output contains existing layers. Choose a new output directory.")
                db.execute("INSERT INTO cache VALUES ('config', ?)", (config,))
            dest = output / f"{stage}.png"
            cached = db.execute("SELECT hash FROM cache WHERE stage=?", (stage,)).fetchone()
            if cached and dest.is_file() and digest(dest.read_bytes()) == cached[0]:
                db.commit()
                continue
            data = source_png
            if stage != "source":
                print(f"Requesting {stage} from {model}...", flush=True)
                raw = edit(upload, canvas.size, model, quality, PROMPTS[stage].format(subject=subject))
                data = normalize(raw, stage, canvas.size, crop, image.size)
            save_atomic(dest, data)
            db.execute("INSERT OR REPLACE INTO cache VALUES (?, ?)", (stage, digest(data)))
            db.commit()
    finally:
        db.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--subject", required=True, help="Describe exactly which foreground object to isolate.")
    parser.add_argument("--out", type=Path, required=True, help="Fresh directory, reused to resume the same job.")
    parser.add_argument("--model", default="gpt-image-2.5-sunburst")
    parser.add_argument("--quality", choices=("low", "medium", "high"), default="medium")
    args = parser.parse_args()
    if not args.subject.strip():
        parser.error("--subject must describe the foreground object")
    try:
        prepare(args.source, args.out, args.subject.strip(), args.model, args.quality)
    except (OSError, ValueError, sqlite3.Error, URLError) as exc:
        sys.exit(f"Layer preparation failed: {exc}")


if __name__ == "__main__":
    main()
