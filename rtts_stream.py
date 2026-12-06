"""RTTS-Custom: speak with a character voice while Orpheus is still making the message.

    llama-server (graphics card) --frames--> RVC worker: SNAC + RVC (graphics card) --audio--> output stream(s)
           reader thread                         this thread, one request at a time            player threads

All three run at once: Orpheus keeps writing while the worker converts what has arrived so far, and playback starts
as soon as enough is converted to not run out before the message is finished. No PyTorch here (the worker has it).
"""

import queue
import re
import threading
import time
import traceback

import numpy as np

import rtts_diag
import rtts_filters  # RPTTS 0.9.2 phase 2: audio filters (after Output pitch)
import rtts_pitch
from rtts_rvc import RVCError

TAG = re.compile(r"<[a-z]+>")
REFILL_S = 0.4               # after running dry, gather at least this much again (one pause, not a stutter)


def expected_seconds(text):
    """A cautious guess at how long Orpheus will speak (measured: about 1 s + 0.07 s per character, and about a
    second more for each emotion tag such as <laugh>)."""
    tags = TAG.findall(text.lower())
    return 1.0 + 0.072 * len(TAG.sub("", text.lower())) + 1.2 * len(tags)


def refill_size(refills):
    """Audio to gather after running dry for the `refills`th time: more each time, so it doesn't keep happening."""
    return REFILL_S * 2 ** min(3, max(0, refills - 1))


def start_need(base_s, expected_s, made_s, ratio):
    """Seconds of audio to hold before (re)starting so playback never catches up with speech being made at `ratio`
    times real time."""
    if ratio >= 1.0:
        return base_s
    return base_s + max(0.0, expected_s - made_s) * (1.0 / ratio - 1.0)

# Settings > Character voices > Speed preset
PRESET_CHOICES = [("auto", "Automatic (recommended)"),
                  ("performance", "Performance (starts soonest)"),
                  ("balanced", "Balanced"),
                  ("gaming", "Gaming (lightest on the game)")]
# first_hop: audio in the first converted chunk (10 ms units); min_hop..max_hop: later chunks grow with the audio
# waiting to be played (bigger chunks cost Orpheus less speed); buffer_s: converted audio held before playback
# starts (protects against stutter); keep_warm: when to ping an idle graphics card ("typing" = while you type a
# message, "open" = only when the chat box opens); priority: Windows priority of the RTTS helpers
PRESETS = {
    "performance": {"first_hop": 16, "min_hop": 16, "max_hop": 48, "buffer_s": 0.0, "keep_warm": "typing",
                    "priority": "above"},
    "balanced": {"first_hop": 24, "min_hop": 16, "max_hop": 48, "buffer_s": 0.1, "keep_warm": "typing",
                 "priority": "normal"},
    "gaming": {"first_hop": 24, "min_hop": 24, "max_hop": 48, "buffer_s": 0.3, "keep_warm": "open",
               "priority": "normal"},
}
# the worker prepares every chunk size the presets use, so switching between messages costs nothing
WORKER_PARAMS = {"window": 250, "f0_window": 100, "lookahead": 10, "crossfade": 4, "margin": 4, "first_hop": 24,
                 "hop": 24, "hops": [16, 24, 32, 48]}
WORKER_THREADS = 4             # processor threads for the voice index (4, 6 and 8 measured no faster)


def preset_settings(name, ratio=None):
    """The preset to use. "auto" picks by how fast recent messages were made (audio seconds per second): fast enough
    to start soonest, else a steadier one."""
    if name in PRESETS:
        return PRESETS[name]
    if ratio is None or ratio >= 1.15:
        return PRESETS["performance"]
    if ratio >= 1.02:
        return PRESETS["balanced"]
    return PRESETS["gaming"]


def worker_stream_config():
    return {"params": dict(WORKER_PARAMS), "threads": WORKER_THREADS}


class _Playback:
    """Holds converted audio until there is enough to start, then feeds every output device's player thread. If
    playback runs dry anyway (a game taking the graphics card), it gathers audio again before carrying on.

    RTTS Custom, queued messages (session 5): `after` is the previous message's playback when it is still playing.
    This message is then made and converted while that one plays, and its players start the moment it has ended
    (never two output streams at once): measured, a message sent while another spoke waited for the whole previous
    playback AND then for its own full start (~0.75 s with a character voice) before a sound came out."""

    def __init__(self, app, sr, devices, cancelled, lead_s, trace=None, after=None):
        self.app = app
        self.sr = sr
        self.cancelled = cancelled
        self.feeds = [queue.Queue() for _ in devices]
        # (diagnostics: the first device's player notes when it was ready, its buffer and real underflows)
        self.players = [threading.Thread(target=app.play_feed, args=(q, sr, d, cancelled, "low") +
                                         ((trace,) if trace and i == 0 else ()), daemon=True)
                        for i, (q, d) in enumerate(zip(self.feeds, devices))]
        self.held = []
        self.held_s = 0.0
        self.started = False
        self.refills = 0
        self.dry_s = 0.0                  # how long playback waited after running dry (diagnostics)
        self.dry_since = None
        self.play_end = 0.0               # when the audio sent so far will have finished playing
        self.lead_s = lead_s
        self.after = after if after is not None and not after.done.is_set() else None
        self.done = threading.Event()     # set once every player has ended (or it never had to play)
        self.on_done = None
        self.cb_lock = threading.Lock()
        self.runner = None

    def _take_callback(self):
        with self.cb_lock:
            cb, self.on_done = self.on_done, None
        return cb

    def open(self):
        # the output devices open now, while the first words are being made; the lead silence plays meanwhile. With
        # a previous message still playing, they open once it has ended (this message's audio waits in the feeds)
        if self.after is not None:
            self.play_end = max(time.time(), self.after.play_end)
        self.runner = threading.Thread(target=self._run, daemon=True)
        self.runner.start()
        self._send(np.zeros(int(self.sr * self.lead_s), dtype=np.float32))

    def _run(self):
        try:
            prev = self.after
            if prev is not None:
                prev.done.wait()          # (its players end within ~0.1 s of a Stop as well)
            if not self.cancelled():
                for t in self.players:
                    t.start()
                for t in self.players:
                    t.join()
        finally:
            self.done.set()
            cb = self._take_callback()
            if cb is not None:
                try:
                    cb()
                except Exception:
                    pass

    def _send(self, piece):
        self.play_end = max(self.play_end, time.time()) + len(piece) / float(self.sr)
        for q in self.feeds:
            q.put(piece)

    def waiting(self):
        """Seconds of audio not played yet."""
        if self.started:
            return max(0.0, self.play_end - time.time())
        return self.held_s

    def add(self, piece, need_s, on_start):
        if not len(piece):
            return
        if self.started and time.time() > self.play_end + 0.05:
            self.started = False          # ran dry
            self.refills += 1
            self.dry_since = self.play_end
        if self.started:
            self._send(piece)
            return
        self.held.append(piece)
        self.held_s += len(piece) / float(self.sr)
        if self.held_s >= (max(need_s, refill_size(self.refills)) if self.refills else need_s):
            self.start(on_start)

    def start(self, on_start):
        if self.started:
            return
        self.started = True
        if self.dry_since is not None:    # silence heard from running dry until now
            self.dry_s += max(0.0, time.time() - self.dry_since)
            self.dry_since = None
        for p in self.held:
            self._send(p)
        self.held, self.held_s = [], 0.0
        on_start()

    def finish(self, tail_s, on_start):
        self.start(on_start)
        self._send(np.zeros(int(self.sr * tail_s), dtype=np.float32))

    def close(self):
        """No more audio; wait until it has all played."""
        for q in self.feeds:
            q.put(None)                    # tells each player there is no more
        if self.runner is not None:
            self.done.wait()
        else:
            self.done.set()

    def handover(self, on_done=None):
        """No more audio; let it play out in the background (the next message is made meanwhile and starts after
        it). on_done() runs when it has played. Returns False if it had already ended (on_done not called)."""
        for q in self.feeds:
            q.put(None)
        if self.runner is None:
            self.done.set()
            return False
        with self.cb_lock:
            self.on_done = on_done
        if self.done.is_set():                     # ended in the meantime: run it here (if the runner didn't)
            cb = self._take_callback()
            if cb is not None:
                cb()
        return True


# RTTS Custom: make the next message while the current one plays (see _Playback). RTTS_PIPELINE=0 = the old way.
PIPELINE = __import__("os").environ.get("RTTS_PIPELINE", "1") != "0"


def previous_playback(app):
    """The playback of the message before this one if it is still playing (and queueing behind it is on)."""
    prev = getattr(app, "last_playback", None) if PIPELINE else None
    return prev if prev is not None and not prev.done.is_set() else None


def speak_character(app, engine, job, voice, rvc, synth_lock, lead_s, tail_s, log_error):
    """Speak one Orpheus message in the character voice, streaming. Returns False if streaming can't be used, so the
    whole-message path should handle it (nothing has been played)."""
    ch = app.character
    gen = job["gen"]
    cancelled = lambda: app.gen != gen or app.closing
    while not ch.ready.wait(0.2):                       # still loading
        if cancelled():
            return True
        if ch.want != rvc["voice"] or ch.state in ("error", "off"):
            return False
    if ch.voice_id != rvc["voice"] or not ch.stream_ready:
        return False
    preset = preset_settings(job.get("preset"), app.char_ratio)
    t_job = time.time()
    try:
        session = ch.begin_stream(rvc["voice"], rvc["pitch"], rvc["index_rate"], rvc["protect"],
                                  preset["first_hop"], preset["min_hop"])
    except RVCError as e:
        log_error("Streaming couldn't start, converting the whole message instead: %s" % e)
        return False

    frames_q = queue.Queue()
    all_frames = []
    error = []

    def read():
        try:
            with synth_lock:
                for frame in engine.stream_frames(job["text"], voice, cancelled):
                    all_frames.append(frame)
                    frames_q.put(frame)
        except Exception as e:
            error.append(e)
        finally:
            frames_q.put(None)

    trace = job.get("trace") or rtts_diag.NULL
    trace.mark("rvc_session")
    reader = threading.Thread(target=read, daemon=True)
    play = _Playback(app, session.sr, job["devices"], cancelled, lead_s, trace, after=previous_playback(app))
    trace.set(behind_previous=play.after is not None)
    expected_s = expected_seconds(job["text"])
    pitch = rtts_filters.after_voice(job, session.sr)     # Output pitch, then the filters (None when both are off)
    made = {"s": 0.0, "first_at": None, "first_s": 0.0, "last_at": None, "consumed": 0, "first_audio_s": None}

    def ratio():
        """Seconds of speech made per second: measured on this message once Orpheus has made a few frames (a game
        may have started), else from earlier messages."""
        live = engine.live_ratio()
        if live is not None:
            return max(0.2, 0.97 * live)           # 3% margin: without a game it runs only a little over 1x
        return max(0.3, app.char_ratio or 1.15)

    def started():
        if made["first_audio_s"] is None:
            made["first_audio_s"] = time.time() - t_job
            trace.mark("play_start")
        app.post(app.set_status, app.speaking_text())

    def chunk_size():
        """The next chunk (10 ms units): no longer than the audio still waiting to play, so it can't run out while
        the next one is made."""
        return int(min(preset["max_hop"], max(preset["min_hop"], 90 * play.waiting())))

    def deliver(audio):
        if not len(audio):
            return
        now = time.time()
        if made["first_at"] is None:
            made["first_at"], made["first_s"] = now, len(audio) / float(session.sr)
            trace.mark("rvc_first")
        made["last_at"] = now
        made["s"] += len(audio) / float(session.sr)
        if pitch is not None:                    # (the shifter keeps ~40-50 ms of each piece for the next one)
            audio = pitch.process(audio)
            if not len(audio):
                return
        piece = np.clip(audio * job["volume"], -1.0, 1.0).astype(np.float32)
        play.add(piece, start_need(preset["buffer_s"], expected_s, made["s"], ratio()), started)

    failure = None
    reader.start()
    play.open()
    try:
        try:
            done = False
            while not done:
                try:
                    item = frames_q.get(timeout=0.05)
                except queue.Empty:
                    if cancelled():
                        return True
                    continue
                batch = []
                while True:
                    if item is None:
                        done = True
                        break
                    batch.append(item)
                    try:
                        item = frames_q.get_nowait()
                    except queue.Empty:
                        break
                if cancelled():
                    return True
                if batch:
                    audio, made["consumed"] = session.push(batch, chunk_size())
                    deliver(audio)
            if error:
                raise error[0]
            audio, made["consumed"], info = session.finish()
            session.close()
            deliver(audio)
            ch.last_times = {"first": made["first_audio_s"] or time.time() - t_job, "total": time.time() - t_job,
                             "stats": info.get("stats"), "refills": play.refills}
        except RVCError as e:                                 # the worker failed or stopped
            failure = e
            session.close(abort=True)
        if cancelled():
            return True
        if failure is not None:
            _finish_without_streaming(app, engine, job, rvc, play, reader, all_frames, error, made, session.sr,
                                      tail_s, failure, log_error)
            return True
        _pitch_rest(pitch, job, play, started)
        play.finish(tail_s, started)
        app.post(app.show_char_info)
        _measure(app, made)
        return True
    finally:
        session.close(abort=True)                  # no-op when already closed
        if trace:
            trace.set(refills=play.refills, dry_ms=round(1000 * play.dry_s, 1), made_s=round(made["s"], 3),
                      char_ratio=round(app.char_ratio, 3) if app.char_ratio else None)
        rtts_filters.note(trace, job)
        _end_playback(app, job, play, trace)
        reader.join(5)


def speak_character_audio(app, engine, job, voice, rvc, synth_lock, lead_s, tail_s, log_error):
    """Speak one message of an engine that streams plain 24 kHz audio (Chatterbox, Pocket TTS, Qwen3-TTS: the
    tts_worker engines) in the character voice, streaming: the engine's pieces go to the RVC worker as they arrive
    (source "audio") while the next ones are made. Returns False if streaming can't be used, so the whole-message
    path should handle it (nothing has been played). Same playback, chunk sizes and fallbacks as speak_character."""
    ch = app.character
    gen = job["gen"]
    cancelled = lambda: app.gen != gen or app.closing
    trace = job.get("trace") or rtts_diag.NULL      # this message's diagnostics timeline (no-op when off)
    while not ch.ready.wait(0.2):                       # still loading
        if cancelled():
            trace.set(outcome="cancelled")
            return True
        if ch.want != rvc["voice"] or ch.state in ("error", "off"):
            return False
    if ch.voice_id != rvc["voice"] or not ch.stream_ready:
        return False
    preset = preset_settings(job.get("preset"), app.char_ratio)
    # these engines hand out audio in bursts (Qwen3-TTS: a third of a second at a time), so the second converted
    # chunk could come a little after the first one has played (measured: 5-45 ms gaps right after the first sound);
    # the engine says how much to hold (WorkerEngine: 0.2 s, i.e. until that second chunk is there)
    start_buffer = max(preset["buffer_s"], getattr(engine, "rvc_start_buffer", 0.0))
    t_job = time.time()
    trace.mark("char_ready")
    try:
        session = ch.begin_stream(rvc["voice"], rvc["pitch"], rvc["index_rate"], rvc["protect"],
                                  preset["first_hop"], preset["min_hop"], source="audio")
    except RVCError as e:
        log_error("Streaming couldn't start, converting the whole message instead: %s" % e)
        trace.set(rvc_stream_error=str(e)[:120])
        return False
    trace.mark("rvc_session")

    pieces_q = queue.Queue()
    all_pieces = []
    error = []

    def read():
        try:
            with synth_lock:
                trace.mark("lock")
                engine.trace = trace         # (WorkerEngine notes its timings here)
                for piece in engine.stream(job["text"], voice, job["speed"], cancelled):
                    piece = np.asarray(piece, dtype=np.float32).reshape(-1)
                    all_pieces.append(piece)
                    pieces_q.put(piece)
        except Exception as e:
            error.append(e)
        finally:
            pieces_q.put(None)

    reader = threading.Thread(target=read, daemon=True)
    play = _Playback(app, session.sr, job["devices"], cancelled, lead_s, trace, after=previous_playback(app))
    trace.set(behind_previous=play.after is not None)
    made = {"s": 0.0, "first_at": None, "first_s": 0.0, "last_at": None, "consumed": 0, "first_audio_s": None,
            "decision": {}}
    pitch = rtts_filters.after_voice(job, session.sr)     # Output pitch, then the filters (None when both are off)

    def ratio():
        live = engine.live_ratio() if hasattr(engine, "live_ratio") else None
        if live is not None:
            made["ratio_src"] = "live"
            return max(0.2, 0.97 * live)
        made["ratio_src"] = "char" if app.char_ratio else "engine"
        return max(0.3, app.char_ratio or getattr(engine, "ratio", 1.15))

    def started():
        if made["first_audio_s"] is None:
            made["first_audio_s"] = time.time() - t_job
            trace.mark("play_start")
            if trace:
                trace.set(gpu1=rtts_diag.gpu_brief(), **made["decision"])
        app.post(app.set_status, app.speaking_text())

    def chunk_size():
        return int(min(preset["max_hop"], max(preset["min_hop"], 90 * play.waiting())))

    expected_s = engine.expected_seconds(job["text"]) if hasattr(engine, "expected_seconds") else \
        expected_seconds(job["text"])

    def deliver(audio):
        if not len(audio):
            return
        now = time.time()
        if made["first_at"] is None:
            made["first_at"], made["first_s"] = now, len(audio) / float(session.sr)
            trace.mark("rvc_first")
        made["last_at"] = now
        made["s"] += len(audio) / float(session.sr)
        if pitch is not None:                    # (the shifter keeps ~40-50 ms of each piece for the next one)
            audio = pitch.process(audio)
            if not len(audio):
                return
        piece = np.clip(audio * job["volume"], -1.0, 1.0).astype(np.float32)
        r = ratio()
        need = start_need(start_buffer, expected_s, made["s"], r)
        if made["first_audio_s"] is None:   # (the numbers behind the start buffer, for the diagnostics file)
            made["decision"] = {"start_need_s": round(need, 3), "ratio": round(r, 3), "ratio_src": made["ratio_src"],
                                "start_buffer_s": start_buffer, "expected_s": round(expected_s, 2),
                                "held_s": round(play.held_s + len(piece) / float(session.sr), 3)}
        play.add(piece, need, started)

    def push(data, hop):
        t = time.perf_counter()
        out = session.push(data, hop)
        ms = 1000 * (time.perf_counter() - t)
        if trace:
            if trace.f.get("rvc_push_first_ms") is None:
                trace.set(rvc_push_first_ms=round(ms, 2))
            trace.incr("rvc_push_ms", ms)
            trace.incr("rvc_pushes")
            trace.peak("rvc_push_max_ms", ms)
        return out

    failure = None
    reader.start()
    play.open()
    try:
        try:
            done = False
            while not done:
                try:
                    item = pieces_q.get(timeout=0.05)
                except queue.Empty:
                    if cancelled():
                        trace.set(outcome="cancelled")
                        return True
                    continue
                batch = []
                while True:
                    if item is None:
                        done = True
                        break
                    batch.append(item)
                    try:
                        item = pieces_q.get_nowait()
                    except queue.Empty:
                        break
                if cancelled():
                    trace.set(outcome="cancelled")
                    return True
                if batch:
                    audio, made["consumed"] = push(np.concatenate(batch), chunk_size())
                    deliver(audio)
            if error:
                raise error[0]
            t_fin = time.perf_counter()
            audio, made["consumed"], info = session.finish()
            session.close()
            trace.mark("rvc_done")
            if trace:
                trace.set(rvc_finish_ms=round(1000 * (time.perf_counter() - t_fin), 2), rvc=info.get("stats"),
                          rvc_mem=info.get("mem"))
            deliver(audio)
            ch.last_times = {"first": made["first_audio_s"] or time.time() - t_job, "total": time.time() - t_job,
                             "stats": info.get("stats"), "refills": play.refills}
        except RVCError as e:                                 # the worker failed or stopped
            failure = e
            session.close(abort=True)
        if cancelled():
            trace.set(outcome="cancelled")
            return True
        if failure is not None:
            trace.set(outcome="rvc_failed", error=str(failure)[:160])
            log_error("Streaming the character voice failed: %s" % failure)
            reader.join()                                     # the rest of the message
            if error:
                raise error[0]
            if not all_pieces:
                return True
            audio = np.concatenate(all_pieces)
            if made["first_audio_s"] is None:                 # nothing heard yet: convert the whole message
                play.held, play.held_s = [], 0.0
                try:
                    out, osr = app.convert_character(audio, engine.RATE, rvc, job)
                except Exception:
                    log_error(traceback.format_exc())
                    out, osr = audio, engine.RATE
                if out is None or app.gen != gen:
                    return True
                pitch = rtts_filters.after_voice_restart(job, session.sr)   # (the message plays again from its start)
            else:                                             # part of it heard: the rest in the TTS voice
                app.post(app.on_convert_failed, rvc["voice"], str(failure))
                play.start(lambda: None)
                out, osr = audio[made["consumed"]:], engine.RATE
            if osr != session.sr:
                out = app.resample_linear(out, osr, session.sr)
            out = rtts_pitch.run(pitch, np.asarray(out, dtype=np.float32).reshape(-1))   # (carries on, then its rest)
            piece = np.clip(np.asarray(out, dtype=np.float32) * job["volume"], -1.0, 1.0)
            play.started = False
            play.held, play.held_s = [piece], len(piece) / float(session.sr)
            play.finish(tail_s, lambda: app.post(app.set_status, app.speaking_text()))
            return True
        _pitch_rest(pitch, job, play, started)
        play.finish(tail_s, started)
        app.post(app.show_char_info)
        _measure(app, made)
        return True
    finally:
        session.close(abort=True)                  # no-op when already closed
        if trace:
            trace.set(refills=play.refills, dry_ms=round(1000 * play.dry_s, 1), made_s=round(made["s"], 3),
                      char_ratio=round(app.char_ratio, 3) if app.char_ratio else None)
        rtts_filters.note(trace, job)
        _end_playback(app, job, play, trace)
        reader.join(5)


def _pitch_rest(pitch, job, play, on_start):
    """RPTTS 0.9.2, Output pitch: the message is complete, so the shifter's last ~40-50 ms of audio go out before the
    tail silence (nothing to do at 0 semitones)."""
    if pitch is None:
        return
    rest = pitch.flush()
    if len(rest):
        play.add(np.clip(rest * job["volume"], -1.0, 1.0).astype(np.float32), float("inf"), on_start)


def _end_playback(app, job, play, trace):
    """The message is made: with queueing on, its audio plays out in the background while the next message is
    made (job["handed_over"]; the diagnostics record is finished when it has played); else wait for it here."""
    played = job.get("on_played")

    def done():
        trace.mark("play_end")
        if played is not None:
            played()

    if PIPELINE:
        app.last_playback = play
        if play.handover(done):
            job["handed_over"] = True
            return
    play.close()
    trace.mark("play_end")


def _measure(app, made):
    """How fast messages are made once speech starts (seconds of speech per second): sizes the start buffer."""
    if made["first_at"] is None or made["last_at"] - made["first_at"] < 0.8:
        return
    ratio = (made["s"] - made["first_s"]) / (made["last_at"] - made["first_at"])
    app.char_ratio = ratio if app.char_ratio is None else 0.6 * app.char_ratio + 0.4 * ratio


def _finish_without_streaming(app, engine, job, rvc, play, reader, all_frames, error, made, sr, tail_s, failure,
                              log_error):
    """The character voice failed while streaming. Nothing heard yet: convert the whole message the old way.
    Part of it already heard: say the rest with the Orpheus voice, from where the character voice stopped."""
    log_error("Streaming the character voice failed: %s" % failure)
    reader.join()                                   # the rest of the message's sound codes
    if error:
        raise error[0]
    if not all_frames:
        return
    audio = engine.decode(all_frames)
    gen = job["gen"]
    if made["first_audio_s"] is None:                       # nothing heard yet
        play.held, play.held_s = [], 0.0
        try:
            # the whole-message conversion reports (and restarts) a stopped worker itself
            out, osr = app.convert_character(audio, engine.RATE, rvc, job)
        except Exception:
            log_error(traceback.format_exc())
            out, osr = audio, engine.RATE
        if out is None or app.gen != gen:
            return
        pitch = rtts_filters.after_voice_restart(job, sr)                 # (the message plays again from its start)
    else:
        app.post(app.on_convert_failed, rvc["voice"], str(failure))
        play.start(lambda: None)                            # anything converted and still held goes first
        out, osr = audio[made["consumed"]:], engine.RATE
        pitch = rtts_filters.after_voice(job, sr)                 # (carries on from the converted part)
    if osr != sr:
        out = app.resample_linear(out, osr, sr)
    out = rtts_pitch.run(pitch, np.asarray(out, dtype=np.float32).reshape(-1))   # RPTTS 0.9.2: Output pitch
    piece = np.clip(np.asarray(out, dtype=np.float32) * job["volume"], -1.0, 1.0)
    play.started = False
    play.held, play.held_s = [piece], len(piece) / float(sr)
    play.finish(tail_s, lambda: app.post(app.set_status, app.speaking_text()))
