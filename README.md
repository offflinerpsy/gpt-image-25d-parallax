# GPT Image 2.5D Parallax

Turn one photograph or illustration into a looping 60 fps MP4 with GPT Image and a local perspective renderer. Give the agent your image and say **“Make a four-second parallax loop. Keep the faces from the original photo.”**

GPT Image traces a matte and reconstructs the hidden background. The foreground takes its color from the source photograph. OpenCV projects the saved layers at different depths and FFmpeg encodes the video. Render additional versions from those layers without more image edits. Expect to check the matte around hair, glass and fine edges. The background behind a subject is an estimate.

[Watch the Grace Hopper example (4 seconds, H.264)](examples/grace-hopper.mp4) · [See the source, matte, clean plate and contour](examples/grace-hopper-layers.jpg)

## Install for a Codex project

Run in your project:
```sh
git clone https://github.com/offflinerpsy/gpt-image-25d-parallax.git .agents/skills/gpt-image-25d-parallax
python -m pip install -r .agents/skills/gpt-image-25d-parallax/requirements.txt
ffmpeg -version
```
Use Python 3.10 or newer, FFmpeg with libx264, and ffprobe on PATH. A host with GPT Image editing and filesystem access can run the built-in route without an OpenAI API key. See [SKILL.md](SKILL.md) for prompts, QA and multi-plane preparation.

## Run from the repository

Bring source.png, a white-on-black subject matte.png and an aligned clean background plate.png. Alternatively prepare them with the optional OpenAI Image API adapter using an authorized OPENAI_API_KEY:
```sh
python scripts/prepare_gpt.py photo.jpg --subject "the person in the foreground" --out inputs
python scripts/build_scene.py --source inputs/source.png --cut inputs/matte.png inputs/plate.png --out scene
python scripts/render_25d_parallax.py --config scene/scene_config.json
```

Each extra depth plane gets another matte/plate pair extracted from the previous clean plate; append each pair with another `--cut`, nearest first. The default scene is 4 seconds at 60 fps and preserves the photo aspect ratio. `--travel` controls motion and `--long-edge` caps resolution. The output directory contains the MP4, and the QA directory contains the neutral composite and sampled camera positions. The input preparation directory caches successful API edits. API billing is separate from ChatGPT.

## Example and credits

The example uses two built-in GPT Image edits on a 512 × 600 U.S. Navy portrait of Grace Hopper by James S. Davis. The 240 frames were rendered from the resulting fixed layers. [Original photograph and public-domain record](https://commons.wikimedia.org/wiki/File:Grace_Hopper.jpg).

Adapted from [maobao-ai/banana3-25d-parallax](https://github.com/maobao-ai/banana3-25d-parallax). The original MIT license and project history are retained. The original Antigravity instructions remain in [README_en.md](README_en.md).
