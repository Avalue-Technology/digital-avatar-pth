# Copyright (C) 2026 Intel Corporation
# SPDX-License-Identifier: Apache-2.0

from queue import Empty
from threading import Lock
import time

import numpy as np
import requests
import soxr

from modules.base.logger import getLogger
from modules.base.tts import TTSModule, AudioState
from modules.texttospeech.speech_text import normalize_for_speech


class OpenAICompatibleTTSModule(TTSModule):
    """OpenAI-compatible TTS with logical multi-phrase answer streams.

    A long LLM answer is synthesized as several short local TTS requests, but
    all phrases are queued as one avatar utterance. Only ``end_stream`` adds
    the final silence marker, so phrase boundaries do not repeatedly restart
    the Wav2Lip/NPU pipeline.
    """

    _STREAM_ACTION = "_lipsync_stream_action"
    _STREAM_ID = "_lipsync_stream_id"
    _GENERATION = "_tts_generation"

    def __init__(self, message_queue, audio_queue, url, batch_size=16, configs=None):
        super().__init__(message_queue, audio_queue, batch_size)

        self.configs = configs or {}
        self.server_url = url
        self._state_lock = Lock()
        self._generation = 0
        self._active_stream_id = None
        self._signal_event = None
        self.is_busy = False
        self.stream_open = False

        # Bound queued PCM to avoid unbounded memory use on very long answers.
        # Thirty seconds also lets a complete <=80-character phrase enter the
        # queue before the TTS thread starts synthesizing the next phrase.
        frames_per_second = self.sample_rate // self.chunk_size
        self.max_audio_queue_frames = max(batch_size * 8, frames_per_second * 30)

    def _current_generation(self):
        with self._state_lock:
            return self._generation

    def _generation_is_current(self, generation):
        with self._state_lock:
            return generation == self._generation

    def openai_compatible_tts(self, message, voice, model, speed, generation):
        speech = normalize_for_speech(message, voice)
        getLogger("TTS").info(f"SPEECH_TEXT profile={speech.profile} rules={speech.rules} unknown_terms={speech.unknown_terms}")
        req = {
            "model": model,
            "input": speech.spoken,
            "voice": voice,
            "stream": True,
            "response_format": "pcm",
            "download_format": "wav",
            "speed": speed,
            "return_download_link": False,
            "normalization_options": {
                "normalize": True,
                "unit_normalization": False,
                "url_normalization": True,
                "email_normalization": True,
                "optional_pluralization_normalization": True,
                "phone_normalization": True,
            },
        }
        getLogger("TTS").info(req)

        try:
            with requests.post(
                f"{self.server_url}/audio/speech",
                json=req,
                stream=True,
                headers={"content-type": "application/json"},
                timeout=(5, 60),
            ) as res:
                if res.status_code != 200:
                    getLogger("TTS").error(
                        "TTS request failed with status code %s: %s",
                        res.status_code,
                        res.text,
                    )
                    return

                for chunk in res.iter_content(chunk_size=9600):
                    if not self._generation_is_current(generation):
                        return
                    if chunk and self.state == AudioState.RUNNING:
                        yield chunk

        except requests.RequestException as exc:
            getLogger("TTS").error("TTS request error: %s", exc)

    def speak(self, message, metadata=None):
        """Legacy one-request utterance used by the existing echo endpoint."""
        metadata = dict(metadata or {})
        getLogger("TTS").info("%s %s", message, metadata)
        if message:
            metadata[self._GENERATION] = self._current_generation()
            self.message_queue.put((message, metadata))

    def start_stream(self, stream_id, message, metadata=None):
        metadata = dict(metadata or {})
        with self._state_lock:
            generation = self._generation
            self._active_stream_id = stream_id
            self.stream_open = True
        metadata.update(
            {
                self._STREAM_ACTION: "start",
                self._STREAM_ID: stream_id,
                self._GENERATION: generation,
            }
        )
        self.message_queue.put((message, metadata))

    def append_stream(self, stream_id, message):
        if not message:
            return
        with self._state_lock:
            if not self.stream_open or self._active_stream_id != stream_id:
                getLogger("TTS").warning(
                    "Ignoring append for inactive answer stream %s", stream_id
                )
                return
            generation = self._generation
        self.message_queue.put(
            (
                message,
                {
                    self._STREAM_ACTION: "append",
                    self._STREAM_ID: stream_id,
                    self._GENERATION: generation,
                },
            )
        )

    def end_stream(self, stream_id):
        with self._state_lock:
            if not self.stream_open or self._active_stream_id != stream_id:
                getLogger("TTS").warning(
                    "Ignoring end for inactive answer stream %s", stream_id
                )
                return
            generation = self._generation
        self.message_queue.put(
            (
                "",
                {
                    self._STREAM_ACTION: "end",
                    self._STREAM_ID: stream_id,
                    self._GENERATION: generation,
                },
            )
        )

    def stop(self):
        # Incrementing the generation also makes an in-flight HTTP stream stop
        # enqueueing PCM as soon as its next network chunk arrives.
        with self._state_lock:
            self._generation += 1
            self._active_stream_id = None
            self.stream_open = False
        with self.message_queue.mutex:
            self.message_queue.queue.clear()

    def inference(self, signal_event):
        self._signal_event = signal_event
        current_stream_id = None
        current_stream_metadata = None

        while not signal_event.is_set():
            try:
                message, metadata = self.message_queue.get(block=True, timeout=1)
            except Empty:
                continue

            generation = metadata.get(self._GENERATION, self._current_generation())
            if not self._generation_is_current(generation):
                continue

            action = metadata.get(self._STREAM_ACTION)
            stream_id = metadata.get(self._STREAM_ID)

            try:
                if action == "start":
                    if current_stream_id is not None:
                        getLogger("TTS").warning(
                            "Answer stream %s replaced before end", current_stream_id
                        )
                        self._queue_end_marker(current_stream_metadata, generation)

                    current_stream_id = stream_id
                    current_stream_metadata = {
                        "voice": metadata.get("voice"),
                        "model": metadata.get("model"),
                        "speed": metadata.get("speed"),
                        "stream_id": stream_id,
                    }
                    getLogger("TTS").info("Answer stream started: %s", stream_id)
                    self._synthesize_segment(
                        message, current_stream_metadata, generation
                    )

                elif action == "append":
                    if stream_id != current_stream_id:
                        getLogger("TTS").warning(
                            "Ignoring out-of-order append for answer stream %s",
                            stream_id,
                        )
                        continue
                    self._synthesize_segment(
                        message, current_stream_metadata, generation
                    )

                elif action == "end":
                    if stream_id != current_stream_id:
                        getLogger("TTS").warning(
                            "Ignoring out-of-order end for answer stream %s", stream_id
                        )
                        continue
                    self._queue_end_marker(current_stream_metadata, generation)
                    getLogger("TTS").info("Answer stream ended: %s", stream_id)
                    current_stream_id = None
                    current_stream_metadata = None
                    with self._state_lock:
                        if self._active_stream_id == stream_id:
                            self._active_stream_id = None
                            self.stream_open = False

                else:
                    voice = metadata.get("voice") or "af_heart"
                    model = metadata.get("model") or "kokoro"
                    speed = metadata.get("speed") or "1.0"
                    utterance_metadata = dict(metadata)
                    utterance_metadata["message"] = message
                    self.is_busy = True
                    try:
                        self.stream_tts(
                            self.openai_compatible_tts(
                                message, voice, model, speed, generation
                            ),
                            utterance_metadata,
                            generation,
                            end_of_utterance=True,
                        )
                    finally:
                        self.is_busy = False

                self.state = AudioState.RUNNING
            except Exception:
                getLogger("TTS").exception("TTS inference failed")

    def _synthesize_segment(self, message, stream_metadata, generation):
        if not message or not self._generation_is_current(generation):
            return

        voice = stream_metadata.get("voice") or "af_heart"
        model = stream_metadata.get("model") or "kokoro"
        speed = stream_metadata.get("speed") or "1.0"
        metadata = dict(stream_metadata)
        metadata["message"] = message

        self.is_busy = True
        try:
            self.stream_tts(
                self.openai_compatible_tts(
                    message, voice, model, speed, generation
                ),
                metadata,
                generation,
                end_of_utterance=False,
            )
        finally:
            self.is_busy = False

    def _queue_audio(self, frame, metadata, generation):
        while self.audio_queue.qsize() >= self.max_audio_queue_frames:
            if (
                not self._generation_is_current(generation)
                or (self._signal_event and self._signal_event.is_set())
            ):
                return False
            time.sleep(0.01)

        if (
            not self._generation_is_current(generation)
            or (self._signal_event and self._signal_event.is_set())
        ):
            return False
        self.audio_queue.put((frame, metadata))
        return True

    def _queue_end_marker(self, metadata, generation):
        if metadata is None:
            metadata = {}
        self._queue_audio(
            np.zeros(self.chunk_size, dtype=np.float32), metadata, generation
        )

    def stream_tts(
        self, audio_frame, metadata, generation=None, end_of_utterance=True
    ):
        """Convert one TTS segment to 16 kHz frames and enqueue it atomically.

        The complete short segment is prepared before its first frame is
        exposed. That small prebuffer prevents network burst gaps from
        starving the avatar at speech start. A stream segment deliberately
        has no end marker; the logical answer adds exactly one at ``end``.
        """
        if generation is None:
            generation = self._current_generation()

        resampler = soxr.ResampleStream(
            24000, self.sample_rate, 1, dtype="float32", quality="HQ"
        )
        byte_carry = b""
        sample_carry = np.empty(0, dtype=np.float32)
        received_samples = 0
        ready_frames = []
        started = time.monotonic()

        def collect_ready(samples):
            nonlocal sample_carry
            if samples.size:
                sample_carry = np.concatenate((sample_carry, samples))
            ready = sample_carry.size // self.chunk_size
            for index in range(ready):
                start = index * self.chunk_size
                ready_frames.append(
                    sample_carry[start : start + self.chunk_size].copy()
                )
            sample_carry = sample_carry[ready * self.chunk_size :].copy()

        for chunk in audio_frame:
            if not chunk or not self._generation_is_current(generation):
                continue
            data = byte_carry + chunk
            complete = len(data) & ~1
            byte_carry = data[complete:]
            if not complete:
                continue
            samples = np.frombuffer(data[:complete], dtype="<i2").astype(np.float32)
            received_samples += samples.size
            samples /= 32768.0
            collect_ready(resampler.resample_chunk(samples, last=False))

        if not self._generation_is_current(generation):
            return
        if byte_carry:
            getLogger("TTS").error("Streaming TTS ended with an incomplete PCM sample")
        if not received_samples:
            getLogger("TTS").warning("TTS returned no PCM audio data")
            return

        collect_ready(
            resampler.resample_chunk(np.empty(0, dtype=np.float32), last=True)
        )
        if sample_carry.size:
            ready_frames.append(
                np.pad(sample_carry, (0, self.chunk_size - sample_carry.size))
            )

        getLogger("TTS").info(
            "TTS segment ready: chars=%s frames=%s audio=%.2f s synth=%.3f s",
            len(metadata.get("message", "")),
            len(ready_frames),
            len(ready_frames) * self.chunk_size / self.sample_rate,
            time.monotonic() - started,
        )

        for frame in ready_frames:
            if not self._queue_audio(frame, metadata, generation):
                return

        if end_of_utterance:
            self._queue_end_marker(metadata, generation)
