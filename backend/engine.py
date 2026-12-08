"""CPU media analysis and rendering."""
from array import array
from collections import Counter
from pathlib import Path
import json
import math
import os
import re
import subprocess
import sys
import time
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parents[1]
UPLOADS = ROOT / "data" / "uploads"
OUTPUTS = ROOT / "data" / "outputs"
TEMP = ROOT / "data" / "temp"
MODELS = ROOT / "models"
PIP = ROOT / "cache" / "pip"
NPM = ROOT / "cache" / "npm"
THREADS = 2
EXISTING_MODELS = Path("E:/AI-Models/HuggingFace/hub")

def model_path(size):
    from huggingface_hub import snapshot_download
    repo = f"Systran/faster-whisper-{size}"
    local = local_path(MODELS / size)
    required = ("model.bin", "config.json", "tokenizer.json", "vocabulary.txt")
    snapshots = EXISTING_MODELS / f"models--Systran--faster-whisper-{size}" / "snapshots"
    candidates = [local, *sorted(snapshots.glob("*"))]
    for directory in candidates:
        if all((directory / name).is_file() for name in required):
            return str(directory)
    return snapshot_download(repo, local_dir=local, allow_patterns=list(required), token=False)

INPUT = ["-protocol_whitelist", "file", "-format_whitelist",
         "mov,matroska,webm,avi,mpegts,flv,asf,mpeg,m4v"]

def local_path(path):
    path = path.absolute()
    if path.resolve() != path or not path.is_relative_to(ROOT):
        raise RuntimeError(f"Unexpected storage path: {path}")
    return path

def configure():
    for directory in (UPLOADS, OUTPUTS, TEMP, MODELS, PIP, NPM, ROOT / "data/database", ROOT / "cache/huggingface"):
        local_path(directory)
        directory.mkdir(parents=True, exist_ok=True)
    os.environ.update(HF_HOME=str(ROOT / "cache" / "huggingface"), HF_HUB_CACHE=str(ROOT / "cache" / "huggingface" / "hub"),
                      HF_XET_CACHE=str(ROOT / "cache" / "huggingface" / "xet"), HF_HUB_DISABLE_SYMLINKS_WARNING="1",
                      PIP_CACHE_DIR=str(PIP), npm_config_cache=str(NPM), TEMP=str(TEMP),
                      TMP=str(TEMP), TMPDIR=str(TEMP), PYTHONDONTWRITEBYTECODE="1",
                      OMP_NUM_THREADS=str(THREADS))

class Cancelled(Exception):
    pass

def run(args, work, cancel, *, capture=False, allow_failure=False, tick=None):
    """Log to disk so a quiet or noisy child can both be cancelled."""
    log = work / "command.log"
    progress = work / "progress.txt"
    progress.unlink(missing_ok=True)
    if cancel.is_set():
        raise Cancelled()
    with log.open("wb") as stream, subprocess.Popen(
        args, cwd=work, stdout=stream, stderr=subprocess.STDOUT,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)
    ) as child:
        try:
            while child.poll() is None:
                if cancel.wait(.2):
                    raise Cancelled()
                if tick and progress.exists():
                    values = re.findall(r"out_time_us=(\d+)", progress.read_text(errors="replace"))
                    if values:
                        tick(int(values[-1]) / 1_000_000)
        finally:
            if child.poll() is None:
                # yt-dlp can launch FFmpeg or Node during imports.
                if os.name == "nt":
                    subprocess.run(["taskkill", "/PID", str(child.pid), "/T", "/F"],
                                   capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
                if child.poll() is None:
                    child.kill()
                child.wait()
    if child.returncode and not allow_failure:
        tail = log.read_bytes()[-3000:].decode("utf-8", errors="replace").strip()
        raise RuntimeError(tail or f"{args[0]} exited with code {child.returncode}")
    return log.read_text(encoding="utf-8", errors="replace") if capture and child.returncode == 0 else None

def youtube_url(url):
    parsed = urlsplit(url)
    valid_hosts = {"youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be"}
    if parsed.scheme != "https" or parsed.netloc.lower() not in valid_hosts:
        raise ValueError("Enter an HTTPS YouTube video or livestream URL.")
    path = parsed.path
    if not ((parsed.hostname == "youtu.be" and re.fullmatch(r"/[A-Za-z0-9_-]{11}", path))
            or (parsed.hostname != "youtu.be" and
                ((path == "/watch" and re.fullmatch(r"[A-Za-z0-9_-]{11}",
                  parse_qs(parsed.query).get("v", [""])[0]))
                 or re.fullmatch(r"/(?:live|shorts)/[A-Za-z0-9_-]{11}", path)))):
        raise ValueError("Use a YouTube watch, live, Shorts, or youtu.be link.")
    return url

def download(url, source, work, cancel):
    log = run([sys.executable, "-B", "-m", "yt_dlp", "--ignore-config", "--no-plugin-dirs",
         "--no-playlist", "--no-cache-dir", "--no-mtime", "--no-colors",
         "--no-live-from-start", "--match-filter", "live_status != is_live",
         "--socket-timeout", "15", "--retries", "2", "--no-simulate",
         "--js-runtimes", "node", "-f", "bv*[height<=1080]+ba/b[height<=1080]/b",
         "-o", str(work / "youtube.%(ext)s"), "--print", "after_move:%(title)j",
         "--", youtube_url(url)], work, cancel, capture=True)
    files = [p for p in work.glob("youtube.*")
             if p.is_file() and p.suffix in {".mp4", ".mkv", ".webm", ".mov"}]
    if len(files) != 1:
        raise RuntimeError("No completed video was downloaded. Active livestreams must finish first.")
    files[0].replace(source)
    for line in reversed(log.splitlines()):
        if line.startswith('"'):
            try:
                return json.loads(line).strip()[:240]
            except (ValueError, AttributeError):
                continue
    return None

def probe(source, work, cancel):
    info = json.loads(run(["ffprobe", "-v", "error", *INPUT, "-show_format", "-show_streams",
                           "-of", "json", str(source)], work, cancel, capture=True))
    video = next((s for s in info["streams"] if s["codec_type"] == "video"
                  and not s.get("disposition", {}).get("attached_pic")), None)
    if not video:
        raise ValueError("The source must contain a video stream.")
    duration = float(info["format"].get("duration", 0))
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError("The video needs a finite, positive duration.")
    from fractions import Fraction
    try:
        fps = round(float(Fraction(video.get("avg_frame_rate", "0"))), 3)
    except (ValueError, ZeroDivisionError):
        fps = 0
    return duration, any(s["codec_type"] == "audio" for s in info["streams"]), video["index"], {
        "width": video["width"], "height": video["height"], "fps": fps,
        "bytes": source.stat().st_size, "format": info["format"].get("format_name",""),
        "music_tag": any(any(str(key).lower() in {"composer", "album", "music"}
                             for key in stream.get("tags", {}))
                         for stream in info["streams"] if stream["codec_type"] == "audio"),
    }

def audio_features(source, work, cancel):
    pcm = work / "energy.pcm"
    run(["ffmpeg", "-nostdin", "-v", "error", "-y", *INPUT, "-i", str(source), "-vn",
         "-ac", "1", "-ar", "2000", "-f", "s16le", str(pcm)], work, cancel)
    levels = []
    with pcm.open("rb") as stream:
        while block := stream.read(4000):
            if cancel.is_set():
                raise Cancelled()
            samples = array("h", block)
            levels.append(math.sqrt(sum(x*x for x in samples) / len(samples)))
    pcm.unlink()
    return levels

STOP = set("about after again along also and are because been being but can could did does for from have here how into just like more much over said should some than that the their them then there these they this through too very want was were what when where which who will with would you your gonna going really know think right okay".split())
HOOK = re.compile(r"\b(why|how|never|always|first|secret|mistake|finally|best|worst|won|win|watch|wait|imagine|actually)\b", re.I)

def keywords(text):
    return Counter(word for word in re.findall(r"[^\W\d_]{3,}", text.lower())
                   if word not in STOP)

def visual_features(source, work, cancel, index):
    import numpy as np
    proxy = work / "motion.raw"
    run(["ffmpeg","-nostdin","-v","error","-y","-threads","2","-filter_threads","1",*INPUT,
         "-i",str(source),"-map",f"0:{index}","-an","-vf","fps=2,scale=96:54,format=gray",
         "-threads","1","-f","rawvideo",str(proxy)],work,cancel)
    result = []
    previous = None
    with proxy.open("rb") as stream:
        while len(frame := stream.read(96*54)) == 96*54:
            if cancel.is_set():
                raise Cancelled()
            current = np.frombuffer(frame,dtype=np.uint8).astype(np.int16)
            change = float(np.abs(current-previous).mean()/255) if previous is not None else 0
            result.append((min(1,change*3),int(change>=.19)))
            previous = current
    proxy.unlink()
    return result


def candidates(duration, words, levels, settings, visual=()):
    from presets import STRATEGIES
    manual = settings["manual_start"]
    if manual is not None:
        end = settings["manual_end"]
        if end > duration:
            raise ValueError("The manual end exceeds the source duration.")
        return [(None,manual,end,{})]
    length = min(duration, max(settings["min_duration"], min(settings["length"], settings["max_duration"])))
    last_start = max(0, duration - length)
    stride = max(2, length / 3)
    anchors = {0.0, last_start}
    anchors.update(min(last_start, n * stride) for n in range(int(duration / stride) + 1))
    anchors.update(min(last_start, w["start"]) for i, w in enumerate(words)
                   if i and (words[i-1]["text"].rstrip().endswith((".", "!", "?")) or
                             w["start"] - words[i-1]["end"] > .65))
    from bisect import bisect_left
    times = [w["start"] for w in words]
    ordered_levels = sorted(levels)
    typical = ordered_levels[len(levels)//2] if levels else 0
    loud = max(typical * 1.2, ordered_levels[int((len(levels)-1)*.90)], 100) if levels else 100
    ranked = []
    speech_weight,energy_weight,novelty_weight,visual_weight,category_cues = STRATEGIES[settings["category"]]
    cue_words = set(category_cues.split())
    for start in sorted(anchors):
        end = round(min(duration, start + length), 3)
        start = round(start, 3)
        lo = bisect_left(times, start)
        hi = bisect_left(times, end)
        text = "".join(w["text"] for w in words[lo:hi]).strip()
        segment = levels[int(start):max(int(start)+1, math.ceil(end))]
        energy = min(1, (sum(segment)/len(segment) - typical) / loud + .45) if segment else 0
        novelty = min(1, sum(max(0, b-a) for a, b in zip(segment, segment[1:])) /
                      (loud * max(1, len(segment)) * .3))
        speech = min(1, (hi-lo) / max(1, length * 1.8)) * .55
        speech += min(.25, len(HOOK.findall(text[:180])) * .09)
        speech += min(.20, len(keywords(text)) / max(1, length * 2.5) * .2)
        boundary = not lo or words[lo-1]["text"].rstrip().endswith((".", "!", "?"))
        if text and boundary:
            speech = min(1, speech + .07)
        motion_window = visual[int(start*2):math.ceil(end*2)]
        motion = sum(item[0] for item in motion_window)/max(1,len(motion_window))
        scene_cuts = sum(item[1] for item in motion_window)
        visuals = min(1, motion + scene_cuts/max(2,length/4))
        cues = min(.18, .035*len(cue_words.intersection(keywords(text))))
        speech = min(1,speech+cues)
        if settings["mode"] == "speech" and words:
            signal = speech
        elif text:
            signal = speech_weight*speech + energy_weight*max(0,energy) + novelty_weight*novelty + visual_weight*visuals
        elif visual:
            signal = .42*max(0,energy) + .21*novelty + .37*visuals
        else:
            signal = .67 * max(0, energy) + .33 * novelty
        metrics = dict(speech=round(speech,3),energy=round(max(0,energy),3),
                       sound_change=round(novelty,3), motion=round(motion,3), scene_cuts=scene_cuts,
                       quiet_seconds=sum(value < 100 for value in segment))
        ranked.append((signal, start, end, metrics))
    chosen = []
    threshold = max(0,.5-settings["sensitivity"]) * .75
    for signal, start, end, metrics in sorted(ranked, key=lambda x: (-x[0], x[1])):
        if signal < threshold or end <= start or any(min(end, b) > max(start, a) for _, a, b, _ in chosen):
            continue
        if settings["trim_silence"] and levels:
            protected = [word for word in words if word["end"]>start and word["start"]<end]
            audible = [second for second in range(math.ceil(start),min(len(levels),math.floor(end)))
                       if levels[second]>=max(120,typical*.16)]
            starts = ([audible[0]-.15] if audible else [])+[word["start"]-.15 for word in protected]
            ends = ([audible[-1]+1.15] if audible else [])+[word["end"]+.15 for word in protected]
            if starts and ends:
                a,b = max(start,min(starts)),min(end,max(ends))
                if b-a >= min(duration,settings["min_duration"]):
                    start,end = round(a,3),round(b,3)
        chosen.append((signal, start, end, metrics))
        if len(chosen) == settings["count"]:
            break
    return chosen

def metadata(job, start, end, signal):
    text = "".join(w["text"] for w in job["words"] if start <= w["start"] < end).strip()
    if text:
        opening = re.split(r"(?<=[.!?])\s+", text, maxsplit=1)[0]
        title = " ".join(opening.split()[:12]).strip(" ,.!?") or job["name"]
        description = text[:240].rsplit(" ", 1)[0] + "…" if len(text) > 240 else text
    else:
        title = f'{Path(job["name"]).stem} · {int(start)//60}:{int(start)%60:02d}'
        mode = "loudness and changes in audio energy" if job["has_audio"] else "source timing"
        description = f"Excerpt selected using {mode}."
    terms = keywords(text) or keywords(Path(job["name"]).stem.replace("_", " "))
    hashtags = " ".join("#" + word for word, _ in terms.most_common(5))
    opening = re.split(r"(?<=[.!?])\s+", text, maxsplit=1)[0] if text else ""
    subject = " ".join(word for word,count in terms.most_common(3)).strip()
    alternate = subject.title() if subject else title
    titles = list(dict.fromkeys([title[:100],alternate[:80],
             (subject.title() + " | " + Path(job["name"]).stem)[:100] if subject else title[:100]]))
    calls = {"youtube":"Subscribe for more clips.","instagram":"Save this clip for later.",
             "facebook":"Share this clip with someone interested.","tiktok":"Follow for more clips."}
    formats = {}
    for platform,cta in calls.items():
        cap = {"youtube":100,"instagram":80,"facebook":100,"tiktok":70}[platform]
        formats[platform] = dict(title=title[:cap],description=description,hashtags=hashtags,cta=cta,
                                 caption="\n\n".join(part for part in (description,cta,hashtags) if part))
    return dict(title=title[:110],description=description,hashtags=hashtags,titles=titles,
                hook=opening[:125],thumbnail_text=(subject.title() or title)[:36],platform_copy=formats,
                category=job["settings"].get("category","general"),
                score=None if signal is None else round(max(0, min(1, signal)) * 100))

def ass_time(seconds):
    cs = max(0, round(seconds*100))
    return f"{cs//360000}:{cs//6000%60:02}:{cs//100%60:02}.{cs%100:02}"

def ass_color(value):
    return "&H00" + value[5:7] + value[3:5] + value[1:3]

def captions(path, words, start, end, settings):
    relevant = [w for w in words if w["end"] > start and w["start"] < end and w["text"].strip()]
    if not relevant or not settings["captions"]:
        return False
    alignment, margin = {"top": (8, 100), "middle": (5, 0), "bottom": (2, 140)}[settings["position"]]
    color, accent = ass_color(settings["color"]), ass_color(settings["accent"])
    style = settings["caption_style"]
    border = 3 if settings["caption_background"] else 1
    lines = [
        "[Script Info]", "ScriptType: v4.00+", "PlayResX: 720", "PlayResY: 1280",
        "WrapStyle: 0", "ScaledBorderAndShadow: yes", "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        f"Style: Default,{settings['font']},{settings['caption_size']},{color},{accent},&H00141619,&H80141619,-1,0,0,0,100,100,0,0,{border},{settings['caption_outline']},{settings['caption_shadow']},{alignment},35,35,{margin},1",
        "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    groups = []
    for word in relevant:
        if (not groups or len(groups[-1]) == 4 or
            word["start"] - groups[-1][-1]["end"] > .55 or
            groups[-1][-1]["text"].rstrip().endswith((".", "!", "?"))):
            groups.append([])
        groups[-1].append(word)
    for group in groups:
        if style == "static":
            a, b = max(start,group[0]["start"]), min(end,group[-1]["end"])
            text = " ".join(safe_caption(word["text"]) for word in group)
            lines.append(f"Dialogue: 0,{ass_time(a-start)},{ass_time(b-start)},Default,,0,0,0,,{text}")
            continue
        for i, word in enumerate(group):
            a = max(start, word["start"])
            b = min(end, group[i+1]["start"] if i+1 < len(group) else word["end"])
            if b-a < .01:
                continue
            parts = []
            for j, item in enumerate(group):
                clean = item["text"].replace("\\", "＼").replace("{", "｛").replace("}", "｝").strip()
                if j == i or (style == "karaoke" and j < i):
                    if style == "karaoke":
                        clean = r"{\1c" + accent + r"&}" + clean + r"{\r}"
                        parts.append(clean)
                        continue
                    clean = r"{\1c" + accent + r"&\fscx112\fscy112\t(0,180,\fscx100\fscy100)}" + clean + r"{\r}"
                parts.append(clean)
            lines.append(f"Dialogue: 0,{ass_time(a-start)},{ass_time(b-start)},Default,,0,0,0,,{' '.join(parts)}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8-sig")
    return True

def safe_caption(value):
    return value.translate({92: 65340, 123: 65371, 125: 65373}).replace("\n"," ").replace("\r"," ").strip()


def clip_words(job, clip):
    corrections = clip.get("corrections", {})
    return [dict(word,text=corrections.get(str(i),word["text"]))
            for i, word in enumerate(job["words"])
            if word["end"] > clip["start"] and word["start"] < clip["end"]]


def output_words(job,clip):
    origin = clip["start"]
    speed = clip["settings"].get("speed",1)
    return [dict(word,start=(word["start"]-origin)/speed,end=(word["end"]-origin)/speed)
            for word in clip_words(job,clip)]


def export_captions(path, job, clip, fmt):
    words = output_words(job,clip)
    start, end = 0, clip.get("rendered_duration",clip["end"]-clip["start"])
    if fmt == "ass":
        if not captions(path, words, start, end, dict(clip["settings"],captions=True)):
            path.write_text("[Script Info]\nScriptType: v4.00+\n[Events]\n",encoding="utf-8")
        return
    def stamp(seconds):
        ms = max(0,round(seconds*1000))
        separator = "," if fmt == "srt" else "."
        return f"{ms//3600000:02}:{ms//60000%60:02}:{ms//1000%60:02}{separator}{ms%1000:03}"
    cues = ["WEBVTT\n"] if fmt == "vtt" else []
    for i, word in enumerate(words,1):
        text = safe_caption(word["text"]).replace("<","&lt;").replace(">","&gt;")
        if text:
            cues.append(f"{i}\n{stamp(word['start']-start)} --> {stamp(min(end,word['end'])-start)}\n{text}\n")
    path.write_text("\n".join(cues),encoding="utf-8")


def crop_filter(faces, ratio="9:16"):
    # FFmpeg applies source rotation first. Normalize anamorphic pixel aspect ratio.
    filters = "scale=trunc(iw*sar/2)*2:ih,setsar=1"
    wide, high = map(int,ratio.split(":"))
    crop_w = f"trunc(min(iw,ih*{wide}/{high})/2)*2"
    crop_h = f"trunc(min(ih,iw*{high}/{wide})/2)*2"
    focus_x, focus_y = "0.5", "0.5"
    if faces:
        def trajectory(axis):
            expression = f"{faces[-1][axis]:.5f}"
            for left, right in reversed(list(zip(faces, faces[1:]))):
                a, b = left[0], right[0]
                delta = right[axis] - left[axis]
                expression = f"if(lt(t,{b:.3f}),{left[axis]:.5f}+{delta:.5f}*max(0,t-{a:.3f})/{b-a:.3f},{expression})"
            return expression
        focus_x, focus_y = trajectory(1), trajectory(2)
    return (f"{filters},crop=w='{crop_w}':h='{crop_h}':"
            f"x='clip(iw*({focus_x})-ow/2,0,iw-ow)':"
            f"y='clip(ih*({focus_y})-oh/2,0,ih-oh)'")

def ai_task(mode, source, target, arguments):
    if mode == "speech":
        from faster_whisper import WhisperModel
        model = WhisperModel(model_path(arguments[0]), device="cpu", compute_type="int8",
                             cpu_threads=THREADS, num_workers=1)
        duration = float(arguments[1])
        chunk = target.parent / "speech.wav"
        result = []
        for offset in range(0, math.ceil(duration), 480):
            subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y",
                            "-ss", str(offset), *INPUT, "-i", str(source),
                            "-t", "480", "-map", "0:a:0", "-ac", "1", "-ar", "16000",
                            str(chunk)], check=True)
            if chunk.stat().st_size < 1024:
                continue
            segments, _ = model.transcribe(str(chunk), beam_size=1, word_timestamps=True,
                                           vad_filter=True, condition_on_previous_text=False,
                                           language=None if arguments[2]=="auto" else arguments[2])
            result.extend(dict(start=offset + float(w.start), end=offset + float(w.end), text=w.word)
                          for segment in segments for w in (segment.words or [])
                          if w.start is not None and w.end is not None)
        chunk.unlink(missing_ok=True)
    else:
        import cv2
        cv2.setNumThreads(1)
        capture = cv2.VideoCapture(str(source))
        if not capture.isOpened():
            raise RuntimeError("OpenCV could not open the source for face reframing.")
        detector = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
        start, end = map(float, arguments)
        interval = max(.5, (end-start)/48)
        result = []
        center = None
        previous_faces = []
        face_seen = None
        try:
            for sample in range(math.ceil((end-start)/interval)):
                absolute = start + sample * interval
                capture.set(cv2.CAP_PROP_POS_MSEC, absolute*1000)
                ok, frame = capture.read()
                if not ok:
                    continue
                height, width = frame.shape[:2]
                factor = min(1, 420/max(width, height))
                gray = cv2.cvtColor(cv2.resize(frame, (max(1, int(width*factor)),
                                                       max(1, int(height*factor)))), cv2.COLOR_BGR2GRAY)
                h, w = gray.shape
                found = detector.detectMultiScale(gray, 1.15, 4, minSize=(22, 22))
                choices = []
                observed = []
                for x, y, fw, fh in found:
                    cx, cy = (x+fw/2)/w, (y+fh/2)/h
                    mouth = gray[y+fh*5//8:y+fh*7//8, x+fw//4:x+3*fw//4]
                    patch = cv2.equalizeHist(cv2.resize(mouth, (24, 18)))
                    distance = math.hypot(cx-center[0], cy-center[1]) if center else 0
                    motion = 0
                    if previous_faces:
                        px, py, prior = min(previous_faces, key=lambda item:
                                            math.hypot(cx-item[0], cy-item[1]))
                        if math.hypot(cx-px, cy-py) < .13:
                            motion = cv2.mean(cv2.absdiff(prior, patch))[0] / 255
                    prominence = math.sqrt(fw*fh) / min(w, h)
                    choices.append((prominence - distance*.14 + motion*.45, cx, cy))
                    observed.append((cx, cy, patch))
                previous_faces = observed
                if choices:
                    _, x, y = max(choices)
                    center = (x, y) if center is None else (.60*center[0]+.40*x, .60*center[1]+.40*y)
                    face_seen = absolute
                elif center and absolute - face_seen > max(1.5, interval*2):
                    center = (.8*center[0]+.1, .8*center[1]+.1)
                if center:
                    result.append([round(absolute-start, 3), *center])
        finally:
            capture.release()
    target.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")

def ai(mode, source, work, cancel, *args):
    target = work / "analysis.json"
    target.unlink(missing_ok=True)
    run([sys.executable, "-B", str(__file__), mode, str(source), str(target),
         *map(str, args)], work, cancel)
    return json.loads(target.read_text(encoding="utf-8"))

def export_geometry(settings,source_fps):
    width_ratio,height_ratio = map(int,settings["aspect"].split(":"))
    short = settings["resolution"]
    long = 2 * round(short * max(width_ratio,height_ratio) / min(width_ratio,height_ratio) / 2)
    width,height = (long,short) if width_ratio>=height_ratio else (short,long)
    if settings["fps"] == 60 and source_fps < 59:
        raise ValueError("60 FPS export requires a source recorded at about 60 FPS or higher.")
    return width,height,settings["fps"]


def mix_audio(job, clip):
    from music import media_path
    options = clip["settings"]
    track = clip.get("music")
    has_source = job["has_audio"]
    source_volume = options["voice_volume"]
    speed = options["speed"]
    source_length = clip["end"]-clip["start"]
    finish = "apad," if options["freeze_tail"] else ""
    effect = clip.get("sfx", "none")
    if not track and effect == "none":
        source_filter = ["-af", f"atrim=duration={source_length},asetpts=PTS-STARTPTS,atempo={speed},{finish}volume={source_volume},alimiter=limit=0.95:level=0:latency=1"] if has_source else []
        return [], source_filter, ["-map", "0:a:0?"]
    length = clip["rendered_duration"]
    offset = options["music_offset"] % track["duration"] if track else 0
    fade = min(.45, length / 4)
    music = (f"[1:a:0]aresample=48000,aformat=channel_layouts=stereo,"
             f"volume={options['music_volume']},atrim=duration={length},"
             f"asetpts=PTS-STARTPTS,afade=d={fade},"
             f"afade=t=out:st={length-fade}:d={fade}[bed]")
    inputs = []
    parts = []
    if track:
        inputs.extend(["-ss", str(offset), "-stream_loop", "-1", "-protocol_whitelist", "file", "-i", str(media_path(track))])
        parts.append(music)
    if has_source:
        parts.append(f"[0:a:0]aresample=48000,aformat=channel_layouts=stereo,atrim=duration={source_length},asetpts=PTS-STARTPTS,atempo={speed},volume={source_volume},apad[voice]")
        if not track:
            mix = "[voice]"
        elif options["ducking"] and job["words"] and source_volume:
            parts.extend(["[voice]asplit[side][dialogue]",
                          "[bed][side]sidechaincompress=threshold=0.025:ratio=8:attack=18:release=260[ducked]"])
            streams = "[dialogue][ducked]"
        else:
            streams = "[voice][bed]"
        if track:
            parts.append(streams + "amix=inputs=2:duration=longest:normalize=0[mixed]")
            mix = "[mixed]"
    else:
        mix = "[bed]" if track else ""
    if effect != "none":
        from effects import sound_path
        index = 2 if track else 1
        inputs.extend(["-protocol_whitelist","file","-i",str(sound_path(effect))])
        beats = clip.get("beats", [])
        delay = round(1000 * (next((beat for beat in beats if .25 <= beat <= 2), .28)))
        parts.append(f"[{index}:a]aresample=48000,aformat=channel_layouts=stereo,volume={options['sfx_volume']},adelay={delay}:all=1[effect]")
        if mix:
            parts.append(mix + "[effect]amix=inputs=2:duration=longest:normalize=0[effects_mix]")
            mix = "[effects_mix]"
        else:
            parts.append("[effect]apad[effects_mix]")
            mix = "[effects_mix]"
    parts.append(mix + "alimiter=limit=0.95:level=0:latency=1[audio]")
    return inputs, ["-filter_complex_threads", "2", "-filter_complex", ";".join(parts)], ["-map", "[audio]"]


def render(job, clip, source, output, work, cancel, tick):
    a, b = clip["start"], clip["end"]
    settings = clip["settings"]
    faces = ai("faces", source, work, cancel, a, b) if settings["reframe"] else []
    width, height, fps = export_geometry(settings,job.get("source_info",{}).get("fps",0))
    clip["export"] = dict(width=width,height=height,fps=fps)
    speed = settings["speed"]
    length = (b-a)/speed + settings["freeze_tail"]
    clip["rendered_duration"] = length
    rotation = crop_filter(faces,settings["aspect"])
    video_filter = rotation + f",trim=duration={b-a},setpts=(PTS-STARTPTS)/{speed},fps={fps},scale={width}:{height}"
    if settings["beat_sync"] and clip["music"]:
        from effects import analyze
        clip["beats"], clip["tempo"] = analyze(clip["music"],settings["music_offset"],length,work,cancel)
    beats = [beat for beat in clip.get("beats",[]) if beat >= .25][:24]
    contrast, saturation = {"neutral":(1,1),"cinematic":(1.12,.82),"warm":(1.03,1.14),
                            "cool":(1.08,.9),"monochrome":(1.09,0)}[settings["grade"]]
    video_filter += f",eq=brightness={settings['brightness']}:contrast={contrast*settings['contrast']}:saturation={saturation*settings['saturation']}"
    if settings["grade"] in {"warm","cool"}:
        color = .045 if settings["grade"] == "warm" else -.045
        video_filter += f",colorbalance=rs={color}:bs={-color}"
    if settings["sharpen"]:
        video_filter += f",unsharp=5:5:{settings['sharpen']}"
    zoom = settings["zoom"]
    if zoom:
        peaks = beats[::4] if beats else [min(.55,length/4)]
        pulse = "+".join(f"max(0,1-abs(on/{fps}-{beat:.3f})/0.30)" for beat in peaks)
        video_filter += (f",zoompan=z='1+{zoom}*min(1,{pulse})':x='iw/2-iw/zoom/2':"
                         f"y='ih/2-ih/zoom/2':d=1:s={width}x{height}:fps={fps}")
    if settings["flash"] and beats:
        times = []
        for beat in beats:
            if not times or beat-times[-1] >= 2:
                times.append(beat)
        interval = "+".join(f"between(t,{beat:.3f},{beat+.055:.3f})" for beat in times)
        video_filter += f",eq=brightness=.10:enable='{interval}'"
    if settings["freeze_tail"]:
        video_filter += f",tpad=stop_mode=clone:stop_duration={settings['freeze_tail']}"
    fade = min(settings["edge_fade"],length/3)
    if fade:
        video_filter += f",fade=t=in:st=0:d={fade},fade=t=out:st={length-fade}:d={fade}"
    clip["reframe_samples"] = len(faces)
    if captions(work / "words.ass", output_words(job,clip), 0, length, settings):
        video_filter += ",ass=words.ass"
    wide,high = map(int,settings["aspect"].split(":"))
    video_filter += f",setsar=sar={height*wide}/{width*high}:max=65535"
    audio_inputs, audio_filter, audio_map = mix_audio(job, clip)
    partial = work / "render.mp4"
    run(["ffmpeg", "-nostdin", "-hide_banner", "-v", "error", "-y", "-filter_threads", "2",
         "-ss", str(a), "-threads", "2", *INPUT, "-i", str(source), *audio_inputs, "-t", str(length),
         "-map", f"0:{job['video_index']}", *audio_filter, *audio_map, "-vf", video_filter,
         "-c:v", "libx264", "-threads", "2", "-preset", {"fast":"ultrafast","balanced":"veryfast","quality":"fast"}[settings["performance"]], "-crf", str(settings["crf"]),
         "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart",
         "-progress", "progress.txt", str(partial)], work, cancel,
        tick=lambda elapsed: tick(min(.99, elapsed/length)))
    if cancel.is_set():
        raise Cancelled()
    partial.replace(output)

if __name__ == "__main__":
    configure()
    ai_task(sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4:])
