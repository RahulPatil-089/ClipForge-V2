from pathlib import Path
import http.client
import json
import subprocess
import sys
import threading
import time
from urllib.parse import quote
import shutil
from uuid import uuid4
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
import app
import engine
import music
import effects
import presets

engine.configure()
root = engine.TEMP / ("verification-" + uuid4().hex)
root.mkdir()
app.CATALOG = root / "catalog.json"
music.INDEX = root / "music.json"
music.ROOT = root / "music"
music.ROOT.mkdir()
presets.PATH = root / "custom-presets.json"
effects.initialize()
from array import array
beat_fixture = array("h",(10000 if 0 <= i % 2000 < 80 else 0 for i in range(16000)))
beats, tempo = effects.pulse_analysis(beat_fixture)
assert len(beats) >= 6 and tempo == 120
server = app.ThreadingHTTPServer(("127.0.0.1", app.PORT), app.Handler)
server.projects = app.Projects()
threading.Thread(target=server.serve_forever, daemon=True).start()
created = []

def request(method, path, body=None, extra=None):
    headers = {"X-ClipForge": "1", **(extra or {})}
    if isinstance(body, dict):
        body = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    with_connection = http.client.HTTPConnection("127.0.0.1", app.PORT, timeout=30)
    try:
        with_connection.request(method, path, body, headers)
        response = with_connection.getresponse()
        data = response.read()
        return response.status, response.headers, json.loads(data) if response.headers["Content-Type"].startswith("application/json") else data
    finally:
        with_connection.close()

api = "/api/projects"
def ok(method, path, body=None, extra=None, status=200):
    actual, headers, payload = request(method, path, body, extra)
    assert actual == status, (method, path, actual, payload)
    return headers, payload

def state():
    return ok("GET", api)[1]

def get_job(job_id):
    return next(j for j in state()["projects"] if j["id"] == job_id)

def upload(path, **settings):
    _, job = ok("POST", "/api/upload", path.read_bytes(), {
        "X-ClipForge-Filename": quote(path.name),
        "X-ClipForge-Settings": quote(json.dumps(settings))
    }, status=202)
    created.append(job["id"])
    return job["id"]

def wait(job_id, accept="done", deadline=500):
    previous = None
    end = time.monotonic() + deadline
    while time.monotonic() < end:
        status = state()
        job = next(j for j in status["projects"] if j["id"] == job_id)
        if previous != job["stage"]:
            print(job["stage"], flush=True)
            previous = job["stage"]
        if not status["active"]:
            assert job["state"] == accept, job
            return job
        time.sleep(.5)
    raise RuntimeError("Processing timed out")

def ffmpeg(*args):
    return subprocess.check_output(["ffmpeg","-nostdin","-v","error","-y",*args])

def track(path):
    streams = json.loads(subprocess.check_output(["ffprobe","-v","error","-show_streams","-of","json",str(path)]))
    return streams["streams"][0]

def clip_url(job):
    return api + "/" + job["id"] + "/clips/" + job["clips"][0]["id"]

def export_path(job, clip):
    return engine.OUTPUTS / job["id"] / (clip["id"] + ".mp4")

try:
    for asset in ("/", "/app.css", "/app.js"):
        assert len(ok("GET", asset)[1]) > 300
    print("Dashboard assets and loopback HTTP OK", flush=True)
    assert len(ok("GET","/api/presets")[1]["presets"]) == 14
    ok("POST","/api/presets",{"name":"Smoke Custom","settings":{"category":"comedy"}},status=201)
    assert ok("GET","/api/presets")[1]["presets"]["Smoke Custom"]["settings"]["category"] == "comedy"
    audio_video = root / "gaming-fixture.mp4"
    ffmpeg("-f","lavfi","-i","testsrc2=size=640x360:rate=24","-f","lavfi","-i",
           "aevalsrc=if(between(t\\,8\\,13)\\,0.75\\,0.02)*sin(2*PI*440*t):s=16000",
           "-t","15","-c:v","libx264","-preset","ultrafast","-c:a","aac",str(audio_video))
    instrumental = root / "bed.wav"
    ffmpeg("-f","lavfi","-i","sine=frequency=800:sample_rate=48000","-t","2",str(instrumental))
    license = dict(name="Synthetic test tone", source="Locally generated FFmpeg sine", license="Test fixture",
                   genre="Calm ambient", mood="peaceful", commercial=True, permitted=True, unrestricted=False,
                   platforms=["youtube"], bpm=120)
    track_headers = {"X-ClipForge-Filename": "test.wav", "X-ClipForge-Track": quote(json.dumps(license))}
    _, imported = ok("POST", "/api/music", instrumental.read_bytes(), track_headers, status=201)
    assert ok("GET", "/api/music")[1]["tracks"][0]["duration"] == 2
    assert not music.rank([imported], "peaceful", "tiktok")
    assert music.rank([imported], "peaceful", "youtube")[0]["id"] == imported["id"]
    assert len(ok("GET", "/api/music/" + imported["id"] + "/media", extra={"Range": "bytes=0-127"}, status=206)[1]) == 128
    print("Music import, preview, ranking and platform licensing checks OK", flush=True)
    job_id = upload(audio_video, mode="audio", length=10, count=1, reframe=True)
    job = wait(job_id)
    clip = job["clips"][0]
    assert 2 <= clip["start"] <= 5 and clip["end"] - clip["start"] == 10, clip
    assert track(export_path(job, clip))["display_aspect_ratio"] == "9:16"
    assert track(export_path(job, clip))["width"] == 720
    print("Audio highlight, OpenCV reframing path, 720p and exact 9:16 OK", flush=True)
    assert clip["music"] is None and clip["music_explanation"]
    silent = root / "silent.mp4"
    ffmpeg("-f","lavfi","-i","color=blue:s=320x180:r=24","-t","3","-c:v","libx264",str(silent))
    silent_id = upload(silent, mode="audio", reframe=False, resolution=480, platform="youtube", director=True, intensity="advanced")
    mixed = wait(silent_id)["clips"][0]
    assert mixed["music"]["id"] == imported["id"] and mixed["director_choices"] and "tempo" in mixed
    output = engine.OUTPUTS / silent_id / (mixed["id"] + ".mp4")
    streams = json.loads(subprocess.check_output(["ffprobe","-v","error","-show_streams","-of","json",str(output)]))["streams"]
    assert {s["codec_type"] for s in streams} == {"audio","video"}
    assert abs(float(streams[0]["duration"]) - float(streams[1]["duration"])) < .10
    from array import array
    samples = array("h", ffmpeg("-i",str(output),"-vn","-ac","1","-ar","8000","-f","s16le","-"))
    peak = lambda start, end: max(abs(v) for v in samples[int(start*8000):int(end*8000)])
    assert peak(0,.08) < peak(.6,.8) * .4 and peak(2.92,2.99) < peak(.6,.8) * .4
    ok("DELETE", api+"/"+silent_id)
    print("Music auto selection, looping, synchronized output and edge fades OK", flush=True)
    url = clip_url(job)
    headers, preview = ok("GET", url+"/media", extra={"Range":"bytes=0-2047"}, status=206)
    headers, data = ok("GET", url+"/download")
    assert len(preview) == 2048 and data.startswith(preview) and "attachment" in headers["Content-Disposition"]
    for quality in (480, 1080):
        ok("POST", url+"/trim", {"start":7.5,"end":9.0,"settings":{"resolution":quality}}, status=202)
        job = wait(job_id)
        clip = job["clips"][0]
        video = track(export_path(job, clip))
        assert clip["start"] == 7.5 and video["width"] == quality and video["display_aspect_ratio"] == "9:16"
    assert len(ok("GET",api+"/"+job_id+"/source",extra={"Range":"bytes=0-127"},status=206)[1]) == 128
    ok("POST",url+"/split",{"at":8.2},status=202)
    pieces = wait(job_id)["clips"]
    assert len(pieces) == 3 and pieces[1]["end"] == pieces[2]["start"] == 8.2
    assert len(clip["platform_copy"]) == 4 and clip["titles"]
    thumbnails = ok("GET",url+"/thumbnail-options")[1]["options"]
    assert thumbnails
    for ext, magic in (("png",b"\x89PNG"),("jpg",b"\xff\xd8")):
        endpoint = url+"/thumbnail-"+ext
        ok("POST",endpoint,{"time":thumbnails[0]["time"],"text":"Smoke test 100%","crop":"square",
                            "font":"Arial","color":"#ffffff","outline":3},status=201)
        assert ok("GET",endpoint)[1].startswith(magic)
    print("Ranked thumbnail frames, PNG/JPEG rendering and platform copy verified",flush=True)
    print("Source comparison and split exports verified",flush=True)
    import io
    from zipfile import ZipFile
    with ZipFile(io.BytesIO(ok("GET",api+"/"+job_id+"/batch")[1])) as batch:
        assert len(batch.namelist()) == 3 and batch.testzip() is None
    assert ok("POST",api+"/"+job_id+"/rename",{"name":"Renamed fixture"})[1]["name"] == "Renamed fixture"
    clone = ok("POST",api+"/"+job_id+"/duplicate",{},status=201)[1]
    created.append(clone["id"])
    assert clone["id"] != job_id and len(clone["clips"]) == 3 and clone["source"]
    ok("DELETE",api+"/"+clone["id"])
    ok("POST",url+"/trim",{"start":0,"end":8,"settings":{"aspect":"16:9","fps":25,"resolution":480,"speed":2,"performance":"fast","crf":27,"freeze_tail":.5,"edge_fade":.1}},status=202)
    edited=wait(job_id)["clips"][0]
    video = track(export_path(job,edited))
    assert video["display_aspect_ratio"] == "16:9" and video["r_frame_rate"] == "25/1" and abs(float(video["duration"])-4.5)<.1
    assert edited["settings"]["performance"] == "fast"
    print("ZIP, rename, duplication, landscape 25 FPS and speed adjustment verified",flush=True)
    high_rate = root / "60fps.mp4"
    ffmpeg("-f","lavfi","-i","testsrc2=size=320x180:rate=60","-t","2","-c:v","libx264","-threads","2",str(high_rate))
    fast_id = upload(high_rate,mode="audio",performance="fast",aspect="4:5",fps=60,resolution=480)
    fast_job = wait(fast_id)
    fast_clip = fast_job["clips"][0]
    assert fast_job["source_info"]["fps"] == 60
    measured = track(export_path(fast_job,fast_clip))
    assert measured["display_aspect_ratio"] == "4:5" and measured["r_frame_rate"] == "60/1"
    ok("POST",clip_url(fast_job)+"/trim",{"start":0,"end":1.5,"settings":{"aspect":"1:1","fps":24,"performance":"quality"}},status=202)
    square=wait(fast_id)
    measured=track(export_path(square,square["clips"][0]))
    assert measured["display_aspect_ratio"] == "1:1" and measured["r_frame_rate"] == "24/1"
    ok("DELETE",api+"/"+fast_id)
    ok("GET","/api/projects/../database/projects.json",status=404)
    try:
        engine.local_path(Path("C:/Windows"))
    except RuntimeError:
        pass
    else:
        raise AssertionError("An out-of-workspace path was accepted")
    print("Portrait 60 FPS, square 24 FPS and storage boundary verified",flush=True)
    ok("DELETE", api+"/"+job_id+"/source")
    assert not get_job(job_id)["source"] and not server.projects.source(job_id).exists()
    ok("GET", url+"/download")
    ok("DELETE", url)
    ok("GET", url+"/media", status=404)
    ok("DELETE", api+"/"+job_id)
    assert not (engine.OUTPUTS / job_id).exists()
    print("Byte-range preview, download, 480p/1080p trim, source/clip/project deletion OK", flush=True)

    cancellable = upload(audio_video, mode="audio", length=10, count=2)
    ok("POST", api+"/"+cancellable+"/cancel")
    wait(cancellable, "cancelled")
    ok("DELETE", api+"/"+cancellable)
    ok("POST", "/api/youtube", {"url":"https://www.youtube.com/watch?v=abcdefghijk"}, status=400)
    ok("POST", "/api/youtube", {"url":"https://example.com/video", "authorized":True}, status=400)
    ok("GET", api, extra={"Host":"example.com"}, status=403)
    print("Cancellation, permission confirmation and localhost host check OK", flush=True)

    if "--audio-only" not in sys.argv:
        wave = root / "speech.wav"
        ps = ("Add-Type -AssemblyName System.Speech\n"
              "$voice = New-Object System.Speech.Synthesis.SpeechSynthesizer\n"
              f"$voice.SetOutputToWaveFile('{wave}')\n"
              "$voice.Speak('Here is the secret to making sourdough bread. "
              "Always keep your starter warm and feed it with fresh flour. "
              "Watch how the dough rises. The best crust is crisp and golden.')\n"
              "$voice.Dispose()")
        subprocess.run(["powershell", "-NoProfile", "-Command", ps], check=True)
        speech = root / "sourdough.mp4"
        ffmpeg("-f","lavfi","-i","color=black:s=640x360:r=24","-i",str(wave),
               "-shortest","-c:v","libx264","-preset","ultrafast","-c:a","aac",str(speech))
        speech_id = upload(speech, mode="speech", length=10, count=1, reframe=False, resolution=480)
        spoken = wait(speech_id)
        result = spoken["clips"][0]
        words = server.projects.jobs[speech_id]["words"]
        transcript = "".join(word["text"] for word in words)
        assert len(words) > 15 and ("dough" in transcript.lower() or "bread" in transcript.lower()), transcript
        assert result["hashtags"] and result["description"] and result["score"] > 0
        output = export_path(spoken, result)
        frames_with = ffmpeg("-threads","1","-i",str(output),"-an","-f","framemd5","-")
        assert len(set(line.rsplit(b",",1)[-1] for line in frames_with.splitlines() if not line.startswith(b"#"))) > 10
        first = ok("GET",clip_url(spoken)+"/transcript")[1]["words"][0]
        # Compare bed strength with and without a dialogue side chain.
        payload = {"start":result["start"],"end":result["end"],"corrections":{str(first["index"]):" Corrected"},
                   "settings":{"music":imported["id"],"platform":"youtube","captions":False,"music_volume":.8}}
        ok("POST", clip_url(spoken)+"/trim", payload, status=202)
        spoken = wait(speech_id)
        def bed_energy():
            import math
            data = array("h", ffmpeg("-i",str(output),"-vn","-ac","1","-ar","8000","-f","s16le","-"))
            data = data[8000:40000]
            return abs(sum(sample * complex(math.cos(i*math.tau/10),math.sin(i*math.tau/10))
                           for i,sample in enumerate(data)))
        ducked = bed_energy()
        payload["settings"]["ducking"] = False
        ok("POST", clip_url(spoken)+"/trim", payload, status=202)
        spoken = wait(speech_id)
        assert ducked < bed_energy() * .94
        for fmt, signature in (("srt",b"-->"),("vtt",b"WEBVTT"),("ass",b"[Events]")):
            body = ok("GET",clip_url(spoken)+"/"+fmt)[1]
            assert signature in body and b"Corrected" in body
        print("Measured dialogue ducking and verified corrected subtitle exports", flush=True)
        spoken = wait(speech_id)
        frames_without = ffmpeg("-threads","1","-i",str(output),"-an","-f","framemd5","-")
        distinct = set(line.rsplit(b",",1)[-1] for line in frames_without.splitlines() if not line.startswith(b"#"))
        assert len(distinct) <= 2 and frames_with != frames_without
        ok("DELETE", api+"/"+speech_id)
        assert (Path(engine.model_path("tiny")) / "model.bin").is_file()
        print("Tiny CPU INT8 word timestamps, speech scoring, content metadata and animated burn-in verified", flush=True)
    invalid = root / "corrupt.mp4"
    invalid.write_bytes(b"not video")
    broken = upload(invalid)
    assert wait(broken,"failed")["error"]
    ok("DELETE",api+"/"+broken)
    if "--youtube" in sys.argv:
        # Blender Foundation, Big Buck Bunny, CC BY 3.0.
        _, remote = ok("POST","/api/youtube",{"url":"https://www.youtube.com/watch?v=YE7VzlLtp-4",
                    "authorized":True,"settings":{"mode":"audio","performance":"fast","length":10,
                    "resolution":480,"count":1,"music":"none"}},status=202)
        created.append(remote["id"])
        online = wait(remote["id"],deadline=360)
        assert online["name"] and online["source"] and len(online["clips"]) == 1
        ok("DELETE",api+"/"+remote["id"])
        print("Authorized YouTube download through local API verified",flush=True)
    assert not state()["projects"]
    assert ok("POST","/api/music/starter",status=201)[1]["added"] == 3
    assert ok("POST","/api/music/starter",status=201)[1]["added"] == 0
    assert any(track["license"] == "CC0 1.0" for track in ok("GET","/api/music")[1]["tracks"])
    from unittest.mock import patch
    vanished = root / "vanished"
    vanished.mkdir()
    lookup = app.os.scandir
    def scandir_with_removed_directory(path):
        if Path(path) == vanished:
            raise FileNotFoundError("Simulated work-directory removal during storage polling")
        return lookup(path)
    with patch("app.os.scandir",side_effect=scandir_with_removed_directory):
        assert state()["storage"]["free"] > 0
    print("Storage polling tolerates concurrent work-directory removal",flush=True)
    scratch = root / "isolated-temp"
    scratch.mkdir()
    (scratch / "leftover.txt").write_text("fixture")
    original_temp = engine.TEMP
    engine.TEMP = scratch
    try:
        ok("POST", "/api/clean")
        assert not list(scratch.iterdir())
    finally:
        engine.TEMP = original_temp
    assert not app.Projects().jobs
    print("Temporary cleanup and catalog persistence OK", flush=True)
finally:
    if server.projects.active:
        server.projects.stop.set()
        if server.projects.thread:
            server.projects.thread.join(12)
    for job_id in created:
        if job_id in server.projects.jobs and server.projects.active != job_id:
            server.projects.delete(server.projects.jobs[job_id])
    server.shutdown()
    server.server_close()
    # The command creates this unique fixture directory under ClipForge's temp.
    assert root.resolve().parent == engine.TEMP.resolve()
    shutil.rmtree(root)
print("All smoke stages passed", flush=True)
