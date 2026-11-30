// HeyArro Web: screen source, asking, status pill and the spoken, marked answer.

import { Overlay } from "/marks.js";
import { MicRecorder, speak, stopSpeaking } from "/speech.js";

const $ = (id) => document.getElementById(id);
const el = {
  pill: $("pill"), pillText: $("pill-text"), modeChip: $("mode-chip"), banner: $("banner"),
  stage: $("stage"), screen: $("screen"), live: $("live"), overlay: $("overlay"), dropHint: $("drop-hint"),
  fileInput: $("file-input"), sourceNote: $("source-note"),
  form: $("ask-form"), question: $("question"), askBtn: $("ask-btn"), mic: $("mic"),
  answer: $("answer"), answerEmpty: $("answer-empty"), transcript: $("transcript"),
  tagLanguage: $("tag-language"), tagCategory: $("tag-category"), tagMode: $("tag-mode"),
  warning: $("warning"), steps: $("steps"), stages: $("stages"),
  replay: $("replay"), stop: $("stop"), speakToggle: $("speak-toggle"),
};

const MARK_NAMES = {
  point: "pointer", circle: "circle", rectangle: "outline", highlight: "highlight",
  underline: "underline", arrow: "arrow", cursor_click: "click", check: "tick",
  cross: "cross", callout: "label", spotlight: "spotlight", write: "handwritten note",
};
const LANGUAGE_NAMES = { english: "English", hinglish: "Hinglish", hindi: "Hindi" };

const state = {
  source: "sample",      // sample | share | upload
  uploadFile: null,
  shareStream: null,
  busy: false,
  answer: null,
  run: 0,                // bumps to cancel a presentation in progress
};

const overlay = new Overlay(el.overlay, el.stage);
const mic = new MicRecorder();

// --- status pill ------------------------------------------------------------------

let pillTimers = [];
function setPill(text, kind = "busy") {
  el.pill.dataset.state = kind;
  el.pillText.textContent = text;
}
function clearPillTimers() {
  pillTimers.forEach(clearTimeout);
  pillTimers = [];
}
// The server answers in one request, so the pill steps through the stages on a timer
// while it waits; the real per-stage timings are listed under the answer afterwards.
function progressPill(hasAudio) {
  clearPillTimers();
  const plan = hasAudio
    ? [["Transcribing…", 0], ["Reading screen…", 1500], ["Planning…", 3200]]
    : [["Reading screen…", 0], ["Planning…", 1400]];
  for (const [text, at] of plan) pillTimers.push(setTimeout(() => setPill(text), at));
}
function showError(message) {
  clearPillTimers();
  setPill(message || "Something went wrong. Please try again.", "error");
}

// --- status / key banner -------------------------------------------------------------

async function loadStatus() {
  try {
    const res = await fetch("/api/status");
    const status = await res.json();
    el.banner.hidden = Boolean(status.gemini_key_set);
    el.modeChip.dataset.mode = status.mode;
    el.modeChip.textContent = status.gemini_key_set ? `Gemini · ${status.model}` : "Mock mode";
  } catch {
    el.modeChip.textContent = "Offline";
    showError("Can't reach the HeyArro server. Is the container running?");
  }
}

// --- screen sources -------------------------------------------------------------------

function selectSource(source) {
  for (const btn of document.querySelectorAll(".source-btn")) {
    btn.setAttribute("aria-pressed", String(btn.dataset.source === source));
  }
  state.source = source;
}

function showImage(src, note) {
  el.live.hidden = true;
  el.screen.hidden = false;
  el.screen.src = src;
  el.sourceNote.textContent = note;
  overlay.clear();
}

function useSample() {
  stopShare();
  selectSource("sample");
  showImage("/api/sample.png", "Built-in mixer screenshot");
}

function useFile(file) {
  if (!file) return;
  if (!/^image\/(png|jpeg|webp)$/.test(file.type)) {
    showError("Pick a PNG or JPG screenshot.");
    return;
  }
  stopShare();
  state.uploadFile = file;
  selectSource("upload");
  showImage(URL.createObjectURL(file), file.name);
  setPill("Ready", "idle");
}

async function startShare() {
  if (!navigator.mediaDevices || !navigator.mediaDevices.getDisplayMedia) {
    showError("This browser cannot share the screen. Upload a screenshot instead.");
    return;
  }
  try {
    const stream = await navigator.mediaDevices.getDisplayMedia({ video: { frameRate: 5 }, audio: false });
    stopShare();
    state.shareStream = stream;
    stream.getVideoTracks()[0].addEventListener("ended", () => state.source === "share" && useSample());
    el.live.srcObject = stream;
    await el.live.play();
    selectSource("share");
    showLive();
    setPill("Ready", "idle");
  } catch (err) {
    if (err && err.name === "NotAllowedError") setPill("Screen sharing was cancelled", "idle");
    else showError("Screen sharing failed. Upload a screenshot instead.");
  }
}

function showLive() {
  el.screen.hidden = true;
  el.live.hidden = false;
  el.sourceNote.textContent = "Live: one frame is captured when you ask";
  overlay.clear();
  overlay.layout(el.live);
}

function stopShare() {
  if (state.shareStream) state.shareStream.getTracks().forEach((t) => t.stop());
  state.shareStream = null;
  el.live.srcObject = null;
}

// Grab exactly one frame of the shared screen, show it frozen, and return it as PNG.
async function grabFrame() {
  const video = el.live;
  if (!video.videoWidth) throw new Error("The shared screen is not ready yet. Try again in a second.");
  const canvas = document.createElement("canvas");
  canvas.width = video.videoWidth;
  canvas.height = video.videoHeight;
  canvas.getContext("2d").drawImage(video, 0, 0);
  const blob = await new Promise((resolve) => canvas.toBlob(resolve, "image/png"));
  el.screen.src = URL.createObjectURL(blob);
  el.screen.hidden = false;
  el.live.hidden = true;
  el.sourceNote.textContent = "Frame captured · click Share screen to go live again";
  return blob;
}

// --- asking ---------------------------------------------------------------------------

async function screenshotField(form) {
  if (state.source === "upload" && state.uploadFile) form.append("screenshot", state.uploadFile, state.uploadFile.name);
  else if (state.source === "share" && state.shareStream) form.append("screenshot", await grabFrame(), "screen.png");
  else form.append("screenshot", "sample");
}

async function ask({ text = "", audio = null } = {}) {
  if (state.busy) return;
  text = text.trim();
  if (!text && !audio) {
    showError("Type a question, or hold the mic button and speak.");
    return;
  }
  stopPresentation();
  setBusy(true);
  try {
    const form = new FormData();
    if (text) form.append("text", text);
    if (audio) form.append("audio", audio, "question" + (audio.type.includes("ogg") ? ".ogg" : audio.type.includes("mp4") ? ".mp4" : ".webm"));
    await screenshotField(form);
    progressPill(Boolean(audio));

    let res, body;
    try {
      res = await fetch("/api/ask", { method: "POST", body: form });
      body = await res.json();
    } catch {
      throw new Error("The server didn't answer. Is the HeyArro container still running?");
    }
    clearPillTimers();
    if (!res.ok || !body || !body.ok) {
      const err = body && body.error;
      throw new Error(err ? err.message : `The server returned an error (${res.status}).`);
    }
    renderAnswer(body);
    await present(body);
  } catch (err) {
    showError(err.message);
  } finally {
    setBusy(false);
  }
}

function setBusy(busy) {
  state.busy = busy;
  el.askBtn.disabled = busy;
  el.mic.disabled = busy;
}

// --- the answer -----------------------------------------------------------------------

function renderAnswer(answer) {
  state.answer = answer;
  el.answerEmpty.hidden = true;
  el.answer.hidden = false;
  el.transcript.textContent = answer.transcript || "(nothing heard)";
  el.tagLanguage.textContent = LANGUAGE_NAMES[answer.language] || answer.language;
  el.tagCategory.textContent = answer.category;
  el.tagMode.textContent = answer.mode === "mock" ? "mock answer" : "Gemini";
  el.warning.hidden = !answer.warning;
  el.warning.textContent = answer.warning || "";

  el.steps.replaceChildren(
    ...answer.steps.map((step, i) => {
      const li = document.createElement("li");
      li.dataset.index = i;
      const no = document.createElement("span");
      no.className = "step-no";
      no.textContent = i + 1;
      const body = document.createElement("div");
      const p = document.createElement("p");
      p.className = "step-text";
      p.textContent = step.sentence;
      body.append(p);
      if (step.mark) {
        const tag = document.createElement("span");
        tag.className = "step-mark";
        tag.textContent = `Mark: ${MARK_NAMES[step.mark] || step.mark}`;
        body.append(tag);
      }
      li.append(no, body);
      li.addEventListener("click", () => presentStep(i));
      return li;
    })
  );

  el.stages.replaceChildren(
    ...(answer.stages || []).map((s) => {
      const li = document.createElement("li");
      li.className = s.mode === "skipped" ? "skip" : s.ok ? "" : "bad";
      li.innerHTML = '<span class="stage-name"></span><span class="stage-note"></span><span class="stage-ms"></span>';
      li.children[0].textContent = s.name;
      li.children[1].textContent = [s.mode, s.note].filter(Boolean).join(" · ");
      li.children[2].textContent = s.mode === "skipped" ? "–" : `${s.ms} ms`;
      return li;
    })
  );
}

function markActive(index) {
  for (const li of el.steps.children) li.classList.toggle("active", Number(li.dataset.index) === index);
}

async function present(answer, from = 0, only = false) {
  const run = ++state.run;
  overlay.setScreen(answer.screen.width, answer.screen.height);
  overlay.layout(el.screen.hidden ? el.live : el.screen);
  const last = only ? from + 1 : answer.steps.length;
  for (let i = from; i < last; i++) {
    if (run !== state.run) return;
    const step = answer.steps[i];
    markActive(i);
    setPill("Speaking…", "speaking");
    overlay.show(step);
    await speak(step.sentence, answer.voice, el.speakToggle.checked);
    if (run !== state.run) return;
    await new Promise((r) => setTimeout(r, 250));
  }
  if (run !== state.run) return;
  setPill("Ready", "idle");
  // Leave the last mark up for a moment, then clear the screen like the original overlay.
  setTimeout(() => {
    if (run === state.run) {
      overlay.clear();
      markActive(-1);
    }
  }, 2500);
}

function presentStep(index) {
  if (!state.answer || state.busy) return;
  stopSpeaking();
  present(state.answer, index, true);
}

function stopPresentation() {
  state.run++;
  stopSpeaking();
  overlay.clear();
  markActive(-1);
}

// --- hold to talk ------------------------------------------------------------------

let holding = false;
async function startTalking() {
  if (state.busy || holding) return;
  holding = true;
  stopPresentation();
  try {
    await mic.start();
    if (!holding) {               // released before the mic opened
      await mic.stop();
      setPill("Ready", "idle");
      return;
    }
    el.mic.classList.add("recording");
    setPill("Listening…", "listening");
  } catch (err) {
    holding = false;
    showError(err.message);
  }
}

async function stopTalking() {
  if (!holding) return;
  holding = false;
  el.mic.classList.remove("recording");
  const { blob, ms } = await mic.stop();
  if (!blob) return;
  if (ms < 400 || blob.size < 1000) {
    setPill("Hold the button while you speak", "idle");
    return;
  }
  ask({ audio: blob });
}

// --- wiring ---------------------------------------------------------------------------

for (const btn of document.querySelectorAll(".source-btn")) {
  btn.addEventListener("click", () => {
    if (btn.dataset.source === "sample") useSample();
    else if (btn.dataset.source === "share") startShare();
    else el.fileInput.click();
  });
}
el.fileInput.addEventListener("change", () => useFile(el.fileInput.files[0]));

el.stage.addEventListener("dragover", (e) => {
  e.preventDefault();
  el.stage.classList.add("dragging");
  el.dropHint.hidden = false;
});
el.stage.addEventListener("dragleave", () => {
  el.stage.classList.remove("dragging");
  el.dropHint.hidden = true;
});
el.stage.addEventListener("drop", (e) => {
  e.preventDefault();
  el.stage.classList.remove("dragging");
  el.dropHint.hidden = true;
  useFile(e.dataTransfer.files[0]);
});
window.addEventListener("paste", (e) => {
  const item = [...(e.clipboardData?.items || [])].find((i) => i.type.startsWith("image/"));
  if (item) useFile(item.getAsFile());
});

el.form.addEventListener("submit", (e) => {
  e.preventDefault();
  ask({ text: el.question.value });
});
for (const chip of document.querySelectorAll(".example")) {
  chip.addEventListener("click", () => {
    el.question.value = chip.textContent;
    if (state.source !== "sample") useSample();
    ask({ text: chip.textContent });
  });
}

el.mic.addEventListener("pointerdown", (e) => {
  e.preventDefault();
  el.mic.setPointerCapture(e.pointerId);
  startTalking();
});
el.mic.addEventListener("pointerup", stopTalking);
el.mic.addEventListener("pointercancel", stopTalking);
el.mic.addEventListener("contextmenu", (e) => e.preventDefault());

const typing = (target) => target && (target.tagName === "INPUT" || target.tagName === "TEXTAREA" || target.isContentEditable);
window.addEventListener("keydown", (e) => {
  if (e.code === "Space" && !e.repeat && !typing(e.target) && !e.target.closest?.("button")) {
    e.preventDefault();
    startTalking();
  }
  if (e.key === "Escape") {
    stopPresentation();
    setPill("Ready", "idle");
  }
});
window.addEventListener("keyup", (e) => {
  if (e.code === "Space" && !typing(e.target)) stopTalking();
});

el.replay.addEventListener("click", () => state.answer && !state.busy && present(state.answer));
el.stop.addEventListener("click", () => {
  stopPresentation();
  setPill("Ready", "idle");
});
el.screen.addEventListener("load", () => overlay.layout(el.screen));
el.live.addEventListener("loadedmetadata", () => overlay.layout(el.live));

// Never leave the user with a blank screen or a silent failure.
window.addEventListener("error", () => showError("Something went wrong in the page. Please reload."));
window.addEventListener("unhandledrejection", (e) => showError(e.reason?.message || "Something went wrong."));

loadStatus();
