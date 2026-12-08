
"""Local editing presets and explainable highlight strategies."""
import json
import threading

import engine

DEFINITIONS = {
    "PUBG / BGMI Gaming": ("gaming","Phonk","yellow","cinematic","impact",26),
    "Gaming Highlights": ("gaming","Gaming beats","gaming","neutral","impact",32),
    "Funny Streamer Moments": ("streamers","Comedy","neon","neutral","comedy",25),
    "Streamer Rage": ("streamers","Phonk","gaming","cinematic","impact",22),
    "Anime Fight": ("anime","Epic orchestral","anime","cinematic","cinematic-hit",28),
    "Emotional Anime": ("anime","Emotional piano","anime","cool","none",36),
    "Anime Romance": ("anime","Acoustic","minimal","warm","none",35),
    "Podcast": ("podcasts","Hip-hop instrumental","podcast","warm","none",44),
    "Motivational": ("motivational","Motivational","motivational","cinematic","cinematic-hit",38),
    "Horror": ("general","Horror ambience","cinematic","cool","suspense",30),
    "Cinematic": ("general","Cinematic","cinematic","cinematic","cinematic-hit",36),
    "Comedy": ("comedy","Comedy","bold","neutral","comedy",26),
    "Educational": ("podcasts","Calm ambient","minimal","neutral","none",45),
    "General Shorts": ("general","Gaming beats","bold","neutral","auto",30),
}
CAPTIONS = {
    "bold": dict(font="Impact",caption_size=64,accent="#C4A5FF"),
    "minimal": dict(font="Arial",caption_size=44,accent="#FFFFFF",caption_style="static"),
    "gaming": dict(font="Impact",caption_size=59,accent="#73EEFF"),
    "anime": dict(font="Arial",caption_size=49,accent="#FFD982"),
    "podcast": dict(font="Segoe UI",caption_size=47,caption_style="static",caption_background=True),
    "cinematic": dict(font="Arial",caption_size=43,accent="#FFEAC5"),
    "motivational": dict(font="Impact",caption_size=62,accent="#FBCB38"),
    "neon": dict(font="Verdana",caption_size=54,accent="#F89BFF"),
    "yellow": dict(font="Impact",caption_size=60,accent="#FFE13F"),
}
STRATEGIES = {
    "gaming": (.18,.29,.21,.32,"kill squad health loot victory clutch win fight"),
    "podcasts": (.70,.13,.09,.08,"because question explain lesson think example"),
    "anime": (.33,.20,.17,.30,"promise fight believe love destiny friend"),
    "streamers": (.34,.25,.20,.21,"what wow wait chat seriously actually no way"),
    "motivational": (.67,.17,.10,.06,"discipline goal dream success hard change believe"),
    "comedy": (.47,.24,.18,.11,"laugh joke funny seriously weird punchline"),
    "general": (.50,.20,.12,.18,"secret finally why how watch wait best"),
}
INTENSITIES = {"minimal":0,"balanced":1,"advanced":2,"maximum":3}
PATH = engine.ROOT / "config" / "presets.json"
LOCK = threading.RLock()


def builtin():
    result = {}
    for name,(category,genre,caption,grade,sfx,length) in DEFINITIONS.items():
        result[name] = {"genre":genre,"settings":dict(CAPTIONS[caption], category=category, grade=grade,
            sfx=sfx, length=length, music_genre=genre, zoom=.04 if grade=="cinematic" else .02,
            voice_volume=1, music_volume=.16, resolution=720, ducking=True)}
    return result


def custom():
    with LOCK:
        path = engine.local_path(PATH)
        return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def save(name, settings):
    if not isinstance(name,str) or not 1 <= len(name.strip()) <= 60 or name.strip() in DEFINITIONS:
        raise ValueError("Choose a unique custom preset name of up to 60 characters.")
    with LOCK:
        entries = custom()
        if len(entries) >= 150 and name.strip() not in entries:
            raise ValueError("The custom preset library is full.")
        entries[name.strip()] = {"genre": "Use estimated mood", "settings": settings}
        path = engine.local_path(PATH.with_suffix(".pending"))
        path.write_text(json.dumps(entries,ensure_ascii=False),encoding="utf-8")
        path.replace(PATH)


def direct(configuration, mood, signal):
    options = dict(configuration)
    if not options["director"]:
        return options, []
    intensity = INTENSITIES[options["intensity"]]
    options["director"] = False
    choices = [f"Used the {options['category']} strategy and {configuration['intensity']} intensity.",
               f"Estimated mood from transcript and highlight strength: {mood}."]
    options["ducking"] = True
    options["reframe"] = True
    options["caption_style"] = "animated" if intensity else "static"
    options["sfx"] = "auto" if intensity > 1 else "none"
    options["zoom"] = (0,.025,.045,.07)[intensity] if (signal or 0) < .82 else 0
    options["beat_sync"] = intensity > 1
    if options["performance"] == "fast":
        options.update(reframe=False, caption_style="static", zoom=0, beat_sync=False)
    options["grade"] = "cinematic" if intensity > 1 and mood in {"dramatic","cinematic","aggressive"} else options["grade"]
    if options["zoom"]:
        choices.append("Applied a brief zoom. Face framing uses a smoothed crop.")
    else:
        choices.append("Kept the original camera scale.")
    choices.append("Enabled dialogue-triggered music ducking and " + options["caption_style"] + " captions.")
    return options, choices
