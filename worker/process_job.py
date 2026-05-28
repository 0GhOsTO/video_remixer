import argparse
import json
import math
import os
import shutil
import subprocess
import sys
from pathlib import Path

import librosa
import numpy as np

MUSIC_SECONDS = 30
VIDEO_SECONDS = 60
CLIP_SECONDS = 1
SCALE_720P = "scale='if(gt(iw/ih,16/9),min(1280,iw),-2)':'if(gt(iw/ih,16/9),-2,min(720,ih))'"


def parse_bool(value):
    return str(value).lower() in {"1", "true", "yes", "on"}


def run(cmd):
    result = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if result.returncode != 0:
      raise RuntimeError(result.stderr.strip() or f"Command failed: {' '.join(cmd)}")
    return result


def ffmpeg(*args):
    return run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *args])


def ffprobe_duration(path):
    result = run([
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(path),
    ])
    try:
        return float(result.stdout.strip())
    except ValueError:
        return 0.0


class Job:
    def __init__(self, job_id, jobs_dir):
        self.job_id = job_id
        self.path = Path(jobs_dir) / f"{job_id}.json"

    def update(self, status, message, progress=None, error=None, output_url=None):
        data = {}
        if self.path.exists():
            data = json.loads(self.path.read_text())
        data.update({"status": status, "message": message})
        if progress is not None:
            data["progress"] = progress
        if error:
            data["error"] = error
        if output_url:
            data["outputUrl"] = output_url
        self.path.write_text(json.dumps(data, indent=2))


def select_device(use_gpu):
    device = "cpu"
    try:
        import torch

        device = "cuda" if use_gpu and torch.cuda.is_available() else "cpu"
        if device == "cuda":
            torch.cuda.empty_cache()
    except Exception:
        device = "cpu"
    return device


def extract_audio(input_path, output_path, duration=None, start=None):
    cmd = ["-i", str(input_path), "-vn", "-ac", "1", "-ar", "22050"]
    if start is not None:
        cmd = ["-ss", str(start), *cmd]
    if duration is not None:
        cmd.extend(["-t", str(duration)])
    cmd.extend([str(output_path)])
    ffmpeg(*cmd)


def estimate_pitch(audio_path):
    try:
        y, sr = librosa.load(audio_path, sr=22050, mono=True)
        if len(y) < sr // 8 or float(np.max(np.abs(y))) < 0.005:
            return None
        f0 = librosa.yin(y, fmin=librosa.note_to_hz("C2"), fmax=librosa.note_to_hz("C7"), sr=sr)
        f0 = f0[np.isfinite(f0)]
        if len(f0) == 0:
            return None
        return float(np.median(f0))
    except Exception:
        return None


def music_pitch_timeline(music_audio, work_dir, duration):
    pitches = []
    segments = max(1, math.ceil(duration / CLIP_SECONDS))
    for i in range(segments):
        segment_audio = work_dir / f"music_{i:03d}.wav"
        extract_audio(music_audio, segment_audio, duration=CLIP_SECONDS, start=i * CLIP_SECONDS)
        pitches.append(estimate_pitch(segment_audio))
    return pitches


def make_video_clip(video_path, clip_path, start):
    ffmpeg(
        "-ss",
        str(start),
        "-i",
        str(video_path),
        "-t",
        str(CLIP_SECONDS),
        "-vf",
        SCALE_720P,
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-ar",
        "44100",
        "-ac",
        "2",
        str(clip_path),
    )


def split_and_analyze_video(video_path, work_dir, duration):
    clips = []
    count = max(1, math.floor(duration / CLIP_SECONDS))
    for i in range(count):
        clip = work_dir / f"clip_{i:03d}.mp4"
        audio = work_dir / f"clip_{i:03d}.wav"
        make_video_clip(video_path, clip, i * CLIP_SECONDS)
        extract_audio(clip, audio, duration=CLIP_SECONDS)
        clips.append({"path": clip, "pitch": estimate_pitch(audio), "index": i})
    return clips


def choose_clip(target_pitch, clips, fallback_index):
    pitched = [clip for clip in clips if clip["pitch"] is not None]
    if target_pitch is None or not pitched:
        return clips[fallback_index % len(clips)]
    return min(pitched, key=lambda clip: abs(clip["pitch"] - target_pitch))


def concat_clips(selected, concat_list, output_path):
    lines = [f"file '{clip['path'].resolve().as_posix()}'" for clip in selected]
    concat_list.write_text("\n".join(lines) + "\n")
    ffmpeg(
        "-f",
        "concat",
        "-safe",
        "0",
        "-i",
        str(concat_list),
        "-c",
        "copy",
        str(output_path),
    )


def replace_audio(video_path, music_path, output_path):
    ffmpeg(
        "-i",
        str(video_path),
        "-i",
        str(music_path),
        "-map",
        "0:v:0",
        "-map",
        "1:a:0",
        "-shortest",
        "-vf",
        SCALE_720P,
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        str(output_path),
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--job-id", required=True)
    parser.add_argument("--music", required=True)
    parser.add_argument("--video", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--jobs-dir", required=True)
    parser.add_argument("--use-gpu", default="false")
    args = parser.parse_args()

    job = Job(args.job_id, args.jobs_dir)
    music_path = Path(args.music)
    video_path = Path(args.video)
    output_path = Path(args.output)
    work_dir = music_path.parent / "work"

    try:
        if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
            raise RuntimeError("FFmpeg and ffprobe must be installed and available in PATH.")
        if not music_path.exists() or not video_path.exists():
            raise RuntimeError("Input files are missing.")

        work_dir.mkdir(parents=True, exist_ok=True)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        device = select_device(parse_bool(args.use_gpu))
        job.update("processing", f"Processing on {device}", 10)

        trimmed_music = work_dir / "music_trimmed.m4a"
        trimmed_video = work_dir / "video_trimmed.mp4"
        music_wav = work_dir / "music_trimmed.wav"
        stitched = work_dir / "stitched.mp4"
        concat_list = work_dir / "concat.txt"

        ffmpeg("-i", str(music_path), "-t", str(MUSIC_SECONDS), "-vn", "-c:a", "aac", str(trimmed_music))
        ffmpeg(
            "-i",
            str(video_path),
            "-t",
            str(VIDEO_SECONDS),
            "-vf",
            SCALE_720P,
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            str(trimmed_video),
        )
        extract_audio(trimmed_music, music_wav)

        music_duration = min(ffprobe_duration(trimmed_music), MUSIC_SECONDS)
        video_duration = min(ffprobe_duration(trimmed_video), VIDEO_SECONDS)
        if music_duration <= 0 or video_duration <= 0:
            raise RuntimeError("Could not read media duration.")

        job.update("processing", "Analyzing music pitch", 30)
        music_pitches = music_pitch_timeline(music_wav, work_dir, music_duration)

        job.update("processing", "Splitting and analyzing video clips", 55)
        clips = split_and_analyze_video(trimmed_video, work_dir, video_duration)
        if not clips:
            raise RuntimeError("No usable video clips were created.")

        job.update("processing", "Matching clips to music", 70)
        selected = [choose_clip(pitch, clips, index) for index, pitch in enumerate(music_pitches)]

        job.update("processing", "Stitching clips", 82)
        concat_clips(selected, concat_list, stitched)

        job.update("processing", "Replacing audio and writing MP4", 92)
        replace_audio(stitched, trimmed_music, output_path)

        output_url = f"/api/outputs/{output_path.name}"
        job.update("complete", "Complete", 100, output_url=output_url)
    except Exception as exc:
        job.update("failed", "Job failed", error=str(exc))
        print(str(exc), file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
