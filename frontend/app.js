"use strict";
const $ = (id) => document.getElementById(id);
const api = "/api/projects";
const state = {source: "local", files: [], tracks: [], active: null, submitting: false, cards: new Map()};
const fonts = ["Arial", "Impact", "Segoe UI", "Verdana", "Tahoma"];
const defaults = {mode:"auto", model:"tiny", length:30, count:3, resolution:720,
  reframe:true, captions:true, font:"Arial", position:"bottom", color:"#FFFFFF", accent:"#C5FF51", music:"auto", platform:"", music_volume:.20, voice_volume:1, music_offset:0, ducking:true,
  caption_size:53, caption_outline:4, caption_shadow:1, caption_background:false, caption_style:"animated",
  beat_sync:false, flash:false, sfx:"none", sfx_volume:.18, zoom:0, grade:"neutral",
  brightness:0, contrast:1, saturation:1, sharpen:0, category:"general", director:false,
  intensity:"balanced", sensitivity:.5, min_duration:10, max_duration:180,
  manual_start:null, manual_end:null, music_genre:"", performance:"balanced", aspect:"9:16",fps:30,crf:23,speed:1,language:"auto",trim_silence:false,freeze_tail:0,edge_fade:0};
const categories = ["gaming","podcasts","anime","streamers","motivational","comedy","general"];
const sfxNames = ["whoosh","impact","bass-drop","pop","comedy","cinematic-hit","suspense","notification"];

function node(tag, text, cls) {
  const element = document.createElement(tag);
  if (text != null) element.textContent = text;
  if (cls) element.className = cls;
  return element;
}
function button(text, callback) {
  const control = node("button", text);
  control.type = "button";
  control.addEventListener("click", callback);
  return control;
}
function configFields(parent, values, edit = false) {
  function field(where, title, key, choices, type = "number", min, max) {
    const label = node("label", title, type === "checkbox" ? "check" : "");
    const control = node(choices ? "select" : "input");
    control.name = key;
    if (choices) {
      for (const [value, text] of choices) {
        const option = node("option", text);
        option.value = value;
        control.append(option);
      }
      control.value = values[key];
    } else {
      control.type = type;
      if (type === "checkbox") {
        control.checked = values[key];
        label.prepend(control);
        where.append(label);
        return;
      }
      control.value = values[key];
      if (type === "number") {
        control.min = min;
        control.max = max;
        control.required = !["manual_start","manual_end"].includes(key);
        if (!control.required) control.step = ".001";
        if (["music_volume","voice_volume","music_offset","sfx_volume","zoom","brightness","contrast","saturation","sharpen","sensitivity","speed","freeze_tail","edge_fade"].includes(key)) control.step = "0.01";
      }
    }
    label.append(control);
    where.append(label);
  }
  parent.replaceChildren();
  if (!edit) {
    field(parent, "Detection", "mode", [["auto","Automatic"],["speech","Transcript"],["audio","Audio energy"]]);
    field(parent, "Clip length (sec)", "length", null, "number", 10, 180);
    field(parent, "Max clips", "count", null, "number", 1, 12);
  }
  const musicOptions = [["auto","Auto match"],["none","No added music"],...state.tracks.filter((t) => t.permitted && t.commercial).map((t) => [t.id,t.name])];
  field(parent, "Content category", "category", categories.map((category) => [category,category]));
  field(parent, "AI Director", "director", null, "checkbox");
  field(parent, "Director intensity", "intensity", ["minimal","balanced","advanced","maximum"].map((level) => [level,level]));
  if (!edit) {
    field(parent, "Minimum duration", "min_duration", null, "number", 10, 180);
    field(parent, "Maximum duration", "max_duration", null, "number", 10, 180);
    field(parent, "Highlight sensitivity", "sensitivity", null, "number", 0, 1);
    field(parent, "Manual source start (sec)", "manual_start", null, "number", 0, 604800);
    field(parent, "Manual source end (sec)", "manual_end", null, "number", 0, 604800);
  }
  field(parent, "Preferred music genre", "music_genre", null, "text");
  field(parent, "Background music", "music", musicOptions);
  field(parent, "Publishing platform", "platform", [["","Any platform"],["youtube","YouTube Shorts"],["instagram","Instagram Reels"],["facebook","Facebook Reels"],["tiktok","TikTok"]]);
  field(parent, "Performance", "performance", [["fast","Fast"],["balanced","Balanced"],["quality","Quality"]]);
  field(parent, "Export resolution", "resolution", [480,720,1080].map((v) => [v, v + "p"]));
  field(parent, "Aspect ratio", "aspect", ["9:16","16:9","1:1","4:5"].map((value) => [value,value]));
  field(parent, "Frame rate", "fps", [24,25,30,60].map((value) => [value,value + " FPS"]));
  field(parent, "Compression (CRF)", "crf", null, "number",16,32);
  field(parent, "Playback speed", "speed", null, "number",.5,2);
  field(parent, "Freeze end (sec)", "freeze_tail", null, "number",0,3);
  field(parent, "Intro/outro fade (sec)", "edge_fade", null, "number",0,1);
  if (!edit) {
    field(parent, "Transcription language", "language", [["auto","Auto detect"],["en","English"],["hi","Hindi"],["mr","Marathi"]]);
    field(parent, "Trim quiet clip edges", "trim_silence", null, "checkbox");
  }
  const details = node("details");
  details.append(node("summary", edit ? "Framing and subtitle style" : "Model, framing, and subtitles"));
  const advanced = node("div", null, "settings");
  details.append(advanced);
  parent.append(details);
  if (!edit) field(advanced, "Whisper model", "model", [["tiny","Tiny · faster"],["base","Base · more accurate"]]);
  field(advanced, "Font", "font", fonts.map((v) => [v,v]));
  field(advanced, "Position", "position", [["bottom","Bottom"],["middle","Middle"],["top","Top"]]);
  field(advanced, "Text color", "color", null, "color");
  field(advanced, "Active word", "accent", null, "color");
  field(advanced, "Animate subtitles", "captions", null, "checkbox");
  field(advanced, "Track faces", "reframe", null, "checkbox");
  field(advanced, "Music volume (0 to 1)", "music_volume", null, "number", 0, 1);
  field(advanced, "Original volume (0 to 2)", "voice_volume", null, "number", 0, 2);
  field(advanced, "Music start (sec)", "music_offset", null, "number", 0, 86400);
  field(advanced, "Duck music under dialogue", "ducking", null, "checkbox");
  field(advanced, "Caption style", "caption_style", [["animated","Animated words"],["karaoke","Karaoke"],["static","Static"]]);
  field(advanced, "Caption size", "caption_size", null, "number", 16, 90);
  field(advanced, "Outline", "caption_outline", null, "number", 0, 12);
  field(advanced, "Shadow", "caption_shadow", null, "number", 0, 12);
  field(advanced, "Caption background", "caption_background", null, "checkbox");
  field(advanced, "Sound effect", "sfx", [["none","Off"],["auto","Match mood"],...sfxNames.map((name) => [name,name.replace("-", " ")])]);
  field(advanced, "Sound effect volume", "sfx_volume", null, "number", 0, 1);
  field(advanced, "Beat sync", "beat_sync", null, "checkbox");
  field(advanced, "Allow occasional flashes", "flash", null, "checkbox");
  field(advanced, "Zoom intensity", "zoom", null, "number", 0, .18);
  field(advanced, "Color preset", "grade", ["neutral","cinematic","warm","cool","monochrome"].map((name) => [name,name]));
  field(advanced, "Brightness", "brightness", null, "number", -.25, .25);
  field(advanced, "Contrast", "contrast", null, "number", .5, 1.7);
  field(advanced, "Saturation", "saturation", null, "number", 0, 2);
  field(advanced, "Sharpen", "sharpen", null, "number", 0, 1);
}
function readSettings(container) {
  return Object.fromEntries([...container.querySelectorAll("input,select")].map((item) => [
    item.name, item.type === "checkbox" ? item.checked :
      (item.type === "number" || ["resolution","fps"].includes(item.name)) ? (item.value === "" ? null : Number(item.value)) : item.value
  ]));
}
async function request(path, method = "GET", body) {
  const options = {method, headers: {"X-ClipForge": "1"}};
  if (body !== undefined) {
    options.headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(body);
  }
  const response = await fetch(path, options);
  const result = await response.json();
  if (!response.ok) throw new Error(result.error);
  return result;
}
function notice(text, error = false) {
  $("notice").textContent = text;
  $("notice").classList.toggle("error", error);
}
function formatSize(size) {
  if (size < 1024) return size + " B";
  const units = ["KB","MB","GB","TB"];
  let index = 0;
  size /= 1024;
  while (size >= 1024 && index < units.length - 1) { size /= 1024; index++; }
  return size.toFixed(size >= 10 ? 0 : 1) + " " + units[index];
}
function showStorage(s) {
  $("storage-used").textContent = formatSize(s.uploads + s.outputs + s.temp + (s.library || 0)) + " used";
  $("storage-details").textContent = "Sources " + formatSize(s.uploads) + " · Clips " + formatSize(s.outputs) + " · Temp " + formatSize(s.temp);
  $("space-free").textContent = formatSize(s.free) + " free on D:" + (s.free < 2 * 1024**3 ? " / Low disk space" : "");
}
function updateControls() {
  $("generate").disabled = state.submitting || Boolean(state.active);
  $("clean").disabled = Boolean(state.active) || state.submitting;
}
function selectFiles(files = []) {
  state.files = Array.from(files);
  $("file-label").textContent = state.files.length > 1 ? state.files.length + " videos selected" :
    state.files[0]?.name || "Drop videos here";
}
async function waitForJob(id) {
  while (true) {
    const status = await request(api);
    if (status.active !== id) {
      const job = status.projects.find((item) => item.id === id);
      if (job?.state !== "done") throw new Error(job?.error || "Processing stopped.");
      return;
    }
    await new Promise((resolve) => setTimeout(resolve, 1600));
  }
}
function upload(file, config) {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", "/api/upload");
    xhr.responseType = "json";
    xhr.setRequestHeader("X-ClipForge", "1");
    xhr.setRequestHeader("X-ClipForge-Filename", encodeURIComponent(file.name));
    xhr.setRequestHeader("X-ClipForge-Settings", encodeURIComponent(JSON.stringify(config)));
    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable) $("import-note").textContent = "Uploading " + Math.floor(100 * event.loaded/event.total) + "%";
    };
    xhr.onload = () => xhr.status === 202 ? resolve(xhr.response) : reject(new Error(xhr.response?.error || "Upload failed."));
    xhr.onerror = () => reject(new Error("The upload connection closed."));
    xhr.send(file);
  });
}
async function action(path, method, message) {
  try { await request(path, method); notice(message); await refresh(); }
  catch (error) { notice(error.message, true); }
}
async function copy(text, label) {
  try { await navigator.clipboard.writeText(text); notice(label + " copied."); }
  catch (error) { notice("Clipboard access failed. Select and copy the text directly.", true); }
}
async function openTrim(job, clip) {
  state.editPath = api + "/" + job.id + "/clips/" + clip.id + "/trim";
  state.editor = {job, clip, raw:false, relative:0, undo:[], redo:[]};
  $("editor-seek").max = clip.end - clip.start;
  $("editor-seek").value = 0;
  $("editor-time").textContent = "0.00 s";
  $("editor-video").src = state.editPath.replace(/trim$/, "media?v=" + clip.revision);
  $("editor-compare").textContent = "Show source";
  $("editor-compare").disabled = !job.source;
  $("editor-tracks").replaceChildren();
  for (const [name,enabled] of [["Video",true],["Original audio",job.has_audio],
       ["Music",clip.music],["Sound effects",clip.sfx && clip.sfx !== "none"],["Subtitles",clip.settings.captions]]) {
    const track = node("div",null,"editor-track");
    track.append(node("span",name),node("span",enabled ? "Active" : "None",enabled ? "track-present" : ""));
    $("editor-tracks").append(track);
  }
  const form = $("trim-form");
  const start = form.elements.namedItem("start");
  const end = form.elements.namedItem("end");
  start.value = clip.start;
  end.value = clip.end;
  start.max = end.max = job.duration;
  $("trim-info").textContent = "Source duration " + job.duration.toFixed(2) + " seconds";
  $("trim-error").textContent = "";
  configFields($("trim-settings"), {...defaults,...clip.settings}, true);
  $("trim-dialog").showModal();
  state.editor.current = editorSnapshot();
  updateEditorHistory();
  const status = $("transcript-status");
  const list = $("transcript-words");
  list.replaceChildren();
  state.corrections = {};
  status.textContent = "Loading words";
  const editPath = state.editPath;
  try {
    const transcript = await request(editPath.replace(/trim$/, "transcript"));
    if (state.editPath !== editPath) return;
    state.corrections = transcript.corrections;
    status.textContent = transcript.words.length ? "Edit individual words while keeping their timing." : "No words were detected in this clip.";
    for (const word of transcript.words) {
      const label = node("label", word.start.toFixed(2) + " s");
      const input = node("input");
      input.value = word.text.trim();
      input.maxLength = 99;
      input.addEventListener("change", () => { state.corrections[word.index] = " " + input.value.trim(); });
      label.append(input);
      list.append(label);
    }
  } catch (error) { status.textContent = error.message; }
}
function clipCard(job, clip) {
  const path = api + "/" + job.id + "/clips/" + clip.id;
  const card = node("article", null, "clip");
  const player = node("video");
  player.src = path + "/media?v=" + clip.revision;
  player.controls = true;
  player.preload = "metadata";
  player.playsInline = true;
  player.setAttribute("aria-label", clip.title);
  const body = node("div", null, "clip-body");
  body.append(node("h4", clip.title), node("small", clip.start + "–" + clip.end + " s · " + clip.settings.resolution + "p"),
    node("small", "Engagement estimate " + clip.score + "/100 · heuristic", "score"),
    node("p", clip.description));
  if (clip.director_choices?.length || Object.keys(clip.metrics || {}).length) {
    const explanation = node("details");
    explanation.append(node("summary", "Editing choices and score signals"));
    for (const choice of clip.director_choices || []) explanation.append(node("p", choice));
    for (const [key, value] of Object.entries(clip.metrics || {})) explanation.append(node("p", key.replaceAll("_", " ") + " " + value));
    body.append(explanation);
  }
  if (clip.export) body.append(node("small", clip.rendered_duration.toFixed(2) + " s / " +
    clip.export.width + " x " + clip.export.height + " / " + clip.export.fps + " FPS"));
  if (job.source_info) body.append(node("small", "Source " + job.source_info.width + " x " +
    job.source_info.height + " / " + job.source_info.fps + " FPS / " + formatSize(job.source_info.bytes) +
    (job.has_audio ? " / audio" : " / silent")));
  if (clip.mood) {
    body.append(node("small", "Estimated mood " + clip.mood),
      node("p", (clip.music ? clip.music.name + ". " : "") + clip.music_explanation));
    if (clip.music?.attribution) body.append(node("p", "Attribution " + clip.music.attribution));
    const ranked = (clip.music_recommendations || []).map((id) => state.tracks.find((track) => track.id === id)?.name).filter(Boolean);
    if (ranked.length) body.append(node("small", "Recommended tracks " + ranked.join(", ")));
  }
  if (clip.hashtags) body.append(node("p", clip.hashtags));
  const copies = node("div", null, "copy-row");
  copies.append(button("Copy title", () => copy(clip.title, "Title")),
    button("Copy description", () => copy(clip.description, "Description")));
  if (clip.hashtags) copies.append(button("Copy hashtags", () => copy(clip.hashtags, "Hashtags")));
  const actions = node("div", null, "clip-actions");
  const download = node("a", "Download MP4", "button");
  download.href = path + "/download";
  download.download = "";
  const trim = button("Edit", () => openTrim(job, clip));
  trim.disabled = !job.source;
  const remove = button("Delete clip", () => {
    if (confirm("Delete this exported clip?")) action(path, "DELETE", "Clip deleted.");
  });
  const regenerate = button("Regenerate",async () => {
    try {
      await request(path + "/trim","POST",{start:clip.start,end:clip.end});
      await refresh();
    } catch (error) { notice(error.message,true); }
  });
  regenerate.disabled = !job.source;
  actions.append(download, trim, regenerate, remove, button("Thumbnail",() => openThumbnail(path,clip)));
  if (clip.platform_copy) {
    const words = node("details");
    words.append(node("summary","Publishing copy"));
    if (clip.hook) words.append(node("p","Opening hook " + clip.hook));
    for (const title of clip.titles || []) words.append(node("p",title));
    for (const [platform, options] of Object.entries(clip.platform_copy)) {
      words.append(button("Copy " + platform + " caption", () => copy(options.caption,platform + " caption")));
    }
    body.append(words);
  }
  for (const format of ["srt","ass","vtt"]) {
    const link = node("a", format.toUpperCase(), "button");
    link.href = path + "/" + format;
    link.download = "";
    actions.append(link);
  }
  body.append(copies, actions);
  card.append(player, body);
  return {card, trim, regenerate, remove, revision: clip.revision};
}
function updateProject(job, busy) {
  let view = state.cards.get(job.id);
  const path = api + "/" + job.id;
  if (!view) {
    const project = node("article", null, "project");
    const head = node("div", null, "project-head");
    const label = node("div");
    const status = node("p", null, "project-info");
    label.append(node("h3", job.name), status);
    const buttons = node("div", null, "project-actions");
    const cancel = button("Cancel", () => action(path + "/cancel", "POST", "Cancelling project."));
    const removeSource = button("Delete source", () => {
      if (confirm("Delete the imported video? Existing clips will remain available.")) action(path + "/source", "DELETE", "Source deleted.");
    });
    const remove = button("Delete project", () => {
      if (confirm("Delete this project, the source video, and its clips?")) action(path, "DELETE", "Project deleted.");
    });
    buttons.append(cancel, removeSource, remove);
    head.append(label, buttons);
    const progress = node("progress");
    progress.max = 100;
    progress.setAttribute("aria-label", "Processing progress");
    const error = node("p", null, "error");
    const grid = node("div", null, "clip-grid");
    project.append(head, progress, error, grid);
    view = {project, label: label.firstElementChild, status, cancel, removeSource, remove, progress, error, grid, clips:new Map()};
    state.cards.set(job.id, view);
  }
  view.label.textContent = job.name;
  const active = busy === job.id;
  view.cancel.hidden = !active || ["done","failed","cancelled"].includes(job.state);
  view.cancel.disabled = job.state === "cancelling";
  view.removeSource.hidden = !job.source;
  view.removeSource.disabled = view.remove.disabled = active;
  view.progress.hidden = !active;
  view.progress.value = job.progress;
  let label = job.stage + (active && job.progress ? " · " + job.progress + "%" : "");
  if (active && job.started) label += " / " + Math.max(0,Math.round(Date.now()/1000-job.started)) + " s elapsed";
  if (active && Number.isFinite(job.eta)) label += " / about " + job.eta + " s remaining";
  if (!active && job.clips.length) label += " · " + job.clips.length + (job.clips.length === 1 ? " clip" : " clips");
  label += " · " + new Date(job.created*1000).toLocaleDateString();
  view.status.textContent = label;
  view.error.textContent = job.error || "";
  view.error.hidden = !job.error;
  if (!view.manage) {
    view.manage = node("div",null,"clip-actions");
    const jsonAction = async (name,body) => {
      try {
        await request(api + "/" + job.id + "/" + name,"POST",body);
        await refresh();
      } catch (error) { notice(error.message,true); }
    };
    const rename = button("Rename project",() => {
      const name = prompt("Project name",view.job.name);
      if (name?.trim()) jsonAction("rename",{name});
    });
    const duplicate = button("Duplicate project",() => jsonAction("duplicate",{}));
    const batch = node("a","Download ZIP","button");
    batch.href = api + "/" + job.id + "/batch";
    batch.download = "";
    view.batch = batch;
    view.manage.append(rename,duplicate,batch);
    view.grid.before(view.manage);
  }
  view.job = job;
  view.manage.hidden = active;
  view.batch.hidden = !job.clips.length;
  view.grid.hidden = !job.clips.length;
  const known = new Set(job.clips.map((clip) => clip.id));
  for (const [id, current] of view.clips) {
    if (!known.has(id)) { current.card.remove(); view.clips.delete(id); }
  }
  for (const clip of job.clips) {
    let current = view.clips.get(clip.id);
    if (!current || current.revision !== clip.revision) {
      const updated = clipCard(job, clip);
      if (current) current.card.replaceWith(updated.card);
      else view.grid.append(updated.card);
      current = updated;
      view.clips.set(clip.id, current);
    }
    current.trim.disabled = current.regenerate.disabled = Boolean(busy) || !job.source;
    current.remove.disabled = active;
  }
  return view.project;
}
let refreshing = false;
async function refresh() {
  if (refreshing) return;
  refreshing = true;
  try {
    const data = await request(api);
    state.active = data.active;
    $("connection").textContent = data.active ? "Processing" : "Ready";
    $("project-count").textContent = data.projects.length;
    $("metric-projects").textContent = data.projects.length;
    $("metric-clips").textContent = data.projects.reduce((count,job) => count + job.clips.length,0);
    $("metric-processing").textContent = data.projects.find((job) => job.id === data.active)?.stage || "Idle";
    const list = $("project-list");
    const known = new Set(data.projects.map((job) => job.id));
    for (const [id, current] of state.cards) {
      if (!known.has(id)) { current.project.remove(); state.cards.delete(id); }
    }
    const empty = list.querySelector(".empty");
    if (!data.projects.length && !empty) list.append(node("div", "No projects yet. Import a video to create your first clips.", "empty"));
    if (data.projects.length && empty) empty.remove();
    for (const [index, job] of data.projects.entries()) {
      const project = updateProject(job, data.active);
      if (list.children[index] !== project) list.insertBefore(project, list.children[index] || null);
    }
    showStorage(data.storage);
  } catch (error) {
    $("connection").textContent = "Offline";
  } finally {
    refreshing = false;
    updateControls();
  }
}
configFields($("import-settings"), defaults);
for (const tab of document.querySelectorAll("[data-source]")) {
  tab.addEventListener("click", () => {
    state.source = tab.dataset.source;
    for (const item of document.querySelectorAll("[data-source]")) item.setAttribute("aria-pressed", String(item === tab));
    $("local-input").hidden = state.source !== "local";
    $("youtube-input").hidden = state.source !== "youtube";
    $("youtube-url").required = $("authorization").required = state.source === "youtube";
  });
}
for (const link of document.querySelectorAll("nav a")) {
  link.addEventListener("click", () => {
    for (const item of document.querySelectorAll("nav a")) item.removeAttribute("aria-current");
    link.setAttribute("aria-current", "page");
  });
}
$("video-file").addEventListener("change", (event) => selectFiles(event.target.files));
const drop = $("drop");
drop.addEventListener("dragover", (event) => { event.preventDefault(); drop.classList.add("drag"); });
drop.addEventListener("dragleave", () => drop.classList.remove("drag"));
drop.addEventListener("drop", (event) => {
  event.preventDefault();
  drop.classList.remove("drag");
  selectFiles(event.dataTransfer.files);
});
$("import-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  if (state.active || state.submitting) return;
  if (state.source === "local" && !state.files.length) { notice("Choose a local video first.", true); return; }
  state.submitting = true;
  updateControls();
  notice("");
  try {
    const settings = readSettings($("import-settings"));
    if (state.source === "local") {
      while (state.files.length) {
        const job = await upload(state.files[0], settings);
        selectFiles(state.files.slice(1));
        if (state.files.length) await waitForJob(job.id);
      }
      $("video-file").value = "";
      selectFiles();
    } else {
      await request("/api/youtube", "POST", {url:$("youtube-url").value.trim(), authorized:$("authorization").checked, settings});
      $("youtube-url").value = "";
      $("authorization").checked = false;
    }
    notice("Video submitted.");
  } catch (error) {
    notice(error.message, true);
  } finally {
    state.submitting = false;
    $("import-note").textContent = "One video at a time · MP4 export";
    await refresh();
    updateControls();
  }
});
$("clean").addEventListener("click", () => action("/api/clean", "POST", "Temporary files cleared."));
for (const id of ["close-trim", "cancel-trim"]) $(id).addEventListener("click", () => $("trim-dialog").close());
$("trim-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const submit = form.querySelector('button[type="submit"]');
  submit.disabled = true;
  try {
    await request(state.editPath, "POST", {start:Number(form.elements.namedItem("start").value),
      end:Number(form.elements.namedItem("end").value), corrections:state.corrections, settings:readSettings($("trim-settings"))});
    $("trim-dialog").close();
    notice("Rendering edit.");
    await refresh();
  } catch (error) { $("trim-error").textContent = error.message; }
  finally { submit.disabled = false; }
});
refresh();
setInterval(refresh, 1800);

function showTracks() {
  const query = $("music-filter").value.toLowerCase();
  const list = $("music-tracks");
  list.replaceChildren();
  for (const track of state.tracks) {
    if (![track.name,track.artist,track.genre,track.mood,track.license].join(" ").toLowerCase().includes(query)) continue;
    const panel = node("article", null, "panel preferences");
    const audio = node("audio");
    audio.controls = true;
    audio.preload = "none";
    audio.src = "/api/music/" + track.id + "/media";
    audio.setAttribute("aria-label", track.name);
    panel.append(node("h3", track.name), node("p", [track.artist,track.genre,track.mood,track.bpm ? track.bpm + " BPM" : "", Math.round(track.duration) + " s"].filter(Boolean).join(" / ")),
      node("p", [track.license,track.source,track.attribution].filter(Boolean).join(" / ")),
      node("p", (track.permitted && track.commercial ? "Commercial video use declared. " : "Excluded from commercial video matching. ") +
        (track.unrestricted ? "No platform restrictions declared." : track.platforms.join(", ") || "No authorized platform selected.")), audio);
    list.append(panel);
  }
  if (!list.childElementCount) list.append(node("p", "No matching tracks."));
}
async function loadTracks() {
  const library = await request("/api/music");
  state.tracks = library.tracks;
  const form = $("music-form");
  const mood = form.elements.namedItem("mood");
  for (const value of library.moods) {
    if (mood.querySelector('option[value="' + value + '"]')) continue;
    mood.add(new Option(value, value));
  }
  const select = $("import-settings").querySelector('select[name="music"]');
  if (select) {
    const choice = select.value;
    select.replaceChildren(new Option("Auto match","auto"),new Option("No added music","none"));
    for (const track of state.tracks.filter((item) => item.permitted && item.commercial)) select.add(new Option(track.name,track.id));
    select.value = [...select.options].some((item) => item.value === choice) ? choice : "auto";
  }
  showTracks();
}
$("music-filter").addEventListener("input", showTracks);
$("music-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const formData = new FormData(form);
  const {file, ...details} = Object.fromEntries(formData);
  for (const key of ["permitted","commercial","unrestricted"]) details[key] = formData.has(key);
  details.platforms = formData.getAll("platforms");
  const submit = form.querySelector("button");
  submit.disabled = true;
  try {
    const response = await fetch("/api/music", {method:"POST", headers: {
      "X-ClipForge":"1", "X-ClipForge-Filename":encodeURIComponent(file.name), "X-ClipForge-Track":encodeURIComponent(JSON.stringify(details))
    }, body:file});
    const result = await response.json();
    if (!response.ok) throw new Error(result.error);
    form.reset();
    await loadTracks();
    $("music-status").textContent = "Track added.";
  } catch (error) {
    $("music-status").textContent = error.message;
  } finally {
    submit.disabled = false;
  }
});
loadTracks().catch((error) => { $("music-status").textContent = error.message; });

request("/api/sfx").then(({effects}) => {
  for (const effect of effects) {
    const card = node("article", null, "panel preferences");
    const audio = node("audio");
    audio.controls = true;
    audio.preload = "none";
    audio.src = "/api/sfx/" + effect.name;
    audio.setAttribute("aria-label", effect.name);
    card.append(node("h3", effect.name.replace("-", " ")), audio);
    $("sfx-tracks").append(card);
  }
}).catch((error) => { $("sfx-tracks").textContent = error.message; });

let presetLibrary;
async function loadPresets() {
  presetLibrary = await request("/api/presets");
  for (const [id, presets] of [["preset-choice",presetLibrary.presets],["caption-choice",presetLibrary.caption_presets]]) {
    const choice = $(id);
    choice.replaceChildren();
    for (const name of Object.keys(presets)) choice.add(new Option(name,name));
  }
}
function applyPreset(values) {
  const fields = $("import-settings");
  configFields(fields,{...defaults,...readSettings(fields),...values});
  $("preset-status").textContent = "Preset applied to import settings.";
  $("import-form").scrollIntoView();
}
$("apply-preset").addEventListener("click", () => {
  const entry = presetLibrary?.presets[$("preset-choice").value];
  if (entry) applyPreset(entry.settings);
});
$("apply-caption").addEventListener("click", () => {
  const entry = presetLibrary?.caption_presets[$("caption-choice").value];
  if (entry) applyPreset(entry);
});
$("preset-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  try {
    const name = new FormData(event.currentTarget).get("name");
    await request("/api/presets","POST",{name,settings:readSettings($("import-settings"))});
    await loadPresets();
    $("preset-status").textContent = "Saved " + name + ".";
  } catch (error) { $("preset-status").textContent = error.message; }
});
loadPresets().catch((error) => { $("preset-status").textContent = error.message; });

function editorSnapshot() {
  const form = $("trim-form");
  return {start:form.elements.namedItem("start").value, end:form.elements.namedItem("end").value,
    settings:readSettings($("trim-settings"))};
}
function updateEditorHistory() {
  $("editor-undo").disabled = !state.editor?.undo.length;
  $("editor-redo").disabled = !state.editor?.redo.length;
}
function moveEditorHistory(from, to) {
  const editor = state.editor;
  const previous = editor[from].pop();
  if (!previous) return;
  editor[to].push(editor.current);
  $("trim-form").elements.namedItem("start").value = previous.start;
  $("trim-form").elements.namedItem("end").value = previous.end;
  configFields($("trim-settings"),previous.settings,true);
  editor.current = previous;
  updateEditorHistory();
}
$("trim-form").addEventListener("change",(event) => {
  const editor = state.editor;
  if (!editor || !event.target.closest(".settings")) return;
  editor.undo.push(editor.current);
  editor.redo = [];
  editor.current = editorSnapshot();
  updateEditorHistory();
});
$("editor-undo").addEventListener("click",() => moveEditorHistory("undo","redo"));
$("editor-redo").addEventListener("click",() => moveEditorHistory("redo","undo"));
const editorVideo = $("editor-video");
function seekEditor() {
  const editor = state.editor;
  if (editorVideo.readyState && editor) editorVideo.currentTime = editor.raw ? editor.clip.start+editor.relative : editor.relative/(editor.clip.settings.speed || 1);
}
editorVideo.addEventListener("loadedmetadata",seekEditor);
editorVideo.addEventListener("timeupdate",() => {
  const editor = state.editor;
  if (!editor || !editorVideo.readyState) return;
  const elapsed = editor.raw ? editorVideo.currentTime-editor.clip.start : editorVideo.currentTime*(editor.clip.settings.speed || 1);
  const length = editor.clip.end-editor.clip.start;
  editor.relative = Math.max(0,Math.min(length,elapsed));
  if (editor.raw && elapsed > length) editorVideo.pause();
  $("editor-seek").value = editor.relative;
  $("editor-time").textContent = editor.relative.toFixed(2) + " s";
});
$("editor-seek").addEventListener("input",(event) => {
  state.editor.relative = Number(event.currentTarget.value);
  seekEditor();
});
$("editor-compare").addEventListener("click",() => {
  const editor = state.editor;
  editor.raw = !editor.raw;
  $("editor-compare").textContent = editor.raw ? "Show rendered clip" : "Show source";
  editorVideo.src = editor.raw ? api + "/" + editor.job.id + "/source" : state.editPath.replace(/trim$/, "media?v=" + editor.clip.revision);
});
$("editor-split").addEventListener("click",async () => {
  const editor = state.editor;
  try {
    await request(state.editPath.replace(/trim$/, "split"),"POST",{at:editor.clip.start+editor.relative});
    $("trim-dialog").close();
    notice("Rendering two new clips from the split point.");
    await refresh();
  } catch (error) { $("trim-error").textContent = error.message; }
});
$("trim-dialog").addEventListener("close",() => { editorVideo.pause(); });

async function openThumbnail(path, clip) {
  const form = $("thumbnail-form");
  const status = $("thumbnail-status");
  state.thumbnail = path;
  status.textContent = "Finding candidate frames.";
  form.hidden = true;
  $("thumbnail-studio").scrollIntoView();
  try {
    const {options,duration} = await request(path + "/thumbnail-options");
    if (state.thumbnail !== path) return;
    const suggestions = $("thumbnail-suggestions");
    suggestions.replaceChildren();
    for (const option of options) {
      suggestions.add(new Option(option.time.toFixed(2) + " s / rank " + option.score + "/100",option.time));
    }
    form.elements.namedItem("time").max = Math.max(0,duration-.001);
    form.elements.namedItem("time").value = options[0]?.time || 0;
    form.elements.namedItem("text").value = clip.thumbnail_text || "";
    $("thumbnail-image").hidden = $("thumbnail-download").hidden = true;
    form.hidden = false;
    status.textContent = clip.title;
  } catch (error) { status.textContent = error.message; }
}
$("thumbnail-suggestions").addEventListener("change",(event) => {
  $("thumbnail-form").elements.namedItem("time").value = event.target.value;
});
$("thumbnail-form").addEventListener("submit",async (event) => {
  event.preventDefault();
  const data = Object.fromEntries(new FormData(event.currentTarget));
  data.time = Number(data.time);
  data.outline = Number(data.outline);
  const path = state.thumbnail + "/thumbnail-" + data.format;
  const status = $("thumbnail-status");
  const submit = event.currentTarget.querySelector("button");
  submit.disabled = true;
  try {
    await request(path,"POST",data);
    const url = path + "?v=" + Date.now();
    $("thumbnail-image").src = url;
    $("thumbnail-image").hidden = false;
    $("thumbnail-download").href = url;
    $("thumbnail-download").download = "clipforge-thumbnail." + data.format;
    $("thumbnail-download").hidden = false;
    status.textContent = "Thumbnail ready.";
  } catch (error) { status.textContent = error.message; }
  finally { submit.disabled = false; }
});

$("starter-music").addEventListener("click",async (event) => {
  const button = event.currentTarget;
  button.disabled = true;
  try {
    const result = await request("/api/music/starter","POST");
    await loadTracks();
    $("music-status").textContent = result.added ? result.added + " starter loops added." : "Starter loops are already installed.";
  } catch (error) { $("music-status").textContent = error.message; }
  finally { button.disabled = false; }
});
