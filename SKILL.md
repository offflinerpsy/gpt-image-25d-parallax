---
name: gpt-image-25d-parallax
description: Animate a still photo or illustration into a short 60 fps 2.5D parallax video with GPT Image mattes, source-textured depth layers and a deterministic camera. Use for portraits, artwork, looping hero backgrounds, reels and layered parallax requests.
---

# GPT Image 2.5D Parallax

Use a fresh job directory. Resolve scripts relative to this skill. Check for Python 3.10+, Pillow, NumPy, OpenCV and FFmpeg with libx264. Normalize the source orientation once. Keep the original dimensions, crop and aspect ratio. Work from an opaque source. Choose the subject and a restrained lateral camera move that suits the image.

1. Inspect the image. For a portrait, keep the whole person and anything they wear on the same plane. Keep a couple together if their faces or hands overlap. Start with two planes. Add another only for a distinct foreground object with a meaningful gap in depth.
2. Use the host's GPT Image **edit** capability on the source twice. Request the outputs separately, in PNG, on the full source canvas. Inspect the source before editing. Export image bytes or use returned asset files. When only a chat preview is available, request the two PNG files or use the API route below.
   - **Matte:** Trace [subject] as a solid white silhouette on opaque black. Exact registration with the reference. Retain hair, glasses, clothing and fine edges. Fill internal details in white. Preserve full framing and exclude the background. Save as matte.png. An aligned RGBA cutout with genuine transparency is also accepted.
   - **Clean plate:** Remove [subject] and reconstruct only what was hidden. Continue walls, floor, flag, trees or architecture with matching light and perspective. Keep the rest and the framing fixed. Save as plate.png.
   - Keep the source and both accepted edits for reuse. For another depth plane, repeat the two edits on the previous clean plate, working front to back. Never generate successive video frames with the image model.
3. Inspect each matte over the original and the clean plate at full size. Check fine edges, missed details, aspect ratio and ghost outlines. If the model added padding or moved the subject, correct the registration or regenerate just that asset. Never stretch mismatched framing. For transparent fabric, flying hair and reflections, reduce travel and inspect both extremes.
4. Build the scene using the source, matte and clean plate. The script takes foreground RGB from the source; background replacements are limited to the removed silhouette and its edge. Additional cuts use textures from the preceding composite plate.
   ```sh
   python <skill>/scripts/build_scene.py --source source.png --cut matte.png plate.png --out scene --duration 4 --travel 0.035
   python <skill>/scripts/render_25d_parallax.py --config scene/scene_config.json
   ```
   Append another `--cut MATTE PLATE` for each extra plane in nearest-to-farthest order. Use a fresh scene directory when changing inputs. Use `--long-edge 960` for a preview. Render at the source aspect ratio and at most the source resolution. To change camera or timing, edit the saved JSON and reuse the layers.
5. Compare scene/qa/neutral.png with the source and inspect scene/qa/qa_video_keyframes.png. Check both extremes. Verify decoded frame count, rate, dimensions and duration with ffprobe. Deliver scene/output/parallax_25d_60fps.mp4. Describe actual defects or unverified stages. Background behind a subject is estimated. Geometry-based motion is repeatable with saved layers. H.264 compression and perspective resampling change displayed pixel values.

## Optional Image API

For an explicitly authorized API run, use an existing OPENAI_API_KEY. The two edits are billable and can also be performed in a host with built-in GPT Image. The CLI keeps a per-job cache for resuming.
```sh
python <skill>/scripts/prepare_gpt.py photo.jpg --subject "the couple" --out inputs
```
Use inputs/source.png, inputs/matte.png and inputs/plate.png with the build command. Use --model to select another Image API model that supports edits and the requested custom canvas. Retain the default when uncertain.

Renderer adapted from maobao-ai/banana3-25d-parallax under the included MIT license.
