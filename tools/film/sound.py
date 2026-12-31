#!/usr/bin/env python3
"""Give a film its voices and its music. It needs Python 3.9 or later and ffmpeg.

    python3 tools/film/sound.py inside <folder>               the voices, and inside.times.js for the picture
    python3 tools/film/sound.py inside <folder> <music.mp3>   the same, and <folder>/inside.wav with the music

It reads <film>.lines.js. When each line there has its own second, the picture does not wait for the voice: the script
then writes docs/<film>.vtt, the captions, and no <film>.times.js. A voice costs money: about 14 cents for all lines of "inside". The script pays only for
speech that is not in <folder> yet, so a second run is free. To record a part again, delete its .json file there.
Keep <folder> outside the repository. The key comes from OPENROUTER_API_KEY.
"""
import base64
import hashlib
import json
import os
import re
import subprocess
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
MODEL = "elevenlabs/eleven-v4"
VOICES = {"you": "liam", "guide": "matilda"}
MUSIC = {"run": -25}  # LUFS, and -29 for each other film. The voices are at -16
FIRST, REST, TURN, TAIL = 0.6, 0.5, 0.45, 4.0  # seconds: before the first line, between parts, between speakers, after the end


def spoken(text):
    """A skill name is read as words: /fit-plan-assist becomes fit plan assist."""
    return re.sub(r"/([a-z-]+)", lambda m: m.group(1).replace("-", " "), text)


def parts(lines):
    """Lines of one speaker without a blank line between them are one recording, so the voice flows.

    A line with its own second is a recording of its own."""
    found = []
    for line in lines:
        match = re.match(r"  \['(\w+)', '(you|guide)', '(.*?)'(?:, ([\d.]+))?\],$", line)
        if not match:
            if line.startswith("  ["):
                sys.exit(f"Cannot read this line: {line}")
            found.append(None)
        elif not match.group(4) and found and found[-1] and found[-1][0] == match.group(2):
            found[-1][1].append((match.group(1), spoken(match.group(3))))
        else:
            found.append((match.group(2), [(match.group(1), spoken(match.group(3)))], match.group(4)))
    return [part for part in found if part]


def record(who, text, folder):
    name = hashlib.sha256(f"{MODEL} {VOICES[who]} {text}".encode()).hexdigest()[:12]
    saved = folder / f"{name}.json"
    if not saved.exists():
        body = {"model": MODEL, "voice": VOICES[who], "input": text, "response_format": "mp3", "timestamp_granularities": ["character"]}
        request = urllib.request.Request("https://openrouter.ai/api/v1/audio/speech", json.dumps(body).encode(), {
            "Authorization": "Bearer " + os.environ["OPENROUTER_API_KEY"], "Content-Type": "application/json"})
        with urllib.request.urlopen(request, timeout=120) as answer:
            saved.write_bytes(answer.read())
    data = json.loads(saved.read_text())
    sound = folder / f"{name}.mp3"
    sound.write_bytes(base64.b64decode(data["audio"]))
    if "".join(c["text"] for c in data["characters"]) != text:
        sys.exit(f"The times do not match the text: {text}")
    return sound, data["characters"]


def main(film, folder, music=None):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    clock, times, clips = FIRST, {}, []
    lines = (HERE / f"{film}.lines.js").read_text(encoding="utf-8").splitlines()
    last, script = None, [(who, said, " ".join(words for _, words in said), second) for who, said, second in parts(lines)]
    with ThreadPoolExecutor(4) as pool:
        recordings = list(pool.map(lambda part: record(part[0], part[2], folder), script))
    for (who, said, _, second), (sound, characters) in zip(script, recordings):
        if second:
            if float(second) < clock and last:
                sys.exit(f"{said[0][0]} starts at {second}, but the line before it ends at {clock:.2f}")
            clock = float(second)
        elif last:
            clock += TURN if who != last else REST
        clips.append((sound, clock))
        at = 0
        for key, words in said:
            times[key] = [round(clock + characters[at]["start"], 2), round(clock + characters[at + len(words) - 1]["end"], 2)]
            at += len(words) + 1
        clock, last = clock + characters[-1]["end"], who
    if script[0][3]:
        end = float(re.search(r"^window\.LENGTH = ([\d.]+);", "\n".join(lines), re.MULTILINE).group(1))
        cues = [f"00:{a // 60:02.0f}:{a % 60:06.3f} --> 00:{b // 60:02.0f}:{b % 60:06.3f}\n<v {who.capitalize()}>{text}\n" for (who, _, text, _), (a, b) in zip(script, times.values())]
        (HERE.parent.parent / "docs" / f"{film}.vtt").write_text("\n".join(["WEBVTT\n", *cues]), encoding="utf-8")
    else:
        end = round(clock + TAIL, 2)
        rows = "".join(f"  {key}: {json.dumps(span)},\n" for key, span in times.items())
        (HERE / f"{film}.times.js").write_text(
            f"// Made by sound.py: when the voice starts and ends each line, in seconds.\nwindow.TIMES = {{\n{rows}  END: {end},\n}};\n", encoding="utf-8")

    inputs = [arg for sound, _ in clips for arg in ("-i", str(sound))]
    graph = "".join(f"[{i}]aresample=48000,adelay={int(start * 1000)}:all=1[c{i}];" for i, (_, start) in enumerate(clips))
    graph += "".join(f"[c{i}]" for i in range(len(clips))) + f"amix={len(clips)}:normalize=0,apad=whole_dur={end},loudnorm=I=-16:TP=-1.5:LRA=7,aresample=48000,aformat=channel_layouts=stereo"
    if music:
        # The song ends with the film, so cut any silence at its end first. A short song starts later. It is even, quiet, and it goes lower when somebody speaks.
        length = float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", music]))
        inputs += ["-ss", str(max(0, length - end)), "-i", music]
        graph += f",asplit[say][key];[{len(clips)}]aresample=48000,adelay={int(max(0, end - length) * 1000)}:all=1,acompressor=threshold=-24dB:ratio=3:attack=50:release=600,loudnorm=I={MUSIC.get(film, -29)}:TP=-6:LRA=5,aresample=48000,afade=t=in:d=1.5,afade=t=out:st={end - 0.5}:d=0.5[low];"
        graph += "[low][key]sidechaincompress=threshold=0.03:ratio=3:attack=120:release=900[bed];[say][bed]amix=2:normalize=0:duration=first,alimiter=limit=0.9:level=0"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *inputs, "-filter_complex", graph, "-t", str(end), str(folder / f"{film}.wav")], check=True)
    print(f"{film}: {end} seconds, {len(clips)} recordings")


if __name__ == "__main__":
    if len(sys.argv) not in (3, 4):
        sys.exit(__doc__)
    main(*sys.argv[1:])
