// Speaking the answer (browser speechSynthesis) and recording the question (MediaRecorder).
//
// The original app used a local Kokoro / Windows SAPI voice; in the browser the
// built-in voices do the job with no download: hi-IN for Hindi and Hinglish answers,
// en-IN otherwise, falling back to any voice of the same language.

const synth = "speechSynthesis" in window ? window.speechSynthesis : null;
let voicesReady = null;
let current = null; // { resolve, timer } of the sentence being spoken

function loadVoices() {
  if (!synth) return Promise.resolve([]);
  if (voicesReady) return voicesReady;
  voicesReady = new Promise((resolve) => {
    const now = synth.getVoices();
    if (now.length) return resolve(now);
    const done = () => resolve(synth.getVoices());
    synth.addEventListener("voiceschanged", done, { once: true });
    setTimeout(done, 1200); // some browsers never fire the event
  });
  return voicesReady;
}

export function pickVoice(voices, locale) {
  const want = locale.toLowerCase();
  const lang = want.split("-")[0];
  const norm = (v) => (v.lang || "").toLowerCase().replace("_", "-");
  return (
    voices.find((v) => norm(v) === want) ||
    voices.find((v) => norm(v).startsWith(lang + "-")) ||
    (lang === "hi" ? voices.find((v) => norm(v) === "en-in") : null) ||
    voices.find((v) => norm(v).startsWith("en-")) ||
    null
  );
}

// Roughly how long a sentence takes to say, for timeouts and silent mode.
export function estimateMs(text) {
  return Math.max(1600, String(text).length * 62);
}

export function canSpeak() {
  return Boolean(synth);
}

/** Speak ``text``; resolves when it has been said (or skipped, or failed). */
export async function speak(text, locale = "en-IN", enabled = true) {
  stopSpeaking();
  if (!enabled || !synth) return wait(estimateMs(text));
  const voices = await loadVoices();
  return new Promise((resolve) => {
    const utterance = new SpeechSynthesisUtterance(text);
    const voice = pickVoice(voices, locale);
    if (voice) utterance.voice = voice;
    utterance.lang = voice ? voice.lang : locale;
    utterance.rate = 1.0;
    const finish = () => {
      if (current && current.utterance === utterance) {
        clearTimeout(current.timer);
        current = null;
      }
      resolve();
    };
    utterance.onend = finish;
    utterance.onerror = finish;
    // Chrome sometimes never fires onend; never let the answer hang.
    const timer = setTimeout(finish, estimateMs(text) * 2 + 3000);
    current = { utterance, resolve: finish, timer };
    synth.speak(utterance);
  });
}

export function stopSpeaking() {
  if (synth && (synth.speaking || synth.pending)) synth.cancel();
  if (current) {
    const { resolve } = current;
    clearTimeout(current.timer);
    current = null;
    resolve();
  }
}

function wait(ms) {
  return new Promise((resolve) => {
    const timer = setTimeout(resolve, ms);
    current = { utterance: null, resolve: () => { clearTimeout(timer); resolve(); }, timer };
  });
}

// --- the microphone ---------------------------------------------------------------

const TYPES = ["audio/webm;codecs=opus", "audio/webm", "audio/ogg;codecs=opus", "audio/mp4"];

export class MicRecorder {
  constructor() {
    this.stream = null;
    this.recorder = null;
    this.chunks = [];
    this.startedAt = 0;
  }

  static supported() {
    return Boolean(navigator.mediaDevices && navigator.mediaDevices.getUserMedia && window.MediaRecorder);
  }

  async start() {
    if (!MicRecorder.supported()) throw new Error("This browser cannot record audio. Type your question instead.");
    try {
      this.stream = await navigator.mediaDevices.getUserMedia({
        audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true },
      });
    } catch (err) {
      throw new Error(
        err && err.name === "NotAllowedError"
          ? "Microphone permission was denied. Allow it in the address bar, or type your question."
          : "No microphone was found. Type your question instead."
      );
    }
    const mimeType = TYPES.find((t) => MediaRecorder.isTypeSupported(t));
    this.recorder = new MediaRecorder(this.stream, mimeType ? { mimeType } : undefined);
    this.chunks = [];
    this.recorder.ondataavailable = (e) => e.data && e.data.size && this.chunks.push(e.data);
    this.recorder.start();
    this.startedAt = performance.now();
  }

  /** Stop and return ``{ blob, ms }``; the mic is released straight away. */
  stop() {
    return new Promise((resolve) => {
      const recorder = this.recorder;
      if (!recorder || recorder.state === "inactive") return resolve({ blob: null, ms: 0 });
      recorder.onstop = () => {
        const type = recorder.mimeType || "audio/webm";
        const blob = new Blob(this.chunks, { type });
        this.release();
        resolve({ blob, ms: performance.now() - this.startedAt });
      };
      recorder.stop();
    });
  }

  release() {
    if (this.stream) this.stream.getTracks().forEach((t) => t.stop());
    this.stream = null;
    this.recorder = null;
  }
}
