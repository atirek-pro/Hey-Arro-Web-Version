# HeyArro Web

**Ask a question about your screen. HeyArro answers out loud and draws on the exact thing it is talking about.**

HeyArro Web is the browser version of **[HeyArro v0.1](https://github.com/atirek-pro/HeyArro)**,
a push-to-talk screen assistant for Windows. Share your screen (or upload a screenshot), hold
the mic button and ask, in English, Hindi or Hinglish. HeyArro reads the screen, works out what
kind of help you need, plans the answer, finds each element it will mention, and then speaks
the answer sentence by sentence while circling, underlining, pointing at or writing next to
that element.

It runs with **one command and no API key**: without a Gemini key it switches to a mock mode
with hand-written answers for a built-in sample screen, so every feature still does something.

---

## Quick start

```bash
docker compose up --build
```

Then open **http://localhost:3000**.

That's all. No `.env` file and no keys are needed. The page shows a yellow
**"Gemini key not set: showing sample answers"** banner, and everything runs in mock mode.

Run the tests in the same image:

```bash
docker compose run --rm app pytest -q
```

## Demo walkthrough

1. Open http://localhost:3000. The built-in **sample screen** (a generic music mixer drawn
   with Pillow) is already loaded.
2. Click the example chip **"bass ko soft kaise karu?"**, or type it and press **Ask**.
3. The status pill moves through **Reading screen → Planning → Speaking**. HeyArro says
   *"Yeh aapka Bass channel hai."* while it **circles** the Bass channel, then
   *"Is fader ko thoda neeche kheencho."* while an **arrow** points at the fader.
4. Hold **Hold to talk** (or the <kbd>Space</kbd> key) and ask out loud, for example
   *"How do I export this?"*. The pill shows **Listening → Transcribing → …** and the answer
   **clicks** the Export button and **ticks** the status bar.
5. Try *"pan kya hota hai?"*: the second sentence comes with a **handwritten note board**
   (*"Pan = left <-> right"*).
6. Click **Share screen** (or **Upload image**, drag and drop, or paste a screenshot) and ask
   about your own screen. In mock mode HeyArro reads the screen's text with OCR, then **circles
   and underlines** the best match for your words (*"Yeh 'Export Settings' wala hissa hai."*).
   With a Gemini key you get the full answer.

Click any step in the answer panel to replay it. **Pipeline timings** shows how long each
stage took and whether it ran with Gemini, in mock mode, or was skipped.

## Adding a Gemini key (optional)

```bash
cp .env.example .env
# edit .env and set GEMINI_API_KEY to your key from https://aistudio.google.com/apikey
docker compose up --build
```

The banner disappears and the mode chip shows `Gemini · <model>`. Any value that is empty or
starts with `your-` (such as the `your-gemini-api-key` placeholder in `.env.example`) counts as
**not set**, so copying the example file unchanged keeps you in mock mode. If a Gemini call
fails mid-answer (a bad key, a quota limit or a timeout), that stage and the rest of the answer
run in mock mode, and the UI shows a short warning explaining why. You never get a blank answer.

All settings are listed in [`.env.example`](.env.example): the model per stage, the timeout,
the Whisper model size, the OCR languages, the upload limit and the mock delay.

## Architecture

```
Browser (http://localhost:3000)                FastAPI server (same container)
---------------------------------              ------------------------------------
Screen source: Share screen                    POST /api/ask  (multipart)
  (getDisplayMedia → grab one frame),            audio? | text? | screenshot (PNG)
  or upload a PNG/JPG, or use the sample         1. transcribe   faster-whisper base, local
Question: hold-to-talk mic (MediaRecorder)       2. segment      Tesseract OCR → labelled boxes
  or typed text                                  3. select       Gemini | mock
Status pill: Listening → Transcribing →          4. plan         Gemini | mock
  Reading screen → Planning → Speaking           5. ground       Gemini | mock
Canvas overlay draws each step's mark over       6. compose      Gemini | mock
  the screenshot, synced to speech             returns JSON: transcript, language,
Speech: browser speechSynthesis                  category, steps[{sentence, mark, box,
  (hi-IN for Hindi/Hinglish, else en-IN)         centre, write?}], mode: "gemini"|"mock"
Key banner from GET /api/status                GET /api/status → {gemini_key_set, model, mode}
                                               GET /health → {"ok": true}
```

| # | Stage | Module | What it does |
|---|---|---|---|
| 1 | transcribe | `server/stages/transcribe.py`, `server/audio.py` | ffmpeg turns the browser's webm/ogg into 16 kHz WAV; faster-whisper `base` transcribes it locally with the language **never pinned**. If `no_speech_prob > 0.6` or `avg_logprob < −1.0`, the answer is one "please repeat" step instead of a guess. |
| 2 | segment | `server/stages/segment.py` | Tesseract `image_to_data` words are grouped into `line` and `block` segments `{id, kind, text, box}`, the same manifest format as the original. |
| 3 | select | `server/gemini/selector.py` | Sorts the question into `teaching`, `instructing`, `guiding`, `informative` or `fallback`, and scores the relevant segments. |
| 4 | plan | `server/gemini/planner.py` | Writes a plan, not the answer: ordered steps, each with a target, a mark, key points and optional handwriting. |
| 5 | ground | `server/gemini/grounder.py` | Finds each target's pixel box: first in its segments' area, then on the whole screen, in parallel. |
| 6 | compose | `server/gemini/composer.py` | Writes short spoken sentences in the user's language. **Pointers are attached in code, never written by the model.** |

Stages 3–6 each have a mock twin in `server/mock/mock_stages.py` that produces the same shapes.
`server/pipeline.py` runs the stages in order, times them, and turns each failure into a
readable message.

### `/api/ask`

```bash
curl -F text="bass ko soft kaise karu?" -F screenshot=sample localhost:3000/api/ask
```

```json
{"ok": true, "mode": "mock", "transcript": "bass ko soft kaise karu?", "language": "hinglish",
 "voice": "hi-IN", "category": "instructing",
 "steps": [{"sentence": "Yeh aapka Bass channel hai.", "mark": "circle",
            "box": [412, 180, 488, 560], "centre": [450, 370]},
           {"sentence": "Is fader ko thoda neeche kheencho.", "mark": "arrow",
            "box": [430, 300, 470, 520], "centre": [450, 410]}],
 "screen": {"width": 1280, "height": 720, "source": "sample"},
 "stages": [{"name": "transcribe", "mode": "skipped", ...}, ...], "warning": null}
```

Fields: `text` (a typed question) and/or `audio` (a recording), and `screenshot`, which is an
image file or the word `sample` (the default). Boxes are `[left, top, right, bottom]` in
screenshot pixels. Errors always come back as
`{"ok": false, "error": {"stage", "message"}}`, never as a stack trace.

### Marks

`point`, `circle`, `rectangle`, `highlight`, `underline`, `arrow`, `cursor_click`, `check`,
`cross`, `callout`, `spotlight`, and `write` (a dark board with up to 3 short handwritten
lines). Any other mark from the original's list of 25 (`beacon`, `magnifier`, …) is drawn as a
`circle`. `callout` without a label falls back to `highlight`, as in the original.

### Languages

Whisper detects the language on its own. The reply language comes from the transcript:
Devanagari text means **Hindi**, Latin text with Hinglish words means **Hinglish**, and anything
else means **English**. Gemini is told to answer in the same language and script, keeping
on-screen labels in English exactly as shown ("Export button pe click karo"). The browser
speaks with an `hi-IN` voice for Hindi and Hinglish and an `en-IN` voice otherwise, falling back
to the closest voice it has.

## Project layout

```
docker-compose.yml  Dockerfile  .env.example  requirements.txt (pinned)
server/
  main.py         routes, static files, one JSON error shape
  config.py       env settings; placeholder values count as unset
  pipeline.py     the six stages: timing, per-stage errors, mock fallback
  stages/         transcribe, segment, select, plan, ground, compose
  gemini/         prompts and providers ported from HeyArro v0.1 (Qt-free)
  mock/           sample screen (Pillow), its hand-written answers, mock stages
  audio.py        ffmpeg: browser audio → 16 kHz mono WAV
  lang.py         English / Hindi / Hinglish detection and fixed phrases
web/
  index.html  styles.css  app.js  marks.js  speech.js
tests/            67 tests, run inside the container
docs/PORTING_NOTES.md   what was ported, what was replaced, and why
```

## Privacy

- Screenshots stay in memory. Recordings are written only to a per-request temporary
  directory, which is deleted before the answer is returned (a test checks this).
- Neither screenshots nor audio are logged. Transcription runs locally. With a key, the
  screenshot and question are sent to Gemini to answer; without one, nothing leaves the
  container.
- `.env` is git-ignored, and the key is never returned by any endpoint or written to a log.

## Design decisions

The full reasoning (2–3 options each, scored on startup time, image size, accuracy and code
size) is in [docs/PORTING_NOTES.md](docs/PORTING_NOTES.md):

- **Whisper** is downloaded while the image builds and loaded on the first voice question, so
  the page answers within 2 seconds of the container starting and the first voice answer doesn't wait for a download.
- **Screen sharing** keeps the share open and grabs **one frame** when you ask, like the
  original's one screenshot per question.
- **Speech** uses the browser's `speechSynthesis`, so there's no extra download. Kokoro (from
  the original) is left as an optional future add-on.
- **Segmentation** uses Tesseract instead of `unstructured`. This keeps the image around
  1.4 GB and avoids downloading layout models on first use.

## Credits: HeyArro v0.1

This is the web version of **[HeyArro v0.1](https://github.com/atirek-pro/HeyArro)**, a
Windows tray app (PySide6). The **pipeline logic and prompts were ported from that project**:
question categorisation and segment selection, response planning (with the full mark and
handwriting guide), grounding with 0–1000 box conversion, and composing with pointers attached
in code. Their origins are noted in `server/gemini/` and `server/stages/transcribe.py`.

**New in this repo:** the FastAPI server and its API, the in-memory pipeline runner, Tesseract
segmentation, the mock mode with the Pillow-drawn sample screen and its answers, language
detection and Hindi/Hinglish replies, the "please repeat" rule for unclear audio, the browser UI
(screen share, hold-to-talk, canvas marks, speech), the Docker setup and the tests.

## Troubleshooting

| Problem | Fix |
|---|---|
| No sound | Check that the "Speak answers out loud" box is ticked and the tab isn't muted. Some Linux browsers have no voices installed; the answer still plays its marks. |
| "Microphone permission was denied" | Allow the mic in the address bar. Browsers only allow the mic on `localhost` or HTTPS. |
| Screen sharing is not offered | Use a desktop Chrome, Edge or Firefox, or upload a screenshot instead. |
| First voice question is slow | Whisper loads once, on the first voice question (about 5 s in total on a laptop CPU); later questions skip the load. |
| Port 3000 is in use | Stop the other service, or change the left side of `ports` in `docker-compose.yml`. |

## License

MIT. See [LICENSE](LICENSE).
