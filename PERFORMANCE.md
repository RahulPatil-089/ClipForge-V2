# ClipForge v0.0.2 implementation and performance report

## Delivered

- Independent Windows application, source, tests, Python 3.11 virtual environment, documented requirements and launcher pair.
- Local and sequential multi-file import, authorized YouTube import, source metadata, audio and visual highlight analysis, nonoverlapping automatic clips, source timestamps and engagement estimates with visible scoring signals.
- Permission-aware music import, preview, filtering and ranking, 13 heuristic moods, manual replacement, offset, looping, fading, gain control, limiting and measured dialogue ducking. Three opt-in procedural music loops and eight original sound effects are included.
- CPU INT8 word timestamps, animated, static and karaoke caption styles, nine caption presets, word correction, and SRT, ASS and VTT downloads.
- Four AI Director intensities and 14 built-in editing presets, editable settings and custom preset storage.
- Preview playback, source comparison, seekable timeline, two-way split, trim and regeneration, unrendered edit undo and redo, reframing, zoom, speed, freeze tail, color and intro/outro controls.
- Four sets of publishing copy, ranked thumbnail frames, manual frame selection and PNG/JPEG export with text controls.
- Fast, Balanced and Quality, four aspect ratios, 480p/720p/1080p, 24/25/30/60 FPS subject to source support, adjustable H.264 compression, individual downloads and per-project ZIP.
- Dashboard statistics, rename, duplicate, history, deletion confirmation in the workspace, local storage reporting, cleanup, cancellation, restart persistence and protected shutdown on port 8766.

## Partial coverage and remaining features

| Area | Included in this release | Remaining |
|---|---|---|
| Highlight analysis | Transcript cues, timing, intensity, sudden changes, motion and scene-change estimates | Face-activity scoring and richer reaction or dialogue classification |
| Reframing | Haar faces, prominence and mouth-region motion as an approximate speaker cue | Reliable multi-speaker identification and tracking |
| Music | Mood and genre rules, metadata-based existing-music screening, license declarations, limiter and gain | Reliable separation or detection of already-mixed music, LUFS mastering |
| Beat editing | Tempo and onset estimate, zoom accents, optional low-frequency flashes and effect placement | Beat-driven transitions, musical buildup detection and automatic dialogue-safe rearrangement |
| Timeline | Source ranges, separate split outputs, track status, edit controls, latest rendered preview | Drag-and-drop multitrack arrangement, internal silence jump cuts, cross-clip transitions and persistent edit history |
| Language and import | Local multilingual model options, public authorized YouTube videos, archive-compatible URL handling | Separate Hindi, Marathi, Base-model and completed livestream-archive test fixtures |
| Exports | Local output directory with external destinations via browser download | Native external folder selector and automatic social publishing |

## Verification

| Suite | Result |
|---|---|
| Full smoke suite plus live authorized import | Passed. Includes real Whisper Tiny transcription, speech and no-dialogue fixtures, clip selection, music permissions and ranking, measured ducking, fade and A/V sync checks, beat and sound effects, subtitles, editing, presets, AI Director, thumbnails, metadata, four aspect ratios and four frame rates, corrupt input, cancellation, ZIP, project operations and cleanup. |
| Windows lifecycle and Chromium | Passed. Uses the actual batch launchers, rejects invalid shutdown tokens, refuses shutdown during an active upload, restarts with saved project state, and verifies rendered playback, timeline seeking, comparison, undo and redo in Chromium. |
| Dependency check | Passed. `pip check` found no broken requirements. |
| ClipN Clips protection | Passed. Ten source, configuration and web files at `E:\AI-Clipping\clipforge` have matching SHA-256 hashes before and after development. Runtime source was checked for references to the original project or port. The only E: path in the runtime source is the read-only Whisper model lookup. |

Earlier iterations exposed a generated source escape error, a Chromium test-launch issue, and a storage-polling race during temporary-directory removal. The source and harness were corrected, and the corresponding checks were rerun. The deliberately corrupt MP4 is expected to produce a failed project state and is a passing error-handling case.

The live fixture was Blender Foundation's [Big Buck Bunny](https://www.youtube.com/watch?v=YE7VzlLtp-4), credited to Blender Foundation and released under [CC BY 3.0](https://peach.blender.org/about/). The temporary import and renders were removed after validation.

## Measured on the target PC

Intel Core i5-5200U at 2.20 GHz, two physical cores and four logical processors, approximately 11.9 GiB of installed memory. Workloads ran CPU-first.

| Measurement | Result |
|---|---:|
| Full smoke with the authorized YouTube fixture | 79.48 s |
| Windows lifecycle and Chromium verification | 14.41 s |
| Full local smoke under working-set sampling | 51.8 s |
| Peak sampled combined working set for local smoke descendants and harness | 367.0 MiB |
| Largest individual Python working set observed | 246.2 MiB |
| Largest individual FFmpeg working set observed | 232.7 MiB |

The working-set run sampled 196 times at roughly quarter-second intervals. Summed per-process working sets can count shared pages more than once and can miss spikes between samples. The workload uses short synthetic sources. Long-source performance depends on codec, duration, content, model, and resolution. A 1080p render, intensive face tracking or Whisper Base can take materially longer on this CPU. One heavy video job runs at a time. Visual analysis uses a 96 × 54, 2 FPS grayscale proxy, Whisper audio is extracted in chunks, and render threads are capped.

## Dependencies and storage

Installed into `D:\ClipForge-0.0.2\.venv` using local pip cache: Faster-Whisper 1.2.1, OpenCV Headless 4.11.0.86, NumPy 2.4.6, yt-dlp 2026.11.23, yt-dlp-ejs 0.8.0 and their Python dependencies. The existing Python, FFmpeg, FFprobe and Node installations were reused. The Tiny model was read from the existing E: snapshot. New caches, models, catalogs, media and logs use the D: workspace.

Evidence is recorded in [the baseline manifest](config/original-source-before.json), [the final manifest](config/original-source-after.json), [the smoke log](logs/smoke-verification.log), [the Chromium and lifecycle log](logs/lifecycle-verification.log), and [the memory samples summary](logs/benchmark.json). Run [the benchmark](tests/benchmark.py) with port 8766 free to repeat the local measurement.
