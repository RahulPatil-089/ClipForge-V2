# ClipForge v0.0.2

ClipForge turns local footage and authorized YouTube videos into short clips on your Windows PC. FFmpeg renders the edits, Faster-Whisper supplies word timings, and local rules score highlights, select licensed music and propose editing choices.

## Start and stop

1. Run [start.bat](start.bat) from the project folder. The launcher uses the bundled Python virtual environment and opens [the local workspace](http://127.0.0.1:8766).
2. Choose **New project**, drop one or more videos, or submit a YouTube video you have permission to import. Multiple local videos run sequentially while the workspace is open.
3. Choose a content category or apply one of the 14 presets. Set clip duration and count, or enter an exact source interval. Enable **AI Director** for an editable automatic treatment.
4. Review the clips under **Project history**. Use **Edit** to seek, compare the source, split, change settings or correct caption words. **Render edit** updates the preview and downloadable export.
5. Use **Music library** to import licensed tracks or add the three included procedural loops. Select **Thumbnail** on a clip to generate an image from ranked or manually selected frames.
6. Run [stop.bat](stop.bat) to shut down. If a job is active, wait for it to finish or cancel it in the workspace before stopping.

Use `start.bat --headless` to start the server without opening a browser. FFmpeg and FFprobe must be on PATH. Node supports YouTube extraction. The included `.venv` uses the existing Python 3.11 installation at `E:\Software\Python311`.

## Export and storage

The default export is 720 × 1280 at 30 FPS, H.264/AAC MP4. The editor also supports 16:9, 1:1 and 4:5, 480p through 1080p, selectable quality and 24/25/30 FPS. Select 60 FPS with a source that supports it. Download MP4s individually or download a project's clips as a ZIP. Use the browser's save-location chooser to place a downloaded copy outside the workspace.

Uploads, exports, music, sound effects, thumbnails, the catalog and work files live in `D:\ClipForge-0.0.2\data`. Dependency and model caches live under `cache`. Newly downloaded Whisper model files live under `models`. The application opens the existing Tiny model snapshot on E: for inference when available.

## Verification and reference

Close the application before running the tests. In PowerShell from the workspace:

```powershell
.\.venv\Scripts\python.exe -B tests/smoke.py
.\.venv\Scripts\python.exe -B tests/lifecycle.py --browser
```

Use `--audio-only` for the shorter smoke run. Use `--youtube` to add the authorized network fixture. Chromium browser verification uses an installed Chrome or Edge and a temporary profile on D:.

- [Architecture and storage boundaries](ARCHITECTURE.md)
- [Music and sound-effect licensing](MUSIC-LICENSING.md)
- [Performance and release verification](PERFORMANCE.md)
- [Dependency requirements](requirements.txt)
