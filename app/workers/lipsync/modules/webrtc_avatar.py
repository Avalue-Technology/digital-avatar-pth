# Copyright (C) 2026 Intel Corporation
# SPDX-License-Identifier: Apache-2.0

import asyncio
import numpy as np
import time
import json

from collections import deque
from openai import OpenAI
from queue import Empty
from threading import Event, Lock, Thread
from av import AudioFrame, VideoFrame

from modules.base.constants import CONSTANTS
from modules.base.logger import getLogger
from modules.base.tts import AudioState
from modules.base.webrtc import WebRTCStreamer
from modules.auto_voice import enqueue_audio_frame, install_audio_tracker

from modules.lipsync.wav2lip.wav2lip_avatar import Wav2lipAvatar
from modules.lipsync.musetalk.musetalk_avatar import MuseTalkAvatar
from modules.texttospeech.openaicompatible_tts import OpenAICompatibleTTSModule

AVATAR_MODELS = {
    "wav2lip": Wav2lipAvatar,
    "musetalk": MuseTalkAvatar,
}


class WebRTCAvatar(WebRTCStreamer):
    def __init__(
        self,
        avatar_id,
        configs,
        device,
        ws_manager=None,
        use_int8=False,
        frame_gen_plan=None,
    ):
        super().__init__()
        install_audio_tracker(self.audio_track)

        self.configs = configs
        configured_keepalive = self.configs.get(
            "webrtc_audio_keepalive_silence", False
        )
        if isinstance(configured_keepalive, str):
            configured_keepalive = configured_keepalive.strip().lower() in {
                "1",
                "true",
                "yes",
                "on",
            }
        self.audio_track.keepalive_silence = bool(configured_keepalive)
        getLogger(__name__).info(
            "WebRTC audio keepalive silence: %s (20 ms frames)",
            "enabled" if self.audio_track.keepalive_silence else "disabled",
        )
        self.history = []
        self.ws_manager = ws_manager
        self.session_id = avatar_id
        self.is_processing = False
        self.last_queue_check_time = 0
        self.queue_check_interval = 0.5  # Check every 500ms
        self.loop = None  # Event loop will be set when stream starts
        self._audio_dispatch_active = False
        self._last_audio_dispatch_time = 0.0
        self._audio_delay_buffer = deque()
        self._audio_delay_lock = Lock()
        self._av_sync_probe_cycle = 0
        self._av_sync_probe_input_at = None
        self._av_sync_probe_audio_at = None
        self._av_sync_probe_video_at = None
        self._av_sync_probe_summary_logged = False
        self._av_sync_probe_last_audio_at = None
        self._av_sync_probe_last_audible_audio_at = None
        self._av_sync_probe_last_talking_video_at = None
        self._av_sync_probe_playback_drained_at = None
        self._av_sync_probe_end_summary_logged = False
        self._av_sync_probe_video_is_talking = False
        self._av_sync_probe_video_segment = 0
        self._av_sync_probe_video_segment_started_at = None
        self._av_sync_probe_audio_chunks = 0
        self._av_sync_probe_audible_audio_chunks = 0
        self._av_sync_probe_audio_is_audible = False
        self._av_sync_probe_audio_segment = 0
        self._av_sync_probe_audio_segment_started_at = None
        self._av_sync_probe_audio_silence_chunks = 0
        self._video_frames_repeated = 0
        self._video_frames_discarded = 0

        configured_delay = self.configs.get("audio_video_sync_delay_ms", 300)
        try:
            configured_delay = float(configured_delay)
        except (TypeError, ValueError):
            getLogger(__name__).warning(
                "Invalid audio_video_sync_delay_ms=%r; using 300 ms",
                configured_delay,
            )
            configured_delay = 300.0
        self.audio_video_sync_delay_ms = max(0.0, min(configured_delay, 1000.0))
        self.audio_video_sync_delay_seconds = (
            self.audio_video_sync_delay_ms / 1000.0
        )

        avatar_type = self.configs.get("avatar_type", "wav2lip")
        avatar_cls = AVATAR_MODELS.get(avatar_type)
        if avatar_cls is None:
            getLogger().error(f"Lipsync model '{avatar_type}' not supported!")
            exit(1)
        self.avatar = avatar_cls(
            avatar_id=avatar_id,
            configs=configs,
            device=device,
            use_int8=use_int8,
            frame_gen_plan=frame_gen_plan,
        )

        self.tts = OpenAICompatibleTTSModule(
            message_queue=self.avatar.message_queue,
            audio_queue=self.avatar.audio_input_queue,
            batch_size=self.avatar.batch_size,
            configs=self.configs,
            url="",
        )

    def __del__(self):
        self.stop()

    def start(self):
        self.start_track(self.audio)
        self.start_track(self.video)

    def stop(self):
        self.stop_track(self.audio)
        self.stop_track(self.video)

    def start_track(self, track):
        super().start(track)

        if self.thread is None:
            self.thread_quit = Event()
            self.thread = Thread(
                target=self.stream,
                args=(
                    self.thread_quit,
                    asyncio.get_event_loop(),
                    self.video_track,
                    self.audio_track,
                ),
            )
            self.thread.start()

    def stop_track(self, track):
        super().stop(track)

        if self.thread is not None:
            self.thread_quit.set()
            self.thread.join()
            self.thread = None

    def sleep_track(self, track):
        if track:
            track.sleep(self.avatar.batch_size)

    def llm_clear_history(self):
        self.history = []

    def llm_stop_response(self):
        self.tts.stop()
        self.avatar.stop()
        with self._audio_delay_lock:
            self._audio_delay_buffer.clear()

    def _log_av_sync_probe_summary_locked(self):
        """Log sender-side A/V timing once both first frames are known."""
        if (
            self._av_sync_probe_summary_logged
            or self._av_sync_probe_input_at is None
            or self._av_sync_probe_audio_at is None
            or self._av_sync_probe_video_at is None
        ):
            return

        audio_after_input_ms = (
            self._av_sync_probe_audio_at - self._av_sync_probe_input_at
        ) * 1000.0
        video_after_input_ms = (
            self._av_sync_probe_video_at - self._av_sync_probe_input_at
        ) * 1000.0
        video_minus_audio_ms = (
            self._av_sync_probe_video_at - self._av_sync_probe_audio_at
        ) * 1000.0
        self._av_sync_probe_summary_logged = True
        getLogger(__name__).info(
            "AV-sync probe summary; cycle=%d, audio_after_input_ms=%.1f, "
            "video_after_input_ms=%.1f, video_minus_audio_ms=%.1f "
            "(positive means TALKING video was queued later)",
            self._av_sync_probe_cycle,
            audio_after_input_ms,
            video_after_input_ms,
            video_minus_audio_ms,
        )

    def _log_av_sync_end_summary_locked(self):
        """Log sender-side end timing once one processing cycle is complete."""
        if (
            self._av_sync_probe_end_summary_logged
            or self._av_sync_probe_input_at is None
        ):
            return

        self._av_sync_probe_end_summary_logged = True

        def after_input_ms(timestamp):
            if timestamp is None:
                return float("nan")
            return (timestamp - self._av_sync_probe_input_at) * 1000.0

        if (
            self._av_sync_probe_last_talking_video_at is not None
            and self._av_sync_probe_last_audible_audio_at is not None
        ):
            video_end_minus_audio_end_ms = (
                self._av_sync_probe_last_talking_video_at
                - self._av_sync_probe_last_audible_audio_at
            ) * 1000.0
        else:
            video_end_minus_audio_end_ms = float("nan")

        getLogger(__name__).info(
            "AV-sync end summary; cycle=%d, last_audio_after_input_ms=%.1f, "
            "last_audible_audio_after_input_ms=%.1f, "
            "last_TALKING_video_after_input_ms=%.1f, "
            "video_end_minus_audio_end_ms=%.1f "
            "(positive means TALKING video ended later), "
            "playback_drained_after_input_ms=%.1f, audio_chunks=%d, "
            "audible_audio_chunks=%d, audio_segments=%d, video_segments=%d",
            self._av_sync_probe_cycle,
            after_input_ms(self._av_sync_probe_last_audio_at),
            after_input_ms(self._av_sync_probe_last_audible_audio_at),
            after_input_ms(self._av_sync_probe_last_talking_video_at),
            video_end_minus_audio_end_ms,
            after_input_ms(self._av_sync_probe_playback_drained_at),
            self._av_sync_probe_audio_chunks,
            self._av_sync_probe_audible_audio_chunks,
            self._av_sync_probe_audio_segment,
            self._av_sync_probe_video_segment,
        )

    def echo(self, text, voice, model, speed, tts_url=None):
        if tts_url:
            self.tts.server_url = tts_url
        # Keep counting across overlapping requests; stats reset only once
        # the previous utterance finished (processing_complete reported).
        if not self.is_processing:
            self.avatar.reset_frame_stats()
        self._notify_status("processing_started")
        self.is_processing = True
        self.tts.speak(text, {"voice": voice, "model": model, "speed": speed})

    def start_answer_stream(
        self, stream_id, text, voice, model, speed, tts_url=None
    ):
        """Start one logical answer and enqueue its first spoken phrase."""
        if tts_url:
            self.tts.server_url = tts_url
        if not self.is_processing:
            self.avatar.reset_frame_stats()
        self._notify_status(
            "processing_started", {"stream_id": stream_id, "streaming": True}
        )
        self.is_processing = True
        self.tts.start_stream(
            stream_id,
            text,
            {"voice": voice, "model": model, "speed": speed},
        )

    def append_answer_stream(self, stream_id, text):
        """Append a phrase without terminating or restarting the avatar."""
        self.tts.append_stream(stream_id, text)

    def end_answer_stream(self, stream_id):
        """Close a logical answer after every queued phrase has been spoken."""
        self.tts.end_stream(stream_id)

    def process_audio(self, audio_data, metadata=None):
        """
        Process audio file data directly for lipsync streaming via WebRTC.

        Args:
            audio_data: Raw audio data (numpy array, 16kHz mono)
            metadata: Optional metadata for text overlay
        """
        # Convert audio data to chunks that match the expected audio frame size
        chunk_size = self.avatar.audio_chunk_size
        audio_chunks = []

        for i in range(0, len(audio_data), chunk_size):
            chunk = audio_data[i : i + chunk_size]
            if len(chunk) < chunk_size:
                # Pad the last chunk if necessary
                padded_chunk = np.zeros(chunk_size, dtype=np.float32)
                padded_chunk[: len(chunk)] = chunk
                chunk = padded_chunk
            audio_chunks.append(chunk)

        # Queue the audio chunks for processing. Keep counting across
        # overlapping requests; stats reset only once the previous utterance
        # finished (processing_complete reported).
        if not self.is_processing:
            self.avatar.reset_frame_stats()
        self._notify_status("processing_started")
        self.is_processing = True
        for chunk in audio_chunks:
            self.avatar.audio_input_queue.put((chunk, metadata))

        getLogger(__file__).info(
            f"Queued {len(audio_chunks)} audio chunks for processing"
        )

    @staticmethod
    def _make_audio_frame(samples):
        """Convert one float32 16 kHz chunk into an aiortc audio frame."""
        pcm = np.clip(np.asarray(samples), -1.0, 1.0)
        pcm = (pcm * 32767).astype(np.int16)
        frame = AudioFrame(format="s16", layout="mono", samples=pcm.shape[0])
        frame.planes[0].update(pcm.tobytes())
        frame.sample_rate = 16000
        return frame

    def audio_webrtc(self, signal_event, loop, audio_track):
        """Feed Wav2Lip immediately and delay only audible playback.

        Both paths advance on the same 20 ms clock.  The inference path sees
        each live TTS chunk immediately, while the browser audio track receives
        the same chunk after ``audio_video_sync_delay_ms``.  This compensates
        for CPU Wav2Lip latency without changing inference, frame queues, or
        TTS segmentation.
        """
        with self._audio_delay_lock:
            self._audio_delay_buffer.clear()
        next_tick = time.monotonic()
        was_active = False

        while not signal_event.is_set():
            now = time.monotonic()
            wait_time = next_tick - now
            if wait_time > 0 and signal_event.wait(wait_time):
                break

            tick_time = time.monotonic()
            if next_tick < tick_time - (CONSTANTS.AUDIO_PTIME * 3):
                next_tick = tick_time
            next_tick += CONSTANTS.AUDIO_PTIME

            received_source_audio = False
            try:
                audio_frame, metadata = self.avatar.audio_input_queue.get_nowait()
            except Empty:
                pass
            else:
                received_source_audio = True
                if not was_active:
                    with self._audio_delay_lock:
                        self._av_sync_probe_cycle += 1
                        probe_cycle = self._av_sync_probe_cycle
                        self._av_sync_probe_input_at = tick_time
                        self._av_sync_probe_audio_at = None
                        self._av_sync_probe_video_at = None
                        self._av_sync_probe_summary_logged = False
                        self._av_sync_probe_last_audio_at = None
                        self._av_sync_probe_last_audible_audio_at = None
                        self._av_sync_probe_last_talking_video_at = None
                        self._av_sync_probe_playback_drained_at = None
                        self._av_sync_probe_end_summary_logged = False
                        self._av_sync_probe_video_is_talking = False
                        self._av_sync_probe_video_segment = 0
                        self._av_sync_probe_video_segment_started_at = None
                        self._av_sync_probe_audio_chunks = 0
                        self._av_sync_probe_audible_audio_chunks = 0
                        self._av_sync_probe_audio_is_audible = False
                        self._av_sync_probe_audio_segment = 0
                        self._av_sync_probe_audio_segment_started_at = None
                        self._av_sync_probe_audio_silence_chunks = 0
                    getLogger(__name__).info(
                        "AV-sync input started; cycle=%d, source_queue=%d, "
                        "audio_delay_ms=%.0f",
                        probe_cycle,
                        self.avatar.audio_input_queue.qsize(),
                        self.audio_video_sync_delay_ms,
                    )
                    was_active = True

                # The lip-sync model sees current audio immediately.
                self.avatar.enqueue_inference_audio(audio_frame, metadata)

                # Only the browser's audible copy is delayed.
                play_at = tick_time + self.audio_video_sync_delay_seconds
                with self._audio_delay_lock:
                    self._audio_delay_buffer.append((play_at, audio_frame))

            delayed_audio_frame = None
            with self._audio_delay_lock:
                if (
                    self._audio_delay_buffer
                    and self._audio_delay_buffer[0][0] <= tick_time
                ):
                    _, delayed_audio_frame = self._audio_delay_buffer.popleft()
                delay_pending = bool(self._audio_delay_buffer)

            if delayed_audio_frame is not None:
                new_frame = self._make_audio_frame(delayed_audio_frame)
                asyncio.run_coroutine_threadsafe(
                    enqueue_audio_frame(audio_track, new_frame), loop
                )
                dispatch_time = time.monotonic()
                self._last_audio_dispatch_time = dispatch_time
                with self._audio_delay_lock:
                    self._av_sync_probe_last_audio_at = dispatch_time
                    self._av_sync_probe_audio_chunks += 1
                    audio_samples = np.asarray(delayed_audio_frame)
                    audio_peak = (
                        float(np.max(np.abs(audio_samples)))
                        if audio_samples.size
                        else 0.0
                    )
                    if audio_peak >= 1.0e-4:
                        self._av_sync_probe_last_audible_audio_at = dispatch_time
                        self._av_sync_probe_audible_audio_chunks += 1
                        self._av_sync_probe_audio_silence_chunks = 0
                        if not self._av_sync_probe_audio_is_audible:
                            self._av_sync_probe_audio_is_audible = True
                            self._av_sync_probe_audio_segment += 1
                            self._av_sync_probe_audio_segment_started_at = (
                                dispatch_time
                            )
                            getLogger(__name__).info(
                                "AV-sync audible audio started; cycle=%d, "
                                "segment=%d, after_input_ms=%.1f, peak=%.6f",
                                self._av_sync_probe_cycle,
                                self._av_sync_probe_audio_segment,
                                (
                                    dispatch_time
                                    - self._av_sync_probe_input_at
                                ) * 1000.0,
                                audio_peak,
                            )
                    elif self._av_sync_probe_audio_is_audible:
                        self._av_sync_probe_audio_silence_chunks += 1
                        if self._av_sync_probe_audio_silence_chunks >= 5:
                            audio_end_time = dispatch_time - (
                                (self._av_sync_probe_audio_silence_chunks - 1)
                                * CONSTANTS.AUDIO_PTIME
                            )
                            audio_segment_started_at = (
                                self._av_sync_probe_audio_segment_started_at
                            )
                            getLogger(__name__).info(
                                "AV-sync audible audio ended; cycle=%d, "
                                "segment=%d, after_input_ms=%.1f, "
                                "segment_duration_ms=%.1f",
                                self._av_sync_probe_cycle,
                                self._av_sync_probe_audio_segment,
                                (
                                    audio_end_time
                                    - self._av_sync_probe_input_at
                                ) * 1000.0,
                                (
                                    (
                                        audio_end_time
                                        - audio_segment_started_at
                                    ) * 1000.0
                                    if audio_segment_started_at is not None
                                    else float("nan")
                                ),
                            )
                            self._av_sync_probe_audio_is_audible = False
                            self._av_sync_probe_audio_segment_started_at = None
                            self._av_sync_probe_audio_silence_chunks = 0
                    if (
                        self._av_sync_probe_input_at is not None
                        and self._av_sync_probe_audio_at is None
                    ):
                        self._av_sync_probe_audio_at = dispatch_time
                        getLogger(__name__).info(
                            "AV-sync first delayed audio queued; cycle=%d, "
                            "after_input_ms=%.1f",
                            self._av_sync_probe_cycle,
                            (
                                dispatch_time - self._av_sync_probe_input_at
                            ) * 1000.0,
                        )
                        self._log_av_sync_probe_summary_locked()

            self._audio_dispatch_active = bool(
                received_source_audio or delay_pending
            )

            if (
                was_active
                and not received_source_audio
                and not delay_pending
            ):
                drained_time = time.monotonic()
                with self._audio_delay_lock:
                    self._av_sync_probe_playback_drained_at = drained_time
                    if self._av_sync_probe_audio_is_audible:
                        audio_end_time = (
                            self._av_sync_probe_last_audible_audio_at
                            or drained_time
                        )
                        audio_segment_started_at = (
                            self._av_sync_probe_audio_segment_started_at
                        )
                        getLogger(__name__).info(
                            "AV-sync audible audio ended; cycle=%d, "
                            "segment=%d, after_input_ms=%.1f, "
                            "segment_duration_ms=%.1f, reason=playback_drained",
                            self._av_sync_probe_cycle,
                            self._av_sync_probe_audio_segment,
                            (
                                audio_end_time
                                - self._av_sync_probe_input_at
                            ) * 1000.0,
                            (
                                (audio_end_time - audio_segment_started_at)
                                * 1000.0
                                if audio_segment_started_at is not None
                                else float("nan")
                            ),
                        )
                        self._av_sync_probe_audio_is_audible = False
                        self._av_sync_probe_audio_segment_started_at = None
                        self._av_sync_probe_audio_silence_chunks = 0
                getLogger(__name__).info(
                    "AV-sync playback drained; cycle=%d, "
                    "after_input_ms=%.1f, track_queue=%d",
                    self._av_sync_probe_cycle,
                    (
                        (drained_time - self._av_sync_probe_input_at) * 1000.0
                        if self._av_sync_probe_input_at is not None
                        else float("nan")
                    ),
                    audio_track.queue.qsize(),
                )
                was_active = False

            self._check_queue_status()

        with self._audio_delay_lock:
            self._audio_delay_buffer.clear()
        self._audio_dispatch_active = False

    def video_webrtc(self, signal_event, loop, video_track):
        """Drive video at 25 FPS, repeating the latest completed frame.

        CPU Wav2Lip on the affected machine delivers about 18 FPS.  Draining
        stale results and repeating the newest frame keeps the WebRTC clock
        stable instead of coupling video delivery to irregular inference.
        """
        latest_image = None
        latest_audio_frames = None
        next_send_time = time.monotonic()

        while not signal_event.is_set():
            received_new = False
            try:
                if latest_image is None:
                    video_frame, audio_frames = self.avatar.combined_frame_queue.get(
                        block=True, timeout=0.2
                    )
                    latest_image = video_frame
                    latest_audio_frames = audio_frames
                    received_new = True

                while True:
                    video_frame, audio_frames = (
                        self.avatar.combined_frame_queue.get_nowait()
                    )
                    if received_new:
                        self._video_frames_discarded += 1
                    latest_image = video_frame
                    latest_audio_frames = audio_frames
                    received_new = True
            except Empty:
                pass

            if latest_image is None:
                self._check_queue_status()
                continue

            now = time.monotonic()
            if next_send_time < now - (CONSTANTS.VIDEO_PTIME * 3):
                next_send_time = now
            delay = next_send_time - now
            if delay > 0 and signal_event.wait(delay):
                break

            if video_track.queue.qsize() <= 2:
                image = np.array(latest_image, copy=True)
                image[0, :] &= 0xFE
                new_frame = VideoFrame.from_ndarray(image, format="bgr24")
                asyncio.run_coroutine_threadsafe(
                    video_track.queue.put(new_frame), loop
                )
                is_talking = bool(latest_audio_frames) and any(
                    audio_frame[1] == AudioState.TALKING
                    for audio_frame in latest_audio_frames[:2]
                )
                video_dispatch_time = time.monotonic()
                with self._audio_delay_lock:
                    if is_talking:
                        self._av_sync_probe_last_talking_video_at = (
                            video_dispatch_time
                        )
                    if (
                        self._av_sync_probe_input_at is not None
                        and is_talking
                        and not self._av_sync_probe_video_is_talking
                    ):
                        self._av_sync_probe_video_segment += 1
                        self._av_sync_probe_video_segment_started_at = (
                            video_dispatch_time
                        )
                        getLogger(__name__).info(
                            "AV-sync TALKING video started; cycle=%d, "
                            "segment=%d, after_input_ms=%.1f",
                            self._av_sync_probe_cycle,
                            self._av_sync_probe_video_segment,
                            (
                                video_dispatch_time
                                - self._av_sync_probe_input_at
                            ) * 1000.0,
                        )
                    elif (
                        self._av_sync_probe_input_at is not None
                        and not is_talking
                        and self._av_sync_probe_video_is_talking
                    ):
                        segment_started_at = (
                            self._av_sync_probe_video_segment_started_at
                        )
                        getLogger(__name__).info(
                            "AV-sync TALKING video ended; cycle=%d, "
                            "segment=%d, after_input_ms=%.1f, "
                            "segment_duration_ms=%.1f",
                            self._av_sync_probe_cycle,
                            self._av_sync_probe_video_segment,
                            (
                                video_dispatch_time
                                - self._av_sync_probe_input_at
                            ) * 1000.0,
                            (
                                (video_dispatch_time - segment_started_at)
                                * 1000.0
                                if segment_started_at is not None
                                else float("nan")
                            ),
                        )
                        self._av_sync_probe_video_segment_started_at = None
                        if self._av_sync_probe_playback_drained_at is not None:
                            self._log_av_sync_end_summary_locked()
                    self._av_sync_probe_video_is_talking = is_talking

                    if received_new and is_talking:
                        if (
                            self._av_sync_probe_input_at is not None
                            and self._av_sync_probe_video_at is None
                        ):
                            self._av_sync_probe_video_at = video_dispatch_time
                            getLogger(__name__).info(
                                "AV-sync first TALKING video queued; cycle=%d, "
                                "after_input_ms=%.1f",
                                self._av_sync_probe_cycle,
                                (
                                    video_dispatch_time
                                    - self._av_sync_probe_input_at
                                ) * 1000.0,
                            )
                            self._log_av_sync_probe_summary_locked()
                if not received_new:
                    self._video_frames_repeated += 1

            next_send_time = max(
                next_send_time + CONSTANTS.VIDEO_PTIME,
                time.monotonic(),
            )
            self._check_queue_status()

    def _notify_status(self, status: str, extra: dict = None):
        """Send status update via WebSocket if manager is available."""
        if self.ws_manager and self.session_id and self.loop:
            try:
                message = json.dumps(
                    {
                        "type": "lipsync_status",
                        "status": status,
                        "timestamp": time.time(),
                        **(extra or {}),
                    }
                )
                asyncio.run_coroutine_threadsafe(
                    self.ws_manager.send_message(self.session_id, message), self.loop
                )
            except Exception as e:
                getLogger(__name__).debug(f"Failed to send WebSocket status: {e}")

    def _check_queue_status(self):
        """Check if all queues are empty and notify if processing is complete."""
        current_time = time.time()

        # Only check at intervals to avoid excessive checks
        if current_time - self.last_queue_check_time < self.queue_check_interval:
            return

        self.last_queue_check_time = current_time

        if not self.is_processing:
            return

        # Completion follows audible playback, not the continuously running
        # idle-video path.  pending_talk_chunks covers speech already inside
        # Wav2Lip while the bounded inference queue covers speech awaiting it.
        audio_empty = self.avatar.audio_input_queue.empty()
        inference_empty = self.avatar.inference_audio_queue.empty()
        message_empty = self.avatar.message_queue.empty()
        tts_idle = not self.tts.is_busy and not self.tts.stream_open
        talking_done = self.avatar.pending_talk_chunks == 0
        track_empty = self.audio_track.queue.qsize() == 0
        audio_quiet = (
            not self._audio_dispatch_active
            and (
                self._last_audio_dispatch_time == 0
                or time.monotonic() - self._last_audio_dispatch_time
                >= CONSTANTS.AUDIO_PTIME * 3
            )
        )

        if (
            audio_empty
            and inference_empty
            and message_empty
            and tts_idle
            and talking_done
            and track_empty
            and audio_quiet
        ):
            self.is_processing = False
            inferred = self.avatar.frames_inferred
            interpolated = self.avatar.frames_interpolated
            with self._audio_delay_lock:
                if not self._av_sync_probe_video_is_talking:
                    self._log_av_sync_end_summary_locked()
            self._notify_status(
                "processing_complete",
                {
                    "frames_total": inferred + interpolated,
                    "frames_inferred": inferred,
                    "frames_interpolated": interpolated,
                    "audio_chunks_dropped_for_lipsync": (
                        self.avatar.audio_chunks_dropped_for_lipsync
                    ),
                },
            )
            getLogger(__name__).info(
                f"Lipsync processing complete for session {self.session_id}: "
                f"{inferred + interpolated} frames total "
                f"({inferred} inferred, {interpolated} interpolated), "
                f"{self.avatar.audio_chunks_dropped_for_lipsync} stale "
                f"inference audio chunks dropped"
            )

    def stream(self, signal_event, loop=None, video_track=None, audio_track=None):
        self.loop = loop  # Store the event loop for use in _notify_status
        Thread(target=self.tts.inference, args=(signal_event,)).start()
        Thread(target=self.avatar.start, args=(signal_event,)).start()
        Thread(
            target=self.audio_webrtc,
            args=(signal_event, loop, audio_track),
        ).start()
        Thread(
            target=self.video_webrtc,
            args=(signal_event, loop, video_track),
        ).start()

        # text_to_speech() also creates the silent/background avatar frames.
        # Without an explicit clock that idle path is much faster than the
        # 25 FPS video track; video_webrtc then discards large runs of frames
        # and the avatar appears to jump or shake.  Pace fast/idle iterations
        # to the avatar clock, but add no sleep when Wav2Lip backpressure has
        # already made an iteration slower than the frame period.
        pipeline_period = CONSTANTS.VIDEO_PTIME * self.avatar.batch_size
        next_pipeline_time = time.monotonic()

        while not signal_event.is_set():
            self.avatar.text_to_speech()
            self._check_queue_status()

            next_pipeline_time += pipeline_period
            now = time.monotonic()
            if next_pipeline_time < now - pipeline_period:
                next_pipeline_time = now
            delay = next_pipeline_time - now
            if delay > 0:
                signal_event.wait(delay)
