# Music-Driven Video Remixer

A minimal local-first web app that uploads one music file and one video file, estimates a simple pitch timeline, reorders 1-second video clips to follow the music pitch pattern, replaces the remixed video audio with the uploaded music, and exports a final MP4.

## MVP limitations

- Music is trimmed to 30 seconds.
- Video is trimmed to 60 seconds.
- Clip length is fixed at 1 second.
- Output is capped at a 720p bounding box.
- Pitch detection is a dominant-pitch approximation using CPU-friendly signal processing.
- No source separation, no required neural models, no database, and no authentication.
- Local folders store uploads, job JSON, and outputs.

## Why Vercel is frontend-only

Vercel should deploy only `frontend/`. The FFmpeg, Python, pitch analysis, and video rendering work can take too long and needs local binaries, so the MVP runs that processing through `server/` and `worker/` on your computer.

## Requirements

- Node.js 18+
- Python 3.10+
- FFmpeg and ffprobe installed and available in your terminal

Install FFmpeg:

```bash
# macOS
brew install ffmpeg

# Ubuntu/Debian
sudo apt-get update && sudo apt-get install ffmpeg

# Windows
# Install from https://ffmpeg.org/download.html and add ffmpeg/bin to PATH.
```

## Local setup

Install worker dependencies:

```bash
cd worker
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Windows activation:

```bash
.venv\Scripts\activate
```

Install and run the server:

```bash
cd server
npm install
npm run dev
```

Install and run the frontend:

```bash
cd frontend
npm install
npm run dev
```

Open the Vite URL, usually `http://localhost:5173`.

## GPU mode

GPU mode is optional and off by default. The app works without CUDA, PyTorch, or a GPU. If `useGpu` is enabled and PyTorch is installed with CUDA support, the worker can select CUDA for future optional pitch model logic only. FFmpeg encoding, clipping, stitching, and final rendering stay on CPU.

You can also set the server default:

```bash
USE_GPU=false npm run dev
```

## Deploying the frontend to Vercel

Upload the full codebase to GitHub, then create a Vercel project using `frontend/` as the root directory. Build command:

```bash
npm run build
```

Output directory:

```bash
dist
```

For a remote API later, set `VITE_API_BASE_URL` in Vercel. For the MVP, the frontend talks to your local server at `http://localhost:3001`.

## Future storage and worker hosting

Cloudflare R2 can replace local `uploads/` and `outputs/` for uploaded music, uploaded videos, and final MP4 files.

RunPod, AWS EC2, or another backend machine can replace the local worker when jobs need hosted CPU/GPU processing. Heavy ML models should stay behind explicit flags and should not be required for the MVP.
