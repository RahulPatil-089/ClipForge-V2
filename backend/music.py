
"""Local music assets, declared permissions, and deterministic mood matching."""
import json
import math
from pathlib import Path
import re
import threading
from uuid import uuid4

import engine

ROOT = engine.ROOT / "data/music"
INDEX = engine.ROOT / "data/database/music.json"
FORMATS = {".mp3", ".wav", ".flac", ".ogg", ".m4a"}
MOODS = ("aggressive", "energetic", "emotional", "sad", "romantic", "funny",
         "suspenseful", "horror", "cinematic", "motivational", "peaceful", "dramatic", "victorious")
CUES = {
    "aggressive": "attack rage fight battle squad damage",
    "energetic": "excited fast rush go speed",
    "emotional": "heart remember goodbye tears hope",
    "sad": "lost sorry grief crying miss",
    "romantic": "love kiss romance date together",
    "funny": "laugh funny joke hilarious ridiculous",
    "suspenseful": "wait quiet hiding footsteps mystery",
    "horror": "monster horror ghost scream haunted",
    "cinematic": "journey world destiny legend",
    "motivational": "goal success discipline believe improve",
    "peaceful": "relax calm breathe peaceful nature",
    "dramatic": "betrayal impossible shock disaster",
    "victorious": "win won winner victory champion clutch",
}
GENRES = {
    "aggressive":"Phonk", "energetic":"Gaming beats", "emotional":"Emotional piano",
    "sad":"Emotional piano", "romantic":"Acoustic", "funny":"Comedy",
    "suspenseful":"Horror ambience", "horror":"Horror ambience",
    "cinematic":"Cinematic", "motivational":"Motivational", "peaceful":"Calm ambient",
    "dramatic":"Epic orchestral", "victorious":"Electronic",
}
PLATFORMS = {"youtube", "instagram", "facebook", "tiktok"}
LOCK = threading.RLock()


def read():
    with LOCK:
        path = engine.local_path(INDEX)
        return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else []


def media_path(track):
    return engine.local_path(ROOT / (track["id"] + track["suffix"]))


def validate(data):
    result = {}
    for key in ("name", "artist", "genre", "source", "license", "attribution"):
        value = data.get(key, "")
        if not isinstance(value, str) or len(value) > 500:
            raise ValueError(f"Invalid track {key}.")
        result[key] = value.strip()
    if not all(result[key] for key in ("name", "source", "license")):
        raise ValueError("Enter a track name, source, and license.")
    mood = data.get("mood")
    if mood not in MOODS:
        raise ValueError("Select a supported track mood.")
    bpm = float(data.get("bpm") or 0)
    if not math.isfinite(bpm) or not 0 <= bpm <= 300:
        raise ValueError("BPM must be between 0 and 300.")
    platforms = data.get("platforms", [])
    if not isinstance(platforms, list) or any(p not in PLATFORMS for p in platforms):
        raise ValueError("Invalid track platform permissions.")
    return dict(result, mood=mood, bpm=bpm, platforms=platforms,
                commercial=data.get("commercial") is True, permitted=data.get("permitted") is True,
                unrestricted=data.get("unrestricted") is True)


def add(stream, length, filename, data, work, cancel):
    suffix = Path(filename).suffix.lower()
    if suffix not in FORMATS:
        raise ValueError("Select MP3, WAV, FLAC, OGG or M4A audio.")
    if Path(filename).name != filename or re.search(r"[\x00-\x1f\\/:]", filename):
        raise ValueError("Invalid audio filename.")
    track = dict(validate(data), id=uuid4().hex, suffix=suffix)
    path = media_path(track)
    temporary = work / ("track" + suffix)
    with temporary.open("xb") as output:
        while length:
            block = stream.read1(min(length, 1024 * 1024))
            if not block:
                raise ValueError("The audio upload was incomplete.")
            output.write(block)
            length -= len(block)
    try:
        info = json.loads(engine.run([
            "ffprobe", "-v", "error", "-protocol_whitelist", "file",
            "-format_whitelist", "mp3,wav,flac,ogg,mov", "-show_format", "-show_streams",
            "-of", "json", str(temporary)], work, cancel, capture=True))
    except RuntimeError as error:
        raise ValueError("FFprobe could not read the uploaded audio.") from error
    if not any(s["codec_type"] == "audio" for s in info["streams"]):
        raise ValueError("The track must contain audio.")
    duration = float(info["format"].get("duration", 0))
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError("The audio needs a finite, positive duration.")
    track["duration"] = duration
    with LOCK:
        tracks = read()
        index = engine.local_path(INDEX.with_suffix(".pending"))
        index.write_text(json.dumps([*tracks, track], ensure_ascii=False), encoding="utf-8")
        temporary.replace(path)
        try:
            index.replace(INDEX)
        except OSError:
            path.unlink(missing_ok=True)
            raise
    return track


def mood_for(words, score):
    tokens = set(re.findall(r"[a-z]+", words.lower()))
    matches = {mood: len(tokens.intersection(cues.split())) for mood, cues in CUES.items()}
    winner = max(matches, key=matches.get)
    return winner if matches[winner] else ("energetic" if (score or 0) >= .58 else "peaceful")


def rank(tracks, mood, platform, preferred=""):
    eligible = [
        track for track in tracks
        if track["permitted"] and track["commercial"]
        and (track["unrestricted"] or (platform in track["platforms"] and platform in PLATFORMS))
        and media_path(track).is_file()
    ]
    def match(track):
        genre = track["genre"].casefold()
        return 3*(track["mood"] == mood) + (genre == GENRES[mood].casefold()) + 2*(bool(preferred) and genre == preferred.casefold())
    return sorted((track for track in eligible if match(track)), key=lambda track: (-match(track), track["name"].casefold()))


def select(settings, mood, has_existing_music=False):
    tracks = read()
    platform = settings["platform"]
    selection = settings["music"]
    if selection == "none":
        return None, [], "Background music disabled."
    ranked = rank(tracks, mood, platform,settings.get("music_genre",""))
    if selection == "auto":
        if has_existing_music:
            return None, ranked, "Source metadata indicates existing music. Automatic layering was skipped."
        if not ranked:
            return None, ranked, "No suitable track with declared commercial and platform permission."
        return ranked[0], ranked, "Matched the estimated mood and declared track permissions."
    selected = next((track for track in tracks if track["id"] == selection), None)
    if not selected or not any(track["id"] == selection for track in rank([selected], selected["mood"], platform)):
        raise ValueError("This track is unavailable or lacks the declared permissions for this export.")
    return selected, ranked, "Manually selected track."
