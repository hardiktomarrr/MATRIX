"""Blocking PortAudio writes on a dedicated playback thread, never the GUI thread."""


def play(chunk, cancelled, paused, emit):
    import numpy as np
    import sounddevice as sd

    rate = chunk.rate
    data = np.frombuffer(chunk.pcm, dtype=np.float32)
    try:
        sd.check_output_settings(channels=1, samplerate=rate, dtype="float32")
    except sd.PortAudioError:
        import soxr

        rate = int(sd.query_devices(kind="output")["default_samplerate"])
        data = soxr.resample(data, chunk.rate, rate)
    if cancelled.is_set():
        return
    block = rate // 40
    stream = sd.RawOutputStream(
        samplerate=rate, channels=1, dtype="float32", blocksize=block, latency="low"
    )
    try:
        stream.start()
        for start in range(0, len(data), block):
            if cancelled.is_set():
                return
            if paused.is_set():
                stream.stop()
                while paused.is_set():
                    if cancelled.wait(0.02):
                        return
                stream.start()
            samples = data[start : start + block]
            stream.write(samples)
            emit(min(1.0, 6 * float(np.sqrt(np.mean(samples * samples)))))
        stream.stop()
    finally:
        if stream.active:
            stream.abort()
        stream.close()
