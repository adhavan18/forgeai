"""turns notes/video/raw.webm + marks.json into the final mp4: the long live build is sped up to ~25 seconds,
everything else stays real time. output: notes/video/forgeai_demo.mp4 (h.264, 30 fps)."""
import json
import subprocess
from pathlib import Path

import imageio_ffmpeg

ROOT = Path(__file__).resolve().parent.parent
V = ROOT / "notes" / "video"
FF = imageio_ffmpeg.get_ffmpeg_exe()


def main() -> None:
    marks = {m["name"]: m["t"] for m in json.loads((V / "marks.json").read_text(encoding="utf-8"))}
    a = marks["build_start"] + 4.0           # keep the first seconds of the live pipeline at real speed
    b = marks["build_end"]
    build = max(1.0, b - a)
    factor = min(1.0, 32.0 / build)          # squeeze the build into ~32 s (time to narrate the eight stages)
    end = marks.get("end")                   # cut on the closing card, nothing after it
    parts = [(0, a, 1.0), (a, b, factor), (b, end, 1.0)]
    total = a + (b - a) * factor + ((end - b) if end else 0)
    filt, labels = [], []
    for i, (s, e, f) in enumerate(parts):
        trim = f"trim=start={s}" + (f":end={e}" if e else "")
        filt.append(f"[0:v]{trim},setpts=(PTS-STARTPTS)*{f:.5f},fps=30[v{i}]")
        labels.append(f"[v{i}]")
    fade = f",fade=t=out:st={total - 0.8:.2f}:d=0.8" if end else ""
    filt.append(f"{''.join(labels)}concat=n={len(parts)}:v=1:a=0{fade}[out]")
    out = V / "forgeai_demo.mp4"
    subprocess.run([FF, "-y", "-i", str(V / "raw.webm"), "-filter_complex", ";".join(filt), "-map", "[out]",
                    "-c:v", "libx264", "-preset", "slow", "-crf", "20", "-pix_fmt", "yuv420p", "-movflags", "+faststart",
                    str(out)], check=True)
    dur = subprocess.run([FF, "-i", str(out)], capture_output=True, text=True).stderr
    line = next((l for l in dur.splitlines() if "Duration" in l), "")
    print(f"build {build:.0f}s squeezed x{1 / factor:.0f}; wrote {out} ({out.stat().st_size // 1024} kb) {line.strip()}")


if __name__ == "__main__":
    main()
