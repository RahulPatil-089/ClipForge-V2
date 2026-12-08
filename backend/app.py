"""Local ClipForge API and static dashboard."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit
from uuid import uuid4
import json
import hmac
import secrets
import webbrowser
from http import HTTPStatus
import math
import os
import re
import shutil
import stat
import threading
import time
import tempfile
import mimetypes
import music
import effects
import presets
import thumbnails
import starters
import logging
from logging.handlers import RotatingFileHandler
from zipfile import ZipFile, ZIP_STORED

import engine as media

ROOT = media.ROOT
CATALOG = ROOT / "data" / "database" / "projects.json"
PORT = 8766
STOP_TOKEN = ROOT / "data" / "database" / "shutdown.token"
MAX_UPLOAD = 30 * 1024**3
DEFAULTS = dict(mode="auto", model="tiny", length=30, count=3, resolution=720,
                captions=True, reframe=True, font="Arial", position="bottom",
                color="#FFFFFF", accent="#C5FF51", music="auto", platform="",
                music_volume=.20, voice_volume=1., music_offset=0., ducking=True, caption_size=53, caption_outline=4,
                caption_shadow=1, caption_background=False, caption_style="animated",
                beat_sync=False, flash=False, sfx="none", sfx_volume=.18, zoom=0.,
                grade="neutral", brightness=0., contrast=1., saturation=1., sharpen=0.,
                category="general", director=False, intensity="balanced", sensitivity=.5,
                min_duration=10, max_duration=180, manual_start=None, manual_end=None,
                music_genre="", performance="balanced", aspect="9:16", fps=30, crf=23, speed=1., language="auto",
                trim_silence=False, freeze_tail=0., edge_fade=0.)
ID = r"[a-f0-9]{32}"
ACTIVE = {"uploading", "queued", "processing", "cancelling"}
FORMATS = {".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v", ".ts", ".mts", ".flv", ".wmv"}

def settings(data):
    if not isinstance(data, dict):
        raise ValueError("Settings must be an object.")
    result = {**DEFAULTS, **{key: data[key] for key in DEFAULTS if key in data}}
    for key, choices in {
        "mode": ("auto", "speech", "audio"), "model": ("tiny", "base"),
        "resolution": (480, 720, 1080), "position": ("top", "middle", "bottom"),
        "font": ("Arial", "Impact", "Segoe UI", "Verdana", "Tahoma"),
        "caption_style": ("animated", "karaoke", "static"),
        "grade": ("neutral", "cinematic", "warm", "cool", "monochrome"),
        "sfx": ("none", "auto", *effects.EFFECTS),
        "category": tuple(presets.STRATEGIES), "intensity": tuple(presets.INTENSITIES),
        "performance": ("fast","balanced","quality"), "aspect": ("9:16","16:9","1:1","4:5"),
        "fps": (24,25,30,60), "language": ("auto","en","hi","mr"),
    }.items():
        if result[key] not in choices:
            raise ValueError(f"Invalid {key}.")
    for key, low, high in (("length", 10, 180), ("count", 1, 12), ("min_duration",10,180), ("max_duration",10,180), ("crf",16,32)):
        if type(result[key]) is not int or not low <= result[key] <= high:
            raise ValueError(f"{key} must be an integer between {low} and {high}.")
    for key in ("color", "accent"):
        if not isinstance(result[key], str) or not re.fullmatch(r"#[\dA-Fa-f]{6}", result[key], re.ASCII):
            raise ValueError(f"Invalid {key} color.")
    if not isinstance(result["music"], str) or not re.fullmatch(rf"auto|none|{ID}", result["music"]):
        raise ValueError("Invalid music selection.")
    if result["platform"] not in ("", *music.PLATFORMS):
        raise ValueError("Invalid publishing platform.")
    for key, maximum in (("music_volume", 1), ("voice_volume", 2), ("music_offset", 86400)):
        value = result[key]
        if type(value) not in (float, int) or not math.isfinite(value) or not 0 <= value <= maximum:
            raise ValueError(f"Invalid {key}.")
    for key, low, high in (
        ("caption_size",16,90),("caption_outline",0,12),("caption_shadow",0,12),
        ("sfx_volume",0,1),("zoom",0,.18),("contrast",.5,1.7),
        ("brightness",-.25,.25),("saturation",0,2),("sharpen",0,1),("sensitivity",0,1),("speed",.5,2),("freeze_tail",0,3),("edge_fade",0,1),
    ):
        value = result[key]
        if type(value) not in (int,float) or not math.isfinite(value) or not low <= value <= high:
            raise ValueError(f"Invalid {key}.")
    for key in ("captions", "reframe", "ducking", "caption_background", "beat_sync", "flash", "director", "trim_silence"):
        if type(result[key]) is not bool:
            raise ValueError(f"Invalid {key} setting.")
    if result["min_duration"] > result["max_duration"]:
        raise ValueError("Minimum duration exceeds maximum duration.")
    a,b = result["manual_start"], result["manual_end"]
    if a is not None or b is not None:
        if not all(type(value) in (int,float) and math.isfinite(value) for value in (a,b)) or not 0 <= a < b or not 10 <= b-a <= 180:
            raise ValueError("Enter a manual source range lasting 10 to 180 seconds.")
    if not isinstance(result["music_genre"],str) or len(result["music_genre"]) > 50:
        raise ValueError("Invalid preferred music genre.")
    if result["performance"] == "fast":
        result.update(model="tiny", resolution=min(720,result["resolution"]), reframe=False,
                      beat_sync=False, caption_style="static", zoom=0, flash=False)
    elif result["performance"] == "balanced":
        result["model"] = "tiny"
    return result

class Conflict(Exception):
    pass

class Projects:
    def __init__(self):
        self.lock = threading.RLock()
        self.active = None
        self.closing = False
        self.thread = None
        self.stop = threading.Event()
        self.jobs = json.loads(media.local_path(CATALOG).read_text(encoding="utf-8")) if CATALOG.exists() else {}
        for job in self.jobs.values():
            if job["state"] in ACTIVE:
                job.update(state="failed", stage="Interrupted by shutdown", error="Run the import again or trim an existing clip.")
        self.save()

    def save(self):
        temporary = media.local_path(CATALOG.with_suffix(".pending"))
        temporary.write_text(json.dumps(self.jobs, ensure_ascii=False), encoding="utf-8")
        temporary.replace(CATALOG)

    def public(self, job):
        return {k: v for k, v in job.items() if k not in {"words", "url", "video_index"}}

    def reserve(self, job_id):
        if self.closing:
            raise Conflict("ClipForge is shutting down.")
        if self.active:
            raise Conflict("A video is already being processed.")
        self.stop = threading.Event()
        self.active = job_id

    def create(self, name, configuration, url=None):
        with self.lock:
            job_id = uuid4().hex
            self.reserve(job_id)
            job = dict(id=job_id, name=name, url=url, settings=configuration, started=time.time(), eta=None,
                       created=time.time(), state="queued" if url else "uploading",
                       stage="Queued" if url else "Receiving video", progress=0,
                       error=None, duration=None, source=False, clips=[], words=[])
            try:
                self.jobs[job_id] = job
                self.save()
                if url:
                    self.launch(job_id)
            except Exception:
                self.jobs.pop(job_id, None)
                self.active = None
                raise
            return self.public(job)

    def launch(self, job_id, replacement=None):
        self.thread = threading.Thread(target=self.process, args=(job_id, replacement), daemon=True)
        self.thread.start()

    def source(self, job_id):
        return media.local_path(media.UPLOADS / job_id / "source")

    def update(self, job, **values):
        with self.lock:
            job.update(values)
            self.save()

    def progress(self, job, stage, value):
        with self.lock:
            if not self.stop.is_set():
                now = time.time()
                if job.get("stage") != stage or "stage_progress" not in job:
                    job.update(stage_started=now, stage_progress=value)
                gain = value - job["stage_progress"]
                rate = (now-job["stage_started"])/gain if gain >= 2 else 0
                job.update(state="processing", stage=stage, progress=round(value),
                           eta=round(rate*(100-value)) if rate else None)

    def make_clip(self, job, start, end, signal, configuration, clip_id=None, metrics=None):
        text = "".join(word["text"] for word in job["words"] if start <= word["start"] < end)
        estimated_mood = music.mood_for(text, signal)
        configuration, decisions = presets.direct(configuration, estimated_mood, signal)
        selected, recommended, explanation = music.select(
            configuration, estimated_mood, job.get("source_info", {}).get("music_tag", False))
        effect = configuration["sfx"]
        if effect == "auto":
            effect = {"aggressive":"impact","victorious":"cinematic-hit","funny":"comedy",
                      "horror":"suspense","energetic":"whoosh"}.get(estimated_mood,"none")
        return dict(id=clip_id or uuid4().hex, start=start, end=end, signal=signal, sfx=effect,
                    settings=configuration, mood=estimated_mood, music=selected,
                    director_choices=decisions, metrics=metrics or {},
                    music_recommendations=[track["id"] for track in recommended],
                    music_explanation=explanation, **media.metadata(job, start, end, signal))

    def process(self, job_id, replacement):
        job = self.jobs[job_id]
        work = media.local_path(media.TEMP / job_id)
        source = self.source(job_id)
        output_dir = media.local_path(media.OUTPUTS / job_id)
        try:
            work.mkdir(exist_ok=True)
            source.parent.mkdir(exist_ok=True)
            output_dir.mkdir(exist_ok=True)
            split = isinstance(replacement, list)
            if replacement:
                clips = replacement if split else [replacement]
            else:
                if job["url"]:
                    self.progress(job, "Downloading from YouTube", 4)
                    title = media.download(job["url"], source, work, self.stop)
                    self.update(job, name=title or job["name"], source=True)
                self.progress(job, "Inspecting source", 10)
                duration, has_audio, video_index, source_info = media.probe(source, work, self.stop)
                self.update(job, duration=duration, has_audio=has_audio,
                            video_index=video_index, source=True, source_info=source_info)
                levels, words = [], []
                if has_audio:
                    self.progress(job, "Analyzing audio energy", 17)
                    levels = media.audio_features(source, work, self.stop)
                    if job["settings"]["mode"] != "audio":
                        self.progress(job, "Transcribing on CPU", 29)
                        words = media.ai("speech", source, work, self.stop, job["settings"]["model"], duration, job["settings"]["language"])
                visual = []
                if job["settings"]["mode"] != "audio" and job["settings"]["manual_start"] is None and job["settings"]["performance"] != "fast":
                    self.progress(job,"Sampling motion and scene changes",47)
                    visual = media.visual_features(source, work, self.stop, video_index)
                self.progress(job, "Selecting highlights", 54)
                self.update(job, words=words)
                clips = [self.make_clip(job, a, b, score, job["settings"], metrics=metrics)
                         for score, a, b, metrics in media.candidates(duration, words, levels, job["settings"], visual)]
                if not clips:
                    raise ValueError("No candidate reached the configured highlight sensitivity.")
            for i, clip in enumerate(clips):
                stage = f"Framing and rendering clip {i+1} of {len(clips)}"
                base, portion = 55 + 44*i/len(clips), 44/len(clips)
                self.progress(job, stage, base)
                destination = media.local_path(output_dir / (clip["id"] + ".mp4"))
                # Stage output separately so a failed edit preserves the original export.
                staged = work / (clip["id"] + ".mp4")
                media.render(job, clip, source, staged, work, self.stop,
                             lambda amount: self.progress(job, stage, base+portion*amount))
                with self.lock:
                    if self.stop.is_set():
                        raise media.Cancelled()
                    if split:
                        continue
                    staged.replace(destination)
                    clip["revision"] = time.time_ns()
                    if replacement:
                        new_clips = [clip if c["id"] == clip["id"] else c for c in job["clips"]]
                    else:
                        new_clips = [*job["clips"], clip]
                    self.update(job, clips=new_clips)
            with self.lock:
                if self.stop.is_set():
                    raise media.Cancelled()
                if split:
                    published = []
                    try:
                        for clip in clips:
                            destination = media.local_path(output_dir / (clip["id"] + ".mp4"))
                            (work / (clip["id"] + ".mp4")).replace(destination)
                            published.append(destination)
                            clip["revision"] = time.time_ns()
                        self.update(job, clips=[*job["clips"], *clips])
                    except Exception:
                        job["clips"] = [existing for existing in job["clips"] if existing not in clips]
                        for destination in published:
                            destination.unlink(missing_ok=True)
                        raise
                self.update(job, state="done", stage="Ready", progress=100, error=None)
        except media.Cancelled:
            self.update(job, state="cancelled", stage="Cancelled", error=None)
        except Exception as exc:
            logging.getLogger("clipforge").exception("Video job %s failed",job_id)
            self.update(job, state="failed", stage="Processing failed", error=str(exc))
        finally:
            if work.exists():
                shutil.rmtree(work, ignore_errors=True)
            with self.lock:
                self.active = None

    def trim(self, job, clip, data):
        configuration = settings({**clip["settings"], **data.get("settings", {})})
        a, b = float(data["start"]), float(data["end"])
        if not (math.isfinite(a) and math.isfinite(b) and 0 <= a < b <= job["duration"]
                and .25 <= b-a <= 180):
            raise ValueError("Choose a range of 0.25–180 seconds within the source video.")
        if not self.source(job["id"]).is_file():
            raise Conflict("The source has been deleted.")
        self.reserve(job["id"])
        try:
            signal = clip["signal"] if (a, b) == (clip["start"], clip["end"]) else None
            replacement = self.make_clip(job, a, b, signal, configuration, clip["id"])
            changes = data.get("corrections", clip.get("corrections", {}))
            if not isinstance(changes, dict) or len(changes) > 1500:
                raise ValueError("Invalid transcript corrections.")
            for index, text in changes.items():
                if not re.fullmatch(r"[0-9]{1,8}", index) or int(index) >= len(job["words"]) or not isinstance(text,str) or len(text) > 100 or any(x in text for x in "\r\n"):
                    raise ValueError("Invalid corrected transcript word.")
            replacement["corrections"] = changes
            if (a,b) == (clip["start"],clip["end"]):
                replacement["metrics"] = clip.get("metrics", {})
            if not configuration["director"]:
                replacement["director_choices"] = clip.get("director_choices", [])
            self.update(job, state="queued", stage="Preparing edit", progress=0, error=None, started=time.time(), eta=None)
            self.launch(job["id"], replacement)
        except Exception:
            self.active = None
            raise

    def duplicate(self, job):
        if self.active or self.closing:
            raise Conflict("Wait for the active operation to finish.")
        job_id = uuid4().hex
        directories = []
        copies = (media.UPLOADS,media.OUTPUTS,thumbnails.DIRECTORY)
        sources = [media.local_path(directory / job["id"]) for directory in copies]
        size = sum(file.stat().st_size for source in sources if source.is_dir()
                   for file in source.iterdir() if file.is_file() and file.resolve() == file.absolute())
        if size + 512*1024**2 > shutil.disk_usage(ROOT).free:
            raise ValueError("The D: drive lacks space to duplicate the project.")
        try:
            for directory,source in zip(copies,sources):
                if not source.is_dir():
                    continue
                target = media.local_path(directory / job_id)
                target.mkdir()
                directories.append(target)
                for file in source.iterdir():
                    path = media.local_path(file)
                    if path.is_file():
                        shutil.copyfile(path,target / path.name)
            duplicate = json.loads(json.dumps(job))
            duplicate.update(id=job_id,name=job["name"][:233]+" (copy)",created=time.time())
            self.jobs[job_id] = duplicate
            self.save()
            return self.public(duplicate)
        except Exception:
            self.jobs.pop(job_id,None)
            for target in directories:
                shutil.rmtree(target)
            raise

    def split(self, job, clip, at):
        at = float(at)
        if not math.isfinite(at) or not clip["start"] + .25 <= at <= clip["end"] - .25:
            raise ValueError("Choose a split at least 0.25 seconds from either edge.")
        if not self.source(job["id"]).is_file():
            raise Conflict("The source has been deleted.")
        configuration = settings(clip["settings"])
        clips = [self.make_clip(job,a,b,None,configuration) for a,b in
                 ((clip["start"],at),(at,clip["end"]))]
        for piece in clips:
            piece["corrections"] = clip.get("corrections",{})
        self.reserve(job["id"])
        try:
            self.update(job,state="queued",stage="Preparing split",progress=0,error=None,started=time.time(),eta=None)
            self.launch(job["id"],clips)
        except Exception:
            self.active = None
            raise

    def delete(self, job, clip_id=None, source=False):
        job_id = job["id"]
        if self.active == job_id:
            raise Conflict("Wait for the active operation to finish.")
        if clip_id:
            media.local_path(media.OUTPUTS / job_id / (clip_id + ".mp4")).unlink(missing_ok=True)
            for suffix in ("png","jpg"):
                media.local_path(thumbnails.DIRECTORY / job_id / (clip_id+"."+suffix)).unlink(missing_ok=True)
            job["clips"] = [c for c in job["clips"] if c["id"] != clip_id]
        elif source:
            self.source(job_id).unlink(missing_ok=True)
            job["source"] = False
        else:
            for root in (media.UPLOADS, media.OUTPUTS, media.TEMP, thumbnails.DIRECTORY):
                path = media.local_path(root / job_id)
                if path.exists():
                    shutil.rmtree(path)
            del self.jobs[job_id]
        self.save()

def storage():
    def size(directory):
        total = 0
        pending = [directory]
        while pending:
            try:
                with os.scandir(pending.pop()) as entries:
                    for entry in entries:
                        try:
                            info = entry.stat(follow_symlinks=False)
                        except FileNotFoundError:
                            continue
                        if getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                            continue
                        if stat.S_ISDIR(info.st_mode):
                            pending.append(entry.path)
                        elif stat.S_ISREG(info.st_mode):
                            total += info.st_size
            except FileNotFoundError:
                # Rendering and cleanup can remove working directories while storage is read.
                continue
        return total
    stored = size(media.ROOT/"data/music") + size(media.ROOT/"data/sfx") + size(thumbnails.DIRECTORY)
    return {"uploads": size(media.UPLOADS), "outputs": size(media.OUTPUTS), "library":stored,
            "temp": size(media.TEMP), "free": shutil.disk_usage(ROOT).free}

class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    @property
    def projects(self):
        return self.server.projects

    def send_headers(self, status, mime, length, extra=None):
        self.send_response(HTTPStatus(status))
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(length))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; media-src 'self'; object-src 'none'; frame-ancestors 'none'")
        for key, value in (extra or {}).items():
            self.send_header(key, value)
        self.end_headers()

    def reply(self, data, status=200):
        payload = json.dumps(data, ensure_ascii=False, allow_nan=False).encode()
        try:
            self.send_headers(status, "application/json; charset=utf-8", len(payload))
            self.wfile.write(payload)
        except ConnectionError:
            self.close_connection = True

    def file(self, path, mime, download=None):
        with path.open("rb") as stream:
            size = os.fstat(stream.fileno()).st_size
            a, b, status = 0, size-1, 200
            extra = {"Accept-Ranges": "bytes"}
            request = self.headers_in("Range")
            if request:
                match = re.fullmatch(r"bytes=(\d*)-(\d*)", request, re.ASCII)
                if match and any(match.groups()):
                    first, last = match.groups()
                    if first:
                        a = int(first)
                        b = min(b, int(last)) if last else b
                    else:
                        a = max(0, size-int(last))
                if not match or not any(match.groups()) or not 0 <= a <= b:
                    self.send_headers(416, mime, 0, {"Content-Range": f"bytes */{size}"})
                    return
                status = 206
                extra["Content-Range"] = f"bytes {a}-{b}/{size}"
            if download:
                extra["Content-Disposition"] = f'attachment; filename="{download}"'
            self.send_headers(status, mime, b-a+1, extra)
            stream.seek(a)
            remaining = b-a+1
            while remaining:
                block = stream.read(min(remaining, 256*1024))
                if not block:
                    break
                self.wfile.write(block)
                remaining -= len(block)

    def log_request(self, code="-", size="-"):
        if not (self.command == "GET" and self.path == "/api/projects" and str(code) == "200"):
            super().log_request(code, size)

    def headers_in(self, key):
        return self.headers.get(key)

    def length(self, maximum):
        value = int(self.headers_in("Content-Length") or "0")
        if not 0 < value <= maximum:
            raise ValueError(f"Request must contain between 1 and {maximum:,} bytes.")
        return value

    def body(self):
        if self.headers_in("Content-Type") != "application/json":
            raise ValueError("Expected a JSON request.")
        data = json.loads(self.rfile.read(self.length(48*1024)))
        if not isinstance(data, dict):
            raise ValueError("Expected a JSON object.")
        return data

    def _upload(self):
        count = self.length(MAX_UPLOAD)
        if count + 512 * 1024**2 >= shutil.disk_usage(media.UPLOADS).free:
            raise ValueError("The D: drive lacks space for this upload.")
        configuration = settings(json.loads(unquote(self.headers_in("X-ClipForge-Settings") or "%7B%7D")))
        name = unquote(self.headers_in("X-ClipForge-Filename") or "").strip()
        if not name or Path(name).name != name or re.search(r"[\x00-\x1f\\/:]", name) or Path(name).suffix.lower() not in FORMATS:
            raise ValueError("Select a supported local video file.")
        job = self.projects.create(name[:240], configuration)
        source = self.projects.source(job["id"])
        self.connection.settimeout(3)
        try:
            source.parent.mkdir(exist_ok=True)
            with source.open("wb") as stream:
                remaining = count
                while remaining:
                    if self.projects.stop.is_set():
                        raise media.Cancelled()
                    chunk = self.rfile.read1(min(remaining, 1024*1024))
                    if not chunk:
                        raise ValueError("The upload ended before the file arrived.")
                    stream.write(chunk)
                    remaining -= len(chunk)
                if self.projects.stop.is_set():
                    raise media.Cancelled()
            with self.projects.lock:
                if self.projects.stop.is_set():
                    raise media.Cancelled()
                self.projects.update(self.projects.jobs[job["id"]], source=True,
                                     state="queued", stage="Queued")
                self.projects.launch(job["id"])
        except Exception as exc:
            source.unlink(missing_ok=True)
            cancelled = self.projects.stop.is_set()
            with self.projects.lock:
                try:
                    self.projects.update(self.projects.jobs[job["id"]],
                                         state="cancelled" if cancelled else "failed",
                                         stage="Cancelled" if cancelled else "Upload failed",
                                         error=None if cancelled else str(exc))
                finally:
                    self.projects.active = None
            if cancelled:
                raise Conflict("Upload cancelled.") from exc
            if isinstance(exc, TimeoutError):
                raise ValueError("The upload stalled.") from exc
            raise
        finally:
            self.connection.settimeout(15)
        self.reply(job, 202)

    def dispatch(self, method):
        self.connection.settimeout(15)
        allowed_hosts = {f"127.0.0.1:{PORT}", f"localhost:{PORT}"}
        if self.headers_in("Host") not in allowed_hosts:
            self.close_connection = True
            return self.reply({"error": "Use the localhost address shown by the launcher."}, 403)
        origin = self.headers_in("Origin")
        if method != "GET" and ((origin and origin not in {f"http://{host}" for host in allowed_hosts})
                                or self.headers_in("Sec-Fetch-Site") == "cross-site"
                                or self.headers_in("X-ClipForge") != "1"):
            self.close_connection = True
            return self.reply({"error": "Local ClipForge request required."}, 403)
        path = urlsplit(self.path).path
        try:
            return self.route(method, path)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            self.close_connection = True
        except (KeyError, FileNotFoundError):
            self.close_connection = True
            self.reply({"error": "The requested item is unavailable."}, 404)
        except (ValueError, TypeError, OverflowError) as exc:
            self.close_connection = True
            self.reply({"error": str(exc)}, 400)
        except Conflict as exc:
            self.close_connection = True
            self.reply({"error": str(exc)}, 409)
        except OSError as exc:
            self.close_connection = True
            self.reply({"error": str(exc)}, 500)

    def route(self, method, path):
        web = {"/": ("index.html", "text/html"),
               "/app.css": ("app.css", "text/css"),
               "/app.js": ("app.js", "text/javascript")}
        if method == "GET" and path in web:
            file, mime = web[path]
            return self.file(ROOT / "frontend" / file, mime + "; charset=utf-8")
        if method == "GET" and path == "/api/projects":
            with self.projects.lock:
                jobs = [self.projects.public(j) for j in reversed(list(self.projects.jobs.values()))]
                active = self.projects.active
            return self.reply(dict(projects=jobs, active=active, storage=storage(), defaults=DEFAULTS))
        if method == "POST" and path == "/api/shutdown":
            with self.projects.lock:
                token = getattr(self.server, "shutdown_token", "")
                provided = self.headers_in("X-ClipForge-Shutdown") or ""
                if not token or not hmac.compare_digest(token, provided):
                    return self.reply({"error": "Invalid shutdown request."}, 403)
                if self.projects.active:
                    raise Conflict("A job is active. Wait for it or cancel it in ClipForge.")
                self.projects.closing = True
            self.reply({"ok": True})
            threading.Thread(target=self.server.shutdown, daemon=True).start()
            return
        if method == "GET" and path == "/api/presets":
            return self.reply({"presets": {**presets.builtin(), **presets.custom()},
                               "categories": list(presets.STRATEGIES), "caption_presets": presets.CAPTIONS})
        if method == "POST" and path == "/api/presets":
            data = self.body()
            presets.save(data.get("name"), settings(data.get("settings",{})))
            return self.reply({"ok":True}, 201)
        if method == "GET" and path == "/api/sfx":
            return self.reply({"effects": [{"name": name, "length": options[0]} for name, options in effects.EFFECTS.items()]})
        sfx_match = re.fullmatch(r"/api/sfx/([a-z-]+)", path)
        if method == "GET" and sfx_match and sfx_match[1] in effects.EFFECTS:
            return self.file(effects.sound_path(sfx_match[1]), "audio/wav")
        if method == "POST" and path == "/api/music/starter":
            with self.projects.lock:
                if self.projects.active or self.projects.closing:
                    raise Conflict("Wait for the active job to finish before creating starter tracks.")
                tracks = starters.install()
            return self.reply({"added":len(tracks)},201)
        if method == "GET" and path == "/api/music":
            return self.reply({"tracks": music.read(), "moods": music.MOODS})
        track_match = re.fullmatch(rf"/api/music/({ID})/media", path)
        if method == "GET" and track_match:
            track = next((track for track in music.read() if track["id"] == track_match[1]), None)
            if not track:
                raise KeyError(path)
            file = music.media_path(track)
            return self.file(file, mimetypes.guess_type(file.name)[0] or "application/octet-stream")
        if method == "POST" and path == "/api/music":
            size = self.length(200 * 1024**2)
            if size + 512 * 1024**2 >= shutil.disk_usage(ROOT).free:
                raise ValueError("The D: drive lacks space for this track.")
            name = unquote(self.headers_in("X-ClipForge-Filename") or "")
            details = json.loads(unquote(self.headers_in("X-ClipForge-Track") or "{}"))
            if not isinstance(details, dict):
                raise ValueError("Track metadata must be an object.")
            with self.projects.lock:
                if self.projects.active or self.projects.closing:
                    raise Conflict("Wait for the active job to finish before importing music.")
                with tempfile.TemporaryDirectory(prefix="music-", dir=media.local_path(media.TEMP)) as directory:
                    track = music.add(self.rfile, size, name, details, Path(directory), threading.Event())
            return self.reply(track, 201)
        if method == "POST" and path == "/api/upload":
            return self._upload()
        if method == "POST" and path == "/api/youtube":
            data = self.body()
            if data.get("authorized") is not True:
                raise ValueError("Confirm that you have permission to import the video.")
            url = media.youtube_url(data.get("url", ""))
            return self.reply(self.projects.create("YouTube · " + urlsplit(url).path.split("/")[-1]
                                                   if urlsplit(url).path != "/watch" else
                                                   "YouTube · " + urlsplit(url).query[:80],
                                                   settings(data.get("settings", {})), url), 202)
        if method == "POST" and path == "/api/clean":
            with self.projects.lock:
                if self.projects.active:
                    raise Conflict("Temporary files are in use.")
                for item in media.local_path(media.TEMP).iterdir():
                    if item.resolve() != item.absolute():
                        continue
                    if item.is_dir():
                        shutil.rmtree(item)
                    else:
                        item.unlink()
            return self.reply({"storage": storage()})
        match = re.fullmatch(rf"/api/projects/({ID})(?:/(cancel|source|clips|rename|duplicate|batch)(?:/({ID})(?:/(media|download|trim|transcript|srt|ass|vtt|split|thumbnail-options|thumbnail-png|thumbnail-jpg))?)?)?", path)
        if not match:
            raise KeyError(path)
        job_id, section, clip_id, action = match.groups()
        with self.projects.lock:
            job = self.projects.jobs[job_id]
            clip = next((c for c in job["clips"] if c["id"] == clip_id), None)
            if clip_id and clip is None:
                raise KeyError(clip_id)
            if method == "POST" and section == "cancel" and clip_id is None:
                if self.projects.active != job_id or job["state"] not in ACTIVE:
                    raise Conflict("This project is not active.")
                self.projects.stop.set()
                self.projects.update(job, state="cancelling", stage="Cancelling")
                return self.reply({"ok": True})
            if method == "DELETE" and action is None and (section in (None, "source") or clip):
                self.projects.delete(job, clip_id, source=section == "source")
                return self.reply({"ok": True})
        if method == "POST" and section in {"rename","duplicate"} and not clip_id:
            data = self.body()
            with self.projects.lock:
                if self.projects.jobs.get(job_id) is not job:
                    raise KeyError(job_id)
                if section == "duplicate":
                    return self.reply(self.projects.duplicate(job),201)
                name = data.get("name")
                if not isinstance(name,str) or not 1 <= len(name.strip()) <= 240 or re.search(r"[\x00-\x1f]",name):
                    raise ValueError("Enter a project name of up to 240 characters.")
                if self.projects.active == job_id:
                    raise Conflict("Wait for this project to finish.")
                self.projects.update(job,name=name.strip())
                return self.reply(self.projects.public(job))
        if method == "GET" and section == "batch" and not clip_id:
            with self.projects.lock:
                if self.projects.active:
                    raise Conflict("Wait for processing to finish before downloading a batch.")
                files = [media.local_path(media.OUTPUTS / job_id / (item["id"]+".mp4")) for item in job["clips"]]
                if not files:
                    raise ValueError("This project has no clips to export.")
                if sum(file.stat().st_size for file in files)+512*1024**2 > shutil.disk_usage(ROOT).free:
                    raise ValueError("Not enough D: storage to prepare the ZIP.")
                with tempfile.TemporaryDirectory(prefix="zip-",dir=media.local_path(media.TEMP)) as directory:
                    target = Path(directory)/"clips.zip"
                    with ZipFile(target,"w",compression=ZIP_STORED) as archive:
                        for index,file in enumerate(files,1):
                            archive.write(file,f"clip-{index:02}-{file.name[:8]}.mp4")
                    return self.file(target,"application/zip","clipforge-clips.zip")
        if clip and action and action.startswith("thumbnail-"):
            source = media.local_path(media.OUTPUTS / job_id / (clip_id+".mp4"))
            duration = clip.get("rendered_duration",clip["end"] - clip["start"])
            if method == "GET" and action == "thumbnail-options":
                with self.projects.lock:
                    if self.projects.active:
                        raise Conflict("Wait for the active video job before sampling thumbnails.")
                    return self.reply({"options":thumbnails.suggest(source,duration),"duration":duration})
            if action != "thumbnail-options":
                suffix = "png" if action.endswith("png") else "jpg"
                output = media.local_path(thumbnails.DIRECTORY / job_id / (clip_id+"."+suffix))
                if method == "GET":
                    return self.file(output, "image/png" if suffix=="png" else "image/jpeg")
                if method == "POST":
                    data = self.body()
                    with self.projects.lock:
                        if self.projects.active:
                            raise Conflict("Wait for the active video job before rendering a thumbnail.")
                        if clip not in job["clips"]:
                            raise KeyError(clip_id)
                        with tempfile.TemporaryDirectory(prefix="thumb-",dir=media.local_path(media.TEMP)) as directory:
                            thumbnails.render(source,output,data,duration,Path(directory),threading.Event())
                    return self.reply({"ok":True}, 201)
        if method == "GET" and section == "source" and not clip_id:
            source = self.projects.source(job_id)
            formats = job.get("source_info", {}).get("format", "")
            suffix = Path(job["name"]).suffix.lower()
            preferred = {".webm":"video/webm", ".mkv":"video/x-matroska",".avi":"video/x-msvideo",
                         ".mov":"video/quicktime",".mp4":"video/mp4"}
            fallback = "video/webm" if "matroska" in formats else "video/mp4"
            return self.file(source, preferred.get(suffix,fallback))
        if method == "POST" and clip and action == "split":
            data = self.body()
            with self.projects.lock:
                if job_id not in self.projects.jobs or clip not in job["clips"]:
                    raise KeyError(clip_id)
                self.projects.split(job,clip,data["at"])
            return self.reply({"ok":True},202)
        if method == "GET" and clip and action in ("media", "download"):
            path = media.local_path(media.OUTPUTS / job_id / (clip_id + ".mp4"))
            return self.file(path, "video/mp4", f"clipforge-{clip_id[:8]}.mp4" if action == "download" else None)
        if method == "GET" and clip and action == "transcript":
            changes = clip.get("corrections", {})
            result = [dict(word, index=i, text=changes.get(str(i),word["text"]))
                      for i, word in enumerate(job["words"])
                      if word["end"] > clip["start"] and word["start"] < clip["end"]]
            return self.reply({"words": result, "corrections": changes})
        if method == "GET" and clip and action in {"srt","ass","vtt"}:
            with self.projects.lock:
                with tempfile.TemporaryDirectory(prefix="subs-",dir=media.local_path(media.TEMP)) as directory:
                    target = Path(directory) / ("captions." + action)
                    media.export_captions(target, job, clip, action)
                    return self.file(target, "text/plain; charset=utf-8", target.name)
        if method == "POST" and clip and action == "trim":
            data = self.body()
            with self.projects.lock:
                if job_id not in self.projects.jobs or clip not in job["clips"]:
                    raise KeyError(clip_id)
                self.projects.trim(job, clip, data)
            return self.reply({"ok": True}, 202)
        raise KeyError(path)

    def do_GET(self):
        self.dispatch("GET")

    def do_POST(self):
        self.dispatch("POST")

    def do_DELETE(self):
        self.dispatch("DELETE")

def main():
    # Bind before recovery so a second launcher cannot alter the running catalog.
    with ThreadingHTTPServer(("127.0.0.1", PORT), Handler) as server:
        media.configure()
        for executable in ("ffmpeg", "ffprobe"):
            if not shutil.which(executable):
                raise SystemExit(f"{executable} must be on PATH.")
        log = RotatingFileHandler(media.local_path(ROOT / "logs" / "clipforge.log"),
                                  maxBytes=2*1024**2,backupCount=2,encoding="utf-8")
        logging.getLogger("clipforge").addHandler(log)
        effects.initialize()
        server.projects = Projects()
        server.shutdown_token = secrets.token_hex(32)
        media.local_path(STOP_TOKEN).write_text(server.shutdown_token, encoding="ascii")
        url = f"http://127.0.0.1:{PORT}"
        if "--open" in __import__("sys").argv:
            threading.Thread(target=webbrowser.open, args=(url,), daemon=True).start()
        print(f"ClipForge v0.0.2 ready at http://127.0.0.1:{PORT}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            server.projects.stop.set()
            thread = server.projects.thread
            if thread:
                thread.join(12)
        finally:
            STOP_TOKEN.unlink(missing_ok=True)

if __name__ == "__main__":
    main()
