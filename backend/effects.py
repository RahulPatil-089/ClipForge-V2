
"""CPU-friendly envelope analysis and original procedural sound effects."""
from array import array
import math
import random
import wave

import engine

EFFECTS = {
    "whoosh": (.36,180), "impact": (.30,68), "bass-drop": (.56,48),
    "pop": (.12,290), "comedy": (.25,510), "cinematic-hit": (.52,84),
    "suspense": (.45,124), "notification": (.27,660),
}


def sound_path(name):
    if name not in EFFECTS:
        raise ValueError("Unknown sound effect.")
    return engine.local_path(engine.ROOT / "data/sfx" / (name + ".wav"))


def initialize():
    rate = 24000
    for name, (duration, pitch) in EFFECTS.items():
        path = sound_path(name)
        if path.is_file():
            continue
        rng = random.Random(name)
        samples = array("h")
        for i in range(round(duration * rate)):
            t = i / rate
            u = t / duration
            attack = min(1, t / .018)
            envelope = attack * (1 - u)**2
            tone = math.sin(math.tau * pitch * t * (1 - .34*u))
            noise = rng.uniform(-1, 1)
            amount = .85 if name == "whoosh" else .15
            samples.append(round(15500 * envelope * ((1-amount)*tone + amount*noise)))
        pending = engine.local_path(path.with_suffix(".pending"))
        with wave.open(str(pending), "wb") as target:
            target.setparams((1, 2, rate, len(samples), "NONE", "not compressed"))
            target.writeframes(samples.tobytes())
        pending.replace(path)


def pulse_analysis(samples, rate=4000):
    step = max(1, rate // 50)
    envelope = []
    for index in range(0, len(samples), step):
        block = samples[index:index+step]
        envelope.append(math.sqrt(sum(sample*sample for sample in block) / len(block)))
    if len(envelope) < 50:
        return [], 0
    flux = [0] + [max(0, b-a) for a,b in zip(envelope,envelope[1:])]
    threshold = max(120, sum(flux) / len(flux) * 4)
    beats = []
    for i, height in enumerate(flux):
        if height >= threshold and height >= max(flux[max(0,i-4):i+5]):
            time = i / 50
            if not beats or time - beats[-1] >= .28:
                beats.append(time)
    spacing = sorted(b-a for a,b in zip(beats, beats[1:]) if .27 <= b-a <= 1.5)
    bpm = round(60 / spacing[len(spacing)//2]) if spacing else 0
    return beats, bpm


def analyze(track, offset, length, work, cancel):
    from music import media_path
    pcm = work / "beats.pcm"
    engine.run(["ffmpeg","-nostdin","-v","error","-y", "-ss",str(offset % track["duration"]),
                "-stream_loop","-1","-protocol_whitelist","file","-i",str(media_path(track)),
                "-t", str(min(45, length)), "-vn","-ac","1","-ar","4000","-f","s16le",str(pcm)],
               work, cancel)
    samples = array("h")
    samples.frombytes(pcm.read_bytes())
    return pulse_analysis(samples)
