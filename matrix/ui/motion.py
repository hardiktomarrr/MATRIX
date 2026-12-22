"""One continuous, time-based motion model shared by the two projections of a session."""

from dataclasses import dataclass
from math import exp, isfinite, sin, tau

from matrix.core.session import State
from matrix.ui.theme import AMBER, BRIGHT, ERROR, GLOW, SOFT, TEXT


@dataclass(frozen=True, slots=True)
class Profile:
    accent: str
    speed: float  # degrees per second on the outer orbit
    breath: float  # seconds per breath
    depth: float
    energy: float
    spread: float


MOTION = {
    State.IDLE: Profile(BRIGHT, 3.8, 6.5, 0.035, 0.12, 0.0),
    State.LISTENING: Profile(GLOW, 8, 3.0, 0.055, 0.46, -0.32),
    State.THINKING: Profile(SOFT, 21, 3.8, 0.046, 0.73, -0.78),
    State.SPEAKING: Profile(TEXT, 12, 3.1, 0.0, 0.44, 0.18),
    State.EXECUTING: Profile(GLOW, 17, 2.6, 0.055, 0.64, 0.64),
    State.BLOCKED: Profile(AMBER, 2, 7, 0.014, 0.16, -0.64),
    State.ERROR: Profile(ERROR, 1, 5, 0.021, 0.23, -0.38),
}
MOTION[State.CONFIRMING] = MOTION[State.BLOCKED]
AUDIO_STATES = (State.LISTENING, State.SPEAKING)


def approach(current, target, dt, seconds):
    """Exponential smoothing independent of frame rate."""
    return current + (target - current) * (1 - exp(-dt / seconds))


class Motion:
    def __init__(self):
        self.state = State.IDLE
        self.reduced = False
        self.phase = 0.0
        self.flow = 0.0
        self.angles = [32.0, 149.0, 297.0]
        self.level = self.input_level = 0.0
        self._settle(MOTION[self.state])

    def _settle(self, profile):
        self.speed = profile.speed
        self.period = profile.breath
        self.depth = profile.depth
        self.energy = profile.energy
        self.spread = profile.spread
        self.speaking = float(self.state == State.SPEAKING)
        self.processing = float(self.state == State.EXECUTING)
        self.blocked = float(self.state == State.BLOCKED)
        self.error = float(self.state == State.ERROR)

    def target(self, state, reduced, level):
        self.state, self.reduced = state, reduced
        self.input_level = (
            min(1.0, max(0.0, level)) if state in AUDIO_STATES and isfinite(level) else 0.0
        )
        if reduced:
            self._settle(MOTION.get(state, MOTION[State.IDLE]))
            self.level = 0.0

    def advance(self, dt):
        if self.reduced:
            return
        # A long compositor stall or an inactive window must not skip whole orbits.
        dt = max(0.0, min(dt, 0.1))
        p = MOTION.get(self.state, MOTION[State.IDLE])
        ease = 0.68 if self.state == State.IDLE else 0.38
        self.level = approach(
            self.level, self.input_level, dt, 0.065 if self.input_level > self.level else 0.23
        )
        self.energy = approach(
            self.energy, p.energy, dt, 0.98 if self.state == State.THINKING else ease
        )
        self.speed = approach(self.speed, p.speed, dt, ease)
        self.period = approach(self.period, p.breath, dt, ease)
        self.depth = approach(self.depth, p.depth, dt, ease)
        self.spread = approach(self.spread, p.spread, dt, ease)
        self.speaking = approach(self.speaking, self.state == State.SPEAKING, dt, ease)
        self.processing = approach(self.processing, self.state == State.EXECUTING, dt, ease)
        self.blocked = approach(self.blocked, self.state == State.BLOCKED, dt, ease)
        self.error = approach(self.error, self.state == State.ERROR, dt, ease)
        # Fade out autonomous motion. During speech only PCM drives movement.
        activity = 1 - self.speaking
        self.phase += dt * activity * tau / self.period * (1 + 0.09 * sin(self.flow * 0.76))
        self.flow += dt * (activity * (0.33 + 0.73 * self.energy) + 1.4 * self.level)
        for i, factor in enumerate((1.0, -1.43, 1.91)):
            variation = 1 + 0.11 * sin(self.phase * 0.65 + 2.1 * i)
            speed = (self.speed * activity + 35 * self.level) * factor * variation
            self.angles[i] = (self.angles[i] + dt * speed) % 360

    @property
    def pulse(self):
        # Breath and task pulses only. No inferred speech rhythm or synthetic levels.
        return (
            0.76 * sin(self.phase)
            + 0.24 * sin(1.83 * self.phase - 0.6)
            + 0.19 * self.processing * sin(2.7 * self.phase)
        )

    @property
    def scale(self):
        return 0.984 + self.depth * self.pulse + 0.055 * self.energy + 0.125 * self.level

    @property
    def light(self):
        return min(1.0, self.energy + self.depth * self.pulse * 1.8 + 0.52 * self.level)

    @property
    def radii(self):
        wave = (1.0 + self.energy * 3.5) * self.pulse * (1 - self.speaking)
        gap = self.spread + 0.82 * self.level
        return (
            220 + gap * 12 + wave,
            185 + gap * 6 - wave * 0.57,
            149 + gap * 2.5 + wave * 0.78 + 7 * self.level,
        )
