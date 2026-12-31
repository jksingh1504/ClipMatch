# ClipMatch — local reference-guided editor

## Windows setup
1. Install Python 3.10+ from python.org, with Add Python to PATH enabled.
2. Install FFmpeg (including ffprobe) and add its bin directory to PATH. Verify in a new terminal: `ffmpeg -version` and `ffprobe -version`.
3. Clone this repository, open PowerShell in the folder, run `py app.py` (or `python app.py`).
4. Open http://127.0.0.1:8765 in your browser. Keep the terminal open.
5. Select reference and clips, then Generate video. Download the MP4 and optional JSON edit plan.

## Optional local AI
Install Ollama for Windows from ollama.com. Start Ollama, then in a new terminal run:
```
ollama pull qwen2.5vl:3b
ollama pull deepseek-r1:7b
```
Check the models with `ollama list`. Enable the AI checkbox in the app. Downloads require internet and several GB of disk; inference runs locally. On 16 GB RAM close other heavy apps. CPU inference can take a long time. Model availability and licensing are subject to the model distributors' terms. If Ollama is not running, AI mode will fail; turn it off for basic mode.

## What it does
Detects hard cuts in the reference, selects raw clips in rotation (or uses local vision captions and DeepSeek to choose clips), trims/loops clips to match scene lengths, and exports a silent 720p 30fps MP4. AI samples only the middle frame of each reference scene and each raw clip. It does not replicate transitions, music, text, color grading, speed ramps, or precise action. Reference and clip audio are not included. Use short reference videos for the first test. Results may differ from the reference; scene detection is approximate. AI matching is optional, not guaranteed. Clips shorter than a scene loop. Output is stored in projects/<job id> along with uploads and plan.json; delete project folders manually when no longer needed. Intermediate files may remain after errors. Keep enough free disk space. Server binds to localhost only; do not expose it to the internet.

## Troubleshooting
- Missing ffmpeg/ffprobe: install and reopen terminal after updating PATH.
- AI connection error: start Ollama and pull both models.
- Slow processing: use shorter clips, close other apps, or disable AI.
- Stop server with Ctrl+C. Restart with the same command.
