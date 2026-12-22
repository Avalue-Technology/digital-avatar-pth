# Copyright (C) 2026 Intel Corporation
# SPDX-License-Identifier: Apache-2.0

import time
import asyncio

from threading import Event, Thread
from typing import Optional, Set, Union
from av import AudioFrame
from av.frame import Frame
from av.packet import Packet
from aiortc import MediaStreamTrack

from .constants import CONSTANTS
from .logger import getLogger

# Reference:
# https://github.com/aiortc/aiortc/blob/main/src/aiortc/mediastreams.py
# https://github.com/aiortc/aiortc/blob/main/src/aiortc/contrib/media.py


class AudioTrack(MediaStreamTrack):
    start_time: float
    timestamp: int

    def __init__(self):
        super().__init__()
        self.queue = asyncio.Queue()
        self.frame_count = 0
        self.kind = "audio"
        self._last_audio_return = None
        self.keepalive_silence = False
        self._keepalive_active = False
        self._keepalive_reported = False
        self._keepalive_started_at = None
        self._keepalive_frames = 0
        self._keepalive_total_frames = 0
        self._keepalive_next_deadline = None
        self._keepalive_deadline_rebases = 0
        self._keepalive_skipped_rtp_ticks = 0
        self._keepalive_max_late_ms = 0.0
        self._keepalive_last_rebase_log = None
        self._keepalive_cycle_rebases_start = 0
        self._keepalive_cycle_skips_start = 0

    @staticmethod
    def _make_silent_frame():
        samples = int(CONSTANTS.AUDIO_PTIME * CONSTANTS.AUDIO_SAMPLE_RATE)
        frame = AudioFrame(format="s16", layout="mono", samples=samples)
        frame.planes[0].update(bytes(samples * 2))
        frame.sample_rate = CONSTANTS.AUDIO_SAMPLE_RATE
        return frame

    async def _recv_keepalive_frame(self):
        """Return one audio frame on a single absolute monotonic schedule.

        Real TTS audio and generated silence share the same deadline.  Small
        event-loop jitter is recovered by the following interval.  A larger
        delay rebases the next deadline and advances the RTP timestamp instead
        of draining queued TTS frames in a burst.
        """
        now = time.monotonic()
        deadline = self._keepalive_next_deadline
        if deadline is None:
            deadline = now

        is_silent = False
        queue_wait_started = now
        timeout = max(0.0, deadline - now)
        if timeout > 0:
            try:
                frame = await asyncio.wait_for(
                    self.queue.get(), timeout=timeout
                )
            except asyncio.TimeoutError:
                frame = self._make_silent_frame()
                is_silent = True
        else:
            try:
                frame = self.queue.get_nowait()
            except asyncio.QueueEmpty:
                frame = self._make_silent_frame()
                is_silent = True
        queue_wait = time.monotonic() - queue_wait_started

        remaining = deadline - time.monotonic()
        if remaining > 0:
            await asyncio.sleep(remaining)

        delivered_at = time.monotonic()
        late = max(0.0, delivered_at - deadline)
        self._keepalive_max_late_ms = max(
            self._keepalive_max_late_ms, late * 1000.0
        )

        skipped_rtp_ticks = 0
        rebase_threshold = CONSTANTS.AUDIO_PTIME / 2.0
        if late > rebase_threshold:
            skipped_rtp_ticks = int(late // CONSTANTS.AUDIO_PTIME)
            self._keepalive_next_deadline = (
                delivered_at + CONSTANTS.AUDIO_PTIME
            )
            self._keepalive_deadline_rebases += 1
            self._keepalive_skipped_rtp_ticks += skipped_rtp_ticks

            should_log = (
                skipped_rtp_ticks > 0
                or self._keepalive_last_rebase_log is None
                or delivered_at - self._keepalive_last_rebase_log >= 10.0
            )
            if should_log:
                getLogger("WebRTC audio").warning(
                    "Audio keepalive deadline rebased; late_ms=%.1f, "
                    "skipped_rtp_ticks=%s, queued_frames=%s, rebases=%s",
                    late * 1000.0,
                    skipped_rtp_ticks,
                    self.queue.qsize(),
                    self._keepalive_deadline_rebases,
                )
                self._keepalive_last_rebase_log = delivered_at
        else:
            self._keepalive_next_deadline = (
                deadline + CONSTANTS.AUDIO_PTIME
            )

        return (
            frame,
            is_silent,
            queue_wait,
            skipped_rtp_ticks,
        )

    def _update_keepalive_state(self, is_silent, now):
        if is_silent:
            if not self._keepalive_active:
                self._keepalive_active = True
                self._keepalive_reported = False
                self._keepalive_started_at = now
                self._keepalive_frames = 0
                self._keepalive_cycle_rebases_start = (
                    self._keepalive_deadline_rebases
                )
                self._keepalive_cycle_skips_start = (
                    self._keepalive_skipped_rtp_ticks
                )
            self._keepalive_frames += 1
            self._keepalive_total_frames += 1
            if self._keepalive_frames == 5:
                self._keepalive_reported = True
                getLogger("WebRTC audio").info(
                    "Audio keepalive silence started; frame_count=%s, "
                    "total_silent_frames=%s",
                    self.frame_count,
                    self._keepalive_total_frames,
                )
            return

        if self._keepalive_active and self._keepalive_reported:
            idle_ms = (now - self._keepalive_started_at) * 1000.0
            cycle_rebases = (
                self._keepalive_deadline_rebases
                - self._keepalive_cycle_rebases_start
            )
            cycle_skips = (
                self._keepalive_skipped_rtp_ticks
                - self._keepalive_cycle_skips_start
            )
            rtp_ms = (
                (self._keepalive_frames + cycle_skips)
                * CONSTANTS.AUDIO_PTIME
                * 1000.0
            )
            getLogger("WebRTC audio").info(
                "Audio keepalive silence ended; silent_frames=%s, "
                "idle_ms=%.0f, rtp_ms=%.0f, clock_error_ms=%.1f, "
                "deadline_rebases=%s, skipped_rtp_ticks=%s, "
                "max_late_ms=%.1f, frame_count=%s",
                self._keepalive_frames,
                idle_ms,
                rtp_ms,
                idle_ms - rtp_ms,
                cycle_rebases,
                cycle_skips,
                self._keepalive_max_late_ms,
                self.frame_count,
            )
        self._keepalive_active = False
        self._keepalive_reported = False
        self._keepalive_started_at = None
        self._keepalive_frames = 0

    async def recv(self) -> Union[Frame, Packet]:
        recv_started = time.monotonic()
        is_keepalive_frame = False
        skipped_rtp_ticks = 0
        if self.keepalive_silence:
            (
                frame,
                is_keepalive_frame,
                queue_wait,
                skipped_rtp_ticks,
            ) = await self._recv_keepalive_frame()
        else:
            frame = await self.queue.get()
            queue_wait = time.monotonic() - recv_started

        if self.readyState != "live":
            raise Exception

        if self.keepalive_silence:
            self._update_keepalive_state(
                is_keepalive_frame, time.monotonic()
            )

        # If the producer starved, the old absolute schedule is already in the
        # past. Rebase the current frame to "now" so the sender resumes at one
        # 20 ms frame per 20 ms instead of draining the new batch in a burst.
        if (
            not self.keepalive_silence
            and queue_wait >= 0.03
            and hasattr(self, "timestamp")
        ):
            self.start_time = time.time() - (
                (self.frame_count + 1) * CONSTANTS.AUDIO_PTIME
            )

        if hasattr(self, "timestamp"):
            timestamp_step = int(
                CONSTANTS.AUDIO_PTIME * CONSTANTS.AUDIO_SAMPLE_RATE
            )
            self.timestamp += timestamp_step * (1 + skipped_rtp_ticks)
            self.frame_count += 1
            if not self.keepalive_silence:
                wait = (
                    self.start_time
                    + self.frame_count * CONSTANTS.AUDIO_PTIME
                    - time.time()
                )
                if wait > 0:
                    await asyncio.sleep(wait)
        else:
            self.start_time = time.time()
            self.timestamp = 0

        frame.pts = self.timestamp
        frame.time_base = CONSTANTS.AUDIO_TIME_BASE

        now = time.monotonic()
        delivery_gap = (
            None if self._last_audio_return is None
            else now - self._last_audio_return
        )
        if delivery_gap is not None and delivery_gap >= 0.035:
            getLogger("WebRTC audio").warning(
                "Audio sender gap: delivery_ms=%.0f queue_wait_ms=%.0f "
                "queued_frames=%s frame_count=%s",
                delivery_gap * 1000, queue_wait * 1000,
                self.queue.qsize(), self.frame_count,
            )
        self._last_audio_return = now
        return frame


class VideoTrack(MediaStreamTrack):
    start_time: float
    timestamp: int

    def __init__(self):
        super().__init__()
        self.queue = asyncio.Queue()
        self.frame_count = 0
        self.kind = "video"

    async def recv(self) -> Union[Frame, Packet]:
        frame = await self.queue.get()

        if self.readyState != "live":
            raise Exception

        if hasattr(self, "timestamp"):
            self.timestamp += int(CONSTANTS.VIDEO_PTIME * CONSTANTS.VIDEO_CLOCK_RATE)
            self.frame_count += 1
            wait = (
                self.start_time + self.frame_count * CONSTANTS.VIDEO_PTIME - time.time()
            )
            if wait > 0:
                await asyncio.sleep(wait)
        else:
            self.start_time = time.time()
            self.timestamp = 0

        frame.pts = self.timestamp
        frame.time_base = CONSTANTS.VIDEO_TIME_BASE

        return frame

    def sleep(self, batch_size) -> None:
        excess = self.queue.qsize() - int(1.5 * batch_size)
        if excess > 0:
            time.sleep(excess * CONSTANTS.VIDEO_PTIME)


class WebRTCStreamer:
    def __init__(self):
        self.thread: Optional[Thread] = None
        self.thread_quit: Optional[Event] = None

        self.started: Set[MediaStreamTrack] = set()

        self.audio_track = AudioTrack()
        self.video_track = VideoTrack()

    @property
    def audio(self) -> MediaStreamTrack:
        return self.audio_track

    @property
    def video(self) -> MediaStreamTrack:
        return self.video_track

    def get_av_tracks(self):
        return self.audio_track, self.video_track

    def start(self, track: Union[AudioTrack, VideoTrack]) -> None:
        self.started.add(track)

    def stop(self, track: Union[AudioTrack, VideoTrack]) -> None:
        self.started.discard(track)
