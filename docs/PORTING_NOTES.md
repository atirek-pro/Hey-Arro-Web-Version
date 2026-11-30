# Porting notes: HeyArro v0.1 (Windows tray app) → HeyArro Web

These notes were written after reading the original project (`../HeyArro`) and before any
code in this repo. They record what each pipeline stage does, what can be ported as-is,
what has to be replaced for a browser + container setting, and the design decisions.

Files read: `README.md`, `app/config.py`, `app/transcription/whisper_provider.py`,
`app/refinement/{unstructured_provider,gemini_selector,manifest,provider}.py`,
`app/planner/{gemini_planner,prompts,manifest,provider}.py`,
`app/grounding/gemini_grounder.py`,
`app/final_response/{gemini_composer,prompts,marks,placement,writing}.py`.

## The original data flow in one paragraph

A hotkey starts `sounddevice` recording; on release `mss` grabs a monitor. Whisper
transcribes the WAV while `unstructured` segments the screenshot into a folder on disk.
Every later stage **reads the previous stage's JSON file and writes its own** in that folder:
`ss_segment_manifest.json` → `relevant_ss_manifest.json` → `response_plan.json` →
`plan_pointers.json` → `final_response.json`. Qt workers run each stage off the UI thread
and a presenter speaks each sentence (Kokoro / pyttsx3) while a transparent Qt overlay
paints its mark.

The web port keeps the **same stage order, the same prompts and the same JSON shapes**, but
passes those documents **in memory** between stages (no folder on disk), because the
privacy rule says screenshots and audio must not outlive the request.

---

## Stage 1: Transcribe (`app/transcription/whisper_provider.py`)

**Reasoning.** The provider is already Qt-free. It validates a WAV with `wave`, lazily
loads `faster_whisper.WhisperModel` under a lock, serialises inference with a second
lock, joins segment texts, and turns the mean `avg_logprob` into a confidence. It does
*not* look at `no_speech_prob`, which the web spec needs for the "please repeat" rule.
The browser records `audio/webm;codecs=opus` (Chrome) or `audio/ogg` (Firefox), not WAV,
so a conversion step is required first.

- **Input:** a 16 kHz mono WAV path. **Output:** `TranscriptionResult(text, duration, language, confidence)`.
- **JSON files:** none.
- **Portable:** the lazy double-checked model load, the inference lock, the
  logprob → confidence maths, the `TranscriptionError` contract.
- **Replace / add:** `audio/recorder.py` (`sounddevice`) → browser `MediaRecorder`;
  new `server/audio.py` runs `ffmpeg` to convert webm/ogg → 16 kHz mono WAV in a temp dir;
  add `no_speech_prob` / `avg_logprob` tracking and a low-confidence flag;
  `WHISPER_LANGUAGE` is **never** pinned (auto-detect, as the spec requires).

## Stage 2: Segment (`app/refinement/unstructured_provider.py`, `manifest.py`)

**Reasoning.** `unstructured[image]` with `hi_res` pulls in detectron/onnx layout models,
torch-sized dependencies and a first-use model download. That breaks both the image-size
budget and the fast-startup rule. Its only output that later stages consume is the list of
segments `{id, kind, text, box{left,top,width,height}}` plus a crop per segment. Tesseract's
`image_to_data` already returns word boxes with `block_num / par_num / line_num`, so
grouping words by `(block, par, line)` gives line segments and grouping by `block` gives
block segments: the same manifest shape at a fraction of the cost.

- **Input:** screenshot PNG bytes. **Output:** `ss_segment_manifest.json`
  (`screenshot, strategy, segment_count, segments[{id, kind, text, box, file}]`) and `segments/*.png`.
- **Portable:** the manifest entry format (`segment_entry`), the min-pixel noise filter,
  the 1-based ids.
- **Replace:** `unstructured.partition_image` → `pytesseract.image_to_data` (new
  `server/stages/segment.py`); crops are produced in memory only when Gemini needs them,
  not written to disk; the annotated debug PNG is dropped (the browser canvas shows boxes).
  `kind` becomes `"line"` or `"block"`.

## Stage 3: Select + categorise (`app/refinement/gemini_selector.py`)

**Reasoning.** One Gemini call with the screenshot, the question and the compact manifest,
returning `response_category`, `confidence`, `reason`, and scored segment ids. The only
coupling to the desktop app is the `RefinementResult` folder and the manifest writer;
`_prompt_manifest`, `SYSTEM_INSTRUCTION`, the `_Selection` schema and `_decode` (drop
unknown ids, clamp scores/confidence) are pure.

- **Input:** screenshot + `ss_segment_manifest` + transcript.
  **Output:** `relevant_ss_manifest.json` (`query, response_category, confidence,
  category_reason, segments[...+score]`).
- **Portable:** `SYSTEM_INSTRUCTION` verbatim, `_Scored/_Selection` schemas, `_decode`,
  `ResponseCategory` enum (`teaching, instructing, guiding, informative, fallback`).
- **Replace:** file reads/writes → dict in, dict out. A `fallback` category still ends the
  pipeline early, but the web version returns one spoken step instead of silence.

## Stage 4: Plan (`app/planner/gemini_planner.py`, `prompts.py`, `provider.py`)

**Reasoning.** The richest prompt (`BASE_INSTRUCTION + MARKS_GUIDE + CATEGORY_PROMPTS`).
The planner sends the screenshot, the relevant segments and a labelled crop per segment.
Coordinates in the plan are copied from the manifest **in code** (`_document`), never
trusted from the model. `_mark_fields` / `_write_fields` sanitise labels, keys, scroll,
connector targets and handwriting (≤3 lines, ≤40 chars).

- **Input:** `relevant_ss_manifest` + screenshot + crops. **Output:** `response_plan.json`
  (`goal, approach, steps[{order, purpose, target, visual_action, key_points,
  segment_ids, targets, label, keys, scroll, to_target, to_targets, write, write_kind}], caveats`).
- **Portable:** all of `prompts.py`, `VisualAction`, the constants in `provider.py`,
  `_Step/_Plan`, `_decode`, `_mark_fields`, `_write_fields`, `_document`.
- **Replace:** crops are cut from the in-memory PIL image instead of read from
  `segments/*.png`; `write_plan` (disk) removed.

## Stage 5: Ground (`app/grounding/gemini_grounder.py`)

**Reasoning.** One small Gemini call per marked step in a `ThreadPoolExecutor`, first on
the padded segment area then on the whole screenshot, with the "cut off at the crop edge"
retry. Gemini's `[ymin,xmin,ymax,xmax]` 0–1000 box is converted to pixels and rejected when
degenerate. All of this is pure PIL + maths.

- **Input:** `response_plan` + screenshot. **Output:** `plan_pointers.json`
  (`pointers[{order, target, visual_action, searched, found, box, point, to_box?, to_point?}]`).
- **Portable:** `SYSTEM_INSTRUCTION`, `_Located`, `_locate`, `_segment_area`,
  `_is_cut_off`, `_ask`, `_decode`, `_to_pixels`, `_centre`.
- **Replace:** `_read_plan` / `_read_screenshot` / `write_pointers` → in-memory arguments.

## Stage 6: Compose (`app/final_response/gemini_composer.py`, `prompts.py`)

**Reasoning.** The model writes sentences that each name a plan step (`step: 0` for
opening/closing); `_attach_pointers` then copies the step's box/point and mark details
**in code**. This "pointers are attached in code, not by the model" rule is the core of
HeyArro's accuracy and is kept exactly. The original prompt has no language rule; the web
spec needs Hindi/Hinglish replies in the same script with English on-screen labels, so one
language paragraph is appended to the ported prompt.

- **Input:** `response_plan` + `plan_pointers` + screenshot. **Output:** `final_response.json`
  (`sentences[{index, text, step, visual_action, target, pointer{box, point}, details}]`).
- **Portable:** `BASE_INSTRUCTION`, `CATEGORY_LINES`, `_Sentence/_Response`,
  `_attach_pointers`, `_mark_details`, `FALLBACK_ACTIONS`, `_usable_action`.
- **Replace / add:** a language line in the prompt; the output is mapped to the web
  response contract `steps[{sentence, mark, box:[l,t,r,b], centre:[x,y], write?}]`.

## Presentation (`marks.py`, `writing.py`, `placement.py`, `overlay.py`, `presenter.py`, `speech.py`)

**Reasoning.** `marks.py` and `writing.py` are QPainter code (PySide6), so they cannot run
in a browser, but their *visual vocabulary* (accent colour `rgb(255,92,58)`, glass card
`rgba(22,24,34,.92)`, 0.55 s draw-in, pulsing ripples, handwriting board ≤3 lines) is
re-implemented with the Canvas 2D API in `web/marks.js`. `placement.py` (numpy calm-map to
place the board) is replaced by a simpler "beside the target, inside the canvas" rule in
JS. `speech.py` (pyttsx3) and `kokoro_speech.py` → browser `speechSynthesis`.

## Qt / Windows-only parts that are not ported

| Original | Why it cannot run here | Web replacement |
|---|---|---|
| `*/worker.py`, `pipeline.py`, `coordinator.py` | `QThread`/signals orchestration | `server/pipeline.py` (plain sync function, per-stage timing + errors) |
| `ui/` (tray, status pill) | PySide6 widgets | `web/index.html` status pill + `web/styles.css` |
| `hotkey/` (`keyboard`) | global Windows keyboard hook | hold-to-talk button + Space key in the page |
| `audio/recorder.py` (`sounddevice`) | host microphone | `MediaRecorder` in `web/app.js` + `server/audio.py` (ffmpeg) |
| `capture` (`mss`) | grabs the host's monitor | `getDisplayMedia` single frame, file upload, or the built-in sample |
| `final_response/overlay.py`, `marks.py`, `writing.py` | transparent Qt window + QPainter | `<canvas>` over the screenshot, `web/marks.js` |
| `presenter.py`, `speech.py` (`pyttsx3`), `kokoro_speech.py` | SAPI / local ONNX voice | `web/speech.js` (`speechSynthesis`, hi-IN / en-IN) |
| `placement.py` (numpy calm map) | needs the full-res screenshot in the overlay process | JS placement beside the target |

---

## Decisions (tree of thought)

Scores are 1 (bad) – 5 (good).

### 1. Where Whisper is loaded

| Option | Startup | Image size | Accuracy | Code | Notes |
|---|---|---|---|---|---|
| A. Download `base` during `docker build`, load lazily on first voice request | 5 | 3 (+~145 MB) | 5 | 4 | First voice answer pays only the ~2 s model load, not a download |
| B. Download + load on first request | 5 | 5 | 5 | 5 | First voice answer waits for a ~145 MB download; fails offline |
| C. Load at server startup | 1 | 3 | 5 | 5 | Breaks the "answer `/` within 10 s" rule |

**Pick A.** Fast first page *and* no surprise download at demo time; the build step is
`|| true` so a network hiccup during the build falls back to B instead of failing the build.

### 2. How screen sharing hands a screenshot to the server

| Option | Startup | Image size | Accuracy | Code | Notes |
|---|---|---|---|---|---|
| A. Keep the share stream open, grab **one frame** when the user asks | 5 | 5 | 5 | 5 | Frame matches the moment of the question, like the original `mss` grab on release |
| B. Continuous capture, stream frames to the server | 3 | 5 | 4 | 2 | Bandwidth, privacy cost, and a frame may be stale or mid-scroll anyway |
| C. Ask permission each time and grab once | 5 | 5 | 5 | 4 | A permission dialog on every question is a poor experience |

**Pick A.** Mirrors the original one-screenshot-per-question flow with the least data sent.

### 3. Text-to-speech

| Option | Startup | Image size | Accuracy | Code | Notes |
|---|---|---|---|---|---|
| A. Browser `speechSynthesis` only | 5 | 5 | 3 | 5 | Zero server cost; hi-IN / en-IN voices exist on most desktop browsers |
| B. Optional Kokoro in the container (`TTS_PROVIDER=kokoro`) | 3 | 2 (+~340 MB model + onnxruntime) | 4 | 2 | Nicer voice, but heavy and no Hindi voice of comparable quality |
| C. Gemini TTS | 4 | 5 | 4 | 3 | Needs a key, so useless in mock mode |

**Pick A.** The default must stay lightweight and must work with no key; Kokoro is left as
a documented future option.

## Mixed language rule

Whisper is never pinned. `server/lang.py`-style detection runs on the transcript: any
Devanagari → `hindi`; Latin text with enough common Hinglish words (`kaise, karu, kya,
hai, ko, mein, ...`) → `hinglish`; else `english`. The compose prompt is told to reply in
that language *and script* and to keep on-screen labels in English exactly as shown
("Export button pe click karo"). The browser picks `hi-IN` for Hindi/Hinglish, else `en-IN`.
