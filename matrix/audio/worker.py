"""Private, persistent CPU inference process. Only the voice thread owns its pipes."""

import json
import os
import select
import struct
import subprocess
import sys
from time import monotonic

from matrix.audio.engines import LocalEngine, Speech, voice_dir

HEADER = struct.Struct("!II")
MAX_PCM = 48000 * 4 * 45


def serve():
    # Native libraries may print diagnostics. Keep both those and reply text out of logs.
    pipe = os.fdopen(os.dup(sys.stdout.fileno()), "wb")
    os.dup2(sys.stderr.fileno(), sys.stdout.fileno())
    engine = LocalEngine(
        sys.argv[1], voice_dir(), sys.argv[2], min(3, len(os.sched_getaffinity(0)))
    )
    for line in sys.stdin.buffer:
        text, speed = json.loads(line)
        chunk = engine.synthesize(text, speed)
        pipe.write(HEADER.pack(chunk.rate, len(chunk.pcm)))
        pipe.write(chunk.pcm)
        pipe.flush()


class EngineManager:
    """Serialize native model loads and recover from native crashes without freezing Qt."""

    process = None
    identity = None

    def synthesize(self, profile, text, cancelled):
        identity = profile.engine, profile.speaker
        if not self.process or self.identity != identity:
            self.close()
            self.process = subprocess.Popen(
                [sys.executable, "-m", "matrix.audio.worker", *identity],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                bufsize=0,
                env={**os.environ, "OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "3"},
            )
            self.identity = identity
        process = self.process
        line = json.dumps([text, profile.speed]).encode() + b"\n"
        if process.stdin.write(line) != len(line):
            raise OSError("Short request")
        deadline = monotonic() + 45

        def read(size):
            data = bytearray()
            while len(data) < size:
                if cancelled.is_set() or monotonic() > deadline:
                    raise TimeoutError
                if select.select([process.stdout], [], [], 0.04)[0]:
                    block = process.stdout.read(size - len(data))
                    if not block:
                        raise OSError("Voice worker exited")
                    data.extend(block)
            return bytes(data)

        rate, size = HEADER.unpack(read(HEADER.size))
        if not 8000 <= rate <= 48000 or size % 4 or not 0 < size <= MAX_PCM:
            raise ValueError("Invalid voice output")
        return Speech(read(size), rate)

    def close(self):
        proc, self.process = self.process, None
        if proc is not None:
            proc.stdin.close()
            proc.stdout.close()
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=0.5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()


if __name__ == "__main__":
    serve()
