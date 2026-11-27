import os
import json
import subprocess
import glob
from google import genai

# 1. Load your wizard settings
with open("config.json", "r") as f:
    CONFIG = json.load(f)

client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
NICHE = CONFIG.get("niche", "Entertainment")
CREATORS = CONFIG.get("creators", [])
ACCOUNTS = CONFIG.get("accounts_per_platform", {"youtube": 5, "instagram": 5, "x": 5})

os.makedirs("downloads", exist_ok=True)
os.makedirs("ready_clips", exist_ok=True)

def fetch_latest_creator_videos():
    """Downloads the most recent video + auto-subtitles from each selected creator."""
    for creator_url in CREATORS:
        print(f"Checking creator: {creator_url}")
        cmd = [
            "yt-dlp",
            "--playlist-end", "1",
            "--max-filesize", "300M",
            "--write-auto-sub",
            "--sub-lang", "en",
            "--convert-subs", "srt",
            "-f", "bestvideo[height<=720][ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]",
            "-o", "downloads/%(id)s.%(ext)s",
            creator_url
        ]
        subprocess.run(cmd, check=False)

def pick_viral_clips(srt_text):
    """Asks Gemini to select the best timestamps for the chosen niche & write unique captions per account."""
    prompt = f"""
    You are an autonomous viral video editor specializing in the '{NICHE}' niche.
    Analyze this video transcript with timestamps and pick the top 3 standalone viral moments (30 to 55 seconds each).
    For each clip, generate unique titles/descriptions so they can be distributed across {ACCOUNTS} accounts without duplicate text.

    Return ONLY valid JSON in this exact format:
    [
      {{
        "start": "00:01:15",
        "end": "00:01:58",
        "hook_caption": "Short punchy on-screen hook",
        "account_posts": [
          {{"platform": "youtube", "account_index": 1, "title": "...", "hashtags": "#shorts ..."}},
          {{"platform": "instagram", "account_index": 1, "title": "...", "hashtags": "#reels ..."}}
        ]
      }}
    ]

    Transcript:
    {srt_text[:15000]}
    """
    response = client.models.generate_content(
        model="gemini-2.5-flash",
        contents=prompt,
        config={"response_mime_type": "application/json"}
    )
    return json.loads(response.text)

def render_vertical_clip(video_path, srt_path, clip_data, clip_index):
    """Crops 16:9 video to 9:16 vertical and burns in styled subtitles."""
    base_name = os.path.splitext(os.path.basename(video_path))[0]
    out_file = f"ready_clips/{base_name}_clip_{clip_index}.mp4"
    start = clip_data["start"]
    end = clip_data["end"]

    # Crop center to 9:16 (1080x1920) and burn in subtitles
    vf_filter = (
        f"crop=ih*9/16:ih,scale=1080:1920,"
        f"subtitles={srt_path}:force_style='Fontsize=18,PrimaryColour=&H0000FFFF,Bold=1,Alignment=2,MarginV=60'"
    )

    cmd = [
        "ffmpeg", "-y",
        "-ss", start, "-to", end,
        "-i", video_path,
        "-vf", vf_filter,
        "-c:v", "libx264", "-preset", "fast", "-crf", "23",
        "-c:a", "aac", "-b:a", "128k",
        out_file
    ]
    subprocess.run(cmd, check=True)

    # Save metadata for the multi-account uploader queue
    with open(f"ready_clips/{base_name}_clip_{clip_index}.json", "w") as meta:
        json.dump(clip_data, meta, indent=2)
    print(f"Rendered: {out_file}")

def run_pipeline():
    fetch_latest_creator_videos()
    for video_file in glob.glob("downloads/*.mp4"):
        srt_file = video_file.replace(".mp4", ".en.srt")
        if not os.path.exists(srt_file):
            continue
        with open(srt_file, "r", encoding="utf-8", errors="ignore") as f:
            srt_content = f.read()

        clips = pick_viral_clips(srt_content)
        for idx, clip in enumerate(clips, start=1):
            render_vertical_clip(video_file, srt_file, clip, idx)

if __name__ == "__main__":
    run_pipeline()
