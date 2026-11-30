"""puts a recorded voice-over on the demo video.

    python scripts/add_voice.py path/to/voice.m4a            # any audio file ffmpeg reads (m4a, mp3, wav, ogg)
    python scripts/add_voice.py voice.m4a --offset 0.5       # start the voice half a second in

    python scripts/add_voice.py voice.m4a --video notes/trailer/forgeai_trailer.mp4   # narrate the trailer

writes <video>_voice.mp4 next to the input and, with --publish, copies it into docs/ under the video's own name
(docs/forgeai_demo.mp4 or docs/forgeai_trailer.mp4, the files the hosted page and the readme link to). the picture
is never re-encoded. if the video already has sound (the trailer), it is kept and ducked under the voice. if a voice
runs longer than a silent video, the last frame is held until the voice ends.
"""
import argparse
import re
import shutil
import subprocess
from pathlib import Path

import imageio_ffmpeg

ROOT = Path(__file__).resolve().parent.parent
V = ROOT / "notes" / "video"
FF = imageio_ffmpeg.get_ffmpeg_exe()


def duration(path: Path) -> float:
    err = subprocess.run([FF, "-i", str(path)], capture_output=True, text=True).stderr
    m = re.search(r"Duration: (\d+):(\d+):([\d.]+)", err)
    return int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3]) if m else 0.0


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("voice", type=Path)
    ap.add_argument("--offset", type=float, default=0.0, help="seconds to delay the voice")
    ap.add_argument("--video", type=Path, default=V / "forgeai_demo.mp4")
    ap.add_argument("--publish", action="store_true", help="also replace docs/forgeai_demo.mp4")
    a = ap.parse_args()
    out = a.video.with_name(a.video.stem + "_voice.mp4")
    vd, ad = duration(a.video), duration(a.voice) + a.offset
    delay = int(a.offset * 1000)
    # rumble off, even level, then silence-padded so the picture (not the voice) decides where the video ends
    afilt = f"adelay={delay}|{delay},highpass=f=80,loudnorm=I=-16:TP=-1.5:LRA=11,apad"
    has_audio = "Audio:" in subprocess.run([FF, "-i", str(a.video)], capture_output=True, text=True).stderr
    if has_audio:      # e.g. the trailer: keep its sound, duck it under the voice
        afilt = (f"[1:a]{afilt},asplit=2[vo][key];[0:a]volume=0.8[bed];"
                 f"[bed][key]sidechaincompress=threshold=0.03:ratio=8:attack=15:release=350[duck];"
                 f"[duck][vo]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.9[a]")
    else:
        afilt = f"[1:a]{afilt}[a]"
    cmd = [FF, "-y", "-i", str(a.video), "-i", str(a.voice)]
    if ad > vd + 0.2 and not has_audio:                                  # hold the closing card under a long voice
        cmd += ["-filter_complex", f"[0:v]tpad=stop_mode=clone:stop_duration={ad - vd + 0.5:.2f}[v];{afilt}",
                "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-crf", "20", "-pix_fmt", "yuv420p"]
    else:
        cmd += ["-filter_complex", afilt, "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-shortest"]
    cmd += ["-ar", "48000", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(out)]
    subprocess.run(cmd, check=True)
    print(f"video {vd:.1f}s, voice {ad:.1f}s -> {out} ({out.stat().st_size // 1024} kb)")
    if a.publish:
        dest = ROOT / "docs" / a.video.name
        shutil.copyfile(out, dest)
        print(f"copied to docs/{dest.name} (commit and push to update the hosted video)")


if __name__ == "__main__":
    main()
