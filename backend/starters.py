
"""Generate opt-in starter loops from original note patterns."""
from array import array
import math
from pathlib import Path
import tempfile
import threading
import wave

import engine
import music

STARTERS = {
    "Lilac Keys": (76,"Emotional piano","emotional",((60,64,67),(57,60,64),(53,57,60),(55,59,62))),
    "Quiet Orbit": (90,"Calm ambient","peaceful",((48,55,60),(50,57,62),(45,52,57),(47,54,59))),
    "Midnight Sprint": (124,"Gaming beats","energetic",((48,55,60),(48,55,63),(46,53,58),(43,50,55))),
}


def write_loop(output,bpm,genre,chords):
    rate = 24000
    beat = 60/bpm
    length = 4*len(chords)*beat
    samples = array("h")
    for i in range(round(length*rate)):
        time = i/rate
        count = time/beat
        chord = chords[min(len(chords)-1,int(count/4))]
        pos = time % (beat/2)
        note = chord[int(count*2)%len(chord)]
        freq = 440*2**((note-69)/12)
        harmonic = math.sin(math.tau*freq*pos) + .23*math.sin(math.tau*2*freq*pos)
        envelope = min(1,pos/.022)*math.exp(-pos*8)
        rhythm = 0
        if genre == "Gaming beats":
            onset = time % beat
            rhythm = .25*min(1,onset/.012)*math.exp(-onset*26)*math.sin(math.tau*(50+24*math.exp(-onset*18))*onset)
        edge = min(1,time/.012,(length-time)/.012)
        samples.append(round(14000*edge*(.46*harmonic*envelope+rhythm)))
    with wave.open(str(output),"wb") as target:
        target.setparams((1,2,rate,len(samples),"NONE","not compressed"))
        target.writeframes(samples.tobytes())


def install():
    added = []
    with music.LOCK:
        installed = {(track["name"],track["source"]) for track in music.read()}
        provenance = "ClipForge v0.0.2 procedural starter loops"
        for name,(bpm,genre,mood,chords) in STARTERS.items():
            if (name,provenance) in installed:
                continue
            with tempfile.TemporaryDirectory(prefix="starter-",dir=engine.TEMP) as temp:
                work = Path(temp)
                fixture = work/"generated.wav"
                write_loop(fixture,bpm,genre,chords)
                options = dict(name=name,artist="ClipForge procedural audio",genre=genre,mood=mood,bpm=bpm,
                               source=provenance,license="CC0 1.0",commercial=True,permitted=True,unrestricted=True)
                with fixture.open("rb") as stream:
                    added.append(music.add(stream,fixture.stat().st_size,fixture.name,options,work,threading.Event()))
    return added
