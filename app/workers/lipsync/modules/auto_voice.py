"""One-turn voice playback accounting, separate from TTS text normalization.

Speech frames are tracked until AudioTrack.recv hands them to the RTP sender.
The browser separately waits for received audio to fall quiet; this endpoint
does not claim that RTP handoff alone means the physical speaker is finished.
"""
import asyncio


def install_audio_tracker(track):
    if hasattr(track, "_auto_voice_pending"):
        return
    track._auto_voice_pending = set()
    track._auto_voice_enqueued = 0
    track._auto_voice_delivered = 0
    track._auto_voice_discarded = 0
    original_recv = track.recv

    async def tracked_recv():
        frame = await original_recv()
        key = id(frame)
        if key in track._auto_voice_pending:
            track._auto_voice_pending.discard(key)
            track._auto_voice_delivered += 1
        return frame

    track.recv = tracked_recv


async def enqueue_audio_frame(track, frame, state="TALKING"):
    # Delayed-playback invokes this only for actual TTS frames; the combined
    # A/V path passes its explicit enum to exclude continuously emitted silence.
    speaking = getattr(state, "name", state) == "TALKING"
    if speaking:
        track._auto_voice_pending.add(id(frame))
        track._auto_voice_enqueued += 1
    try:
        await track.queue.put(frame)
    except BaseException:
        if speaking:
            track._auto_voice_pending.discard(id(frame))
            track._auto_voice_discarded += 1
        raise


def playback_snapshot(avatar):
    track = avatar.audio_track
    tts = avatar.tts
    pipeline = avatar.avatar
    supported = all((hasattr(track, "_auto_voice_pending"),
                     hasattr(tts, "is_busy"), hasattr(tts, "stream_open"),
                     hasattr(pipeline, "pending_talk_chunks")))
    pending = len(getattr(track, "_auto_voice_pending", ()))
    delay_pending = 0
    if hasattr(avatar, "_audio_delay_buffer"):
        with avatar._audio_delay_lock:
            delay_pending = len(avatar._audio_delay_buffer)
    inference_queue = getattr(pipeline, "inference_audio_queue", None)
    inference_pending = inference_queue.qsize() if inference_queue is not None else 0
    idle = supported and not any((avatar.is_processing, tts.is_busy, tts.stream_open,
                                  pipeline.pending_talk_chunks, pending, delay_pending,
                                  inference_pending, getattr(avatar, "_audio_dispatch_active", False),
                                  not pipeline.message_queue.empty(),
                                  not pipeline.audio_input_queue.empty()))
    return {"supported": supported, "idle": bool(idle), "pending_audio": pending,
            "pending_delay": delay_pending, "pending_inference": inference_pending,
            "enqueued": getattr(track, "_auto_voice_enqueued", 0),
            "delivered": getattr(track, "_auto_voice_delivered", 0),
            "discarded": getattr(track, "_auto_voice_discarded", 0)}


def attach_auto_voice_routes(app, avatars):
    from fastapi import HTTPException

    @app.get("/v1/lipsync/auto-voice/{session_id}")
    async def status(session_id: str):
        if session_id not in avatars:
            raise HTTPException(status_code=404, detail="Avatar session not found")
        return playback_snapshot(avatars[session_id])

    @app.post("/v1/lipsync/auto-voice/{session_id}/cancel")
    async def cancel(session_id: str):
        if session_id not in avatars:
            raise HTTPException(status_code=404, detail="Avatar session not found")
        avatar = avatars[session_id]
        avatar.llm_stop_response()
        track = avatar.audio_track
        # Clear frames already queued for RTP, in addition to the existing stop.
        while True:
            try:
                frame = track.queue.get_nowait()
                if id(frame) in getattr(track, "_auto_voice_pending", ()):
                    track._auto_voice_pending.discard(id(frame))
                    track._auto_voice_discarded += 1
            except asyncio.QueueEmpty:
                break
        return {"status": "success"}
