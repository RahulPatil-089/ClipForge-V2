
"""Rank existing video frames and render text treatments without image models."""
import math
import os
from pathlib import Path
import re
import shutil

import engine

DIRECTORY = engine.ROOT / "data/thumbnails"
CROPS = {"vertical": (720,1280), "landscape": (1280,720), "square": (900,900)}
FONTS = {"Arial":"arial.ttf","Impact":"impact.ttf","Segoe UI":"segoeui.ttf"}


def suggest(source, duration):
    import cv2
    capture = cv2.VideoCapture(str(source))
    cv2.setNumThreads(1)
    faces = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
    candidates = []
    previous = None
    try:
        for fraction in (.08,.17,.27,.37,.48,.58,.69,.80,.91):
            time = round(duration*fraction, 3)
            capture.set(cv2.CAP_PROP_POS_MSEC, time*1000)
            ok, frame = capture.read()
            if not ok:
                continue
            gray = cv2.cvtColor(cv2.resize(frame,(180,180)),cv2.COLOR_BGR2GRAY)
            sharpness = min(1,cv2.Laplacian(gray,cv2.CV_32F).var()/550)
            bright = max(0,1-abs(float(gray.mean())-128)/128)
            detected = [] if faces.empty() else faces.detectMultiScale(gray,1.17,4,minSize=(20,20))
            visibility = min(1,len(detected)*.65)
            composition = max((1-abs(x+w/2-90)/90 for x,y,w,h in detected),default=.35)
            motion = min(1,float(cv2.absdiff(gray,previous).mean())/80) if previous is not None else 0
            previous = gray
            score = .31*sharpness + .25*visibility + .17*bright + .12*composition + .15*motion
            candidates.append({"time":time,"score":round(score*100),"face_count":len(detected)})
    finally:
        capture.release()
    return sorted(candidates,key=lambda row: (-row["score"],row["time"]))[:4]


def render(source, output, data, duration, work, cancel):
    time = data.get("time")
    if type(time) not in (float,int) or not math.isfinite(time) or not 0 <= time < duration:
        raise ValueError("Select a frame inside the rendered clip.")
    crop, font, color = data.get("crop"),data.get("font"),data.get("color")
    text = data.get("text", "")
    outline = data.get("outline",4)
    if crop not in CROPS or font not in FONTS or not isinstance(color,str) or not re.fullmatch(r"#[0-9A-Fa-f]{6}",color):
        raise ValueError("Invalid thumbnail style.")
    if not isinstance(text,str) or len(text) > 70 or any(ord(ch) < 32 for ch in text):
        raise ValueError("Use up to 70 single-line characters.")
    if type(outline) is not int or not 0 <= outline <= 12:
        raise ValueError("Invalid outline width.")
    w,h = CROPS[crop]
    filters = f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},setsar=1"
    if text.strip():
        font_path = Path(os.environ.get("SystemRoot","C:/Windows")) / "Fonts" / FONTS[font]
        if not font_path.is_file():
            raise ValueError("The selected Windows font is unavailable.")
        shutil.copyfile(font_path,work/"thumbnail.ttf")
        lines = textwrap(text)
        (work/"thumbnail.txt").write_text(lines,encoding="utf-8")
        filters += (",drawtext=fontfile=thumbnail.ttf:textfile=thumbnail.txt:expansion=none:"
                    f"fontcolor=0x{color[1:]}:bordercolor=black:borderw={outline}:fontsize={round(w/17)}:"
                    "x=(w-text_w)/2:y=h*0.79-text_h/2:line_spacing=4")
    pending = work / output.name
    engine.run(["ffmpeg","-nostdin","-hide_banner","-v","error","-y","-filter_threads","1",
                "-ss",str(time),*engine.INPUT,"-i",str(source),"-frames:v","1","-vf",filters,
                "-threads","1","-update","1",str(pending)],work,cancel)
    if not pending.is_file():
        raise ValueError("A frame could not be decoded at that time.")
    output.parent.mkdir(exist_ok=True)
    pending.replace(output)


def textwrap(text):
    from textwrap import fill
    return fill(text,width=22,break_long_words=True)
