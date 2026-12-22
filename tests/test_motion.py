from math import isclose

import pytest

from matrix.core.session import State
from matrix.ui.motion import MOTION, Motion


def run(m, seconds, step=0.02):
    for _ in range(round(seconds / step)):
        m.advance(step)


def test_continuous_state_changes_and_eased_return():
    m = Motion()
    run(m, 1)
    before = (m.scale, m.radii, m.light, m.flow, *m.angles)
    m.target(State.THINKING, False, 0)
    assert (m.scale, m.radii, m.light, m.flow, *m.angles) == before
    run(m, 0.5)
    rising = m.energy
    assert MOTION[State.IDLE].energy < rising < MOTION[State.THINKING].energy
    run(m, 2)
    assert m.energy > rising
    assert m.angles[0] > before[4] and m.angles[1] < before[5]
    assert m.radii[0] - m.radii[2] < before[1][0] - before[1][2]
    m.target(State.EXECUTING, False, 0)
    run(m, 2)
    assert m.radii[0] - m.radii[2] > before[1][0] - before[1][2]
    m.target(State.IDLE, False, 0)
    run(m, 0.1)
    assert m.energy > 0.5
    run(m, 6)
    assert m.energy == pytest.approx(MOTION[State.IDLE].energy, abs=0.001)


@pytest.mark.parametrize("state", list(MOTION))
def test_real_levels_only_and_smooth_decay(state):
    quiet, loud = Motion(), Motion()
    quiet.target(state, False, 0)
    loud.target(state, False, 5)
    run(quiet, 0.1)
    run(loud, 0.1)
    assert quiet.level == 0
    if state in (State.SPEAKING, State.LISTENING):
        assert 0 < loud.level < 1
        assert loud.scale > quiet.scale and loud.light > quiet.light
        assert loud.angles[0] > quiet.angles[0]
        assert loud.radii[0] > quiet.radii[0]
        previous = loud.level
        loud.target(state, False, float("nan"))
        run(loud, 0.1)
        assert 0 < loud.level < previous
    else:
        assert loud.level == 0
        assert loud.scale == quiet.scale and loud.radii == quiet.radii


def test_frozen_and_frame_rate_independent():
    fast, slow = Motion(), Motion()
    for m, dt in ((fast, 0.01), (slow, 0.05)):
        m.target(State.SPEAKING, False, 0.5)
        run(m, 1, dt)
    for name in ("energy", "level", "speed", "scale"):
        assert isclose(getattr(fast, name), getattr(slow, name), abs_tol=0.003)
    fast.target(State.SPEAKING, True, 1)
    snapshot = fast.scale, fast.light, fast.radii, *fast.angles
    run(fast, 5)
    assert (fast.scale, fast.light, fast.radii, *fast.angles) == snapshot
    assert fast.level == 0


def test_orbits_stay_ordered_and_inside_canvas():
    m = Motion()
    for state in MOTION:
        m.target(state, False, 1)
        for _ in range(120):
            m.advance(0.05)
            outer, middle, inner = m.radii
            assert 245 > outer > middle + 14 > inner + 30 > 155
            assert 0.85 < m.scale < 1.25


def test_no_synthetic_pulse_or_rotation_in_silent_speech():
    motion = Motion()
    motion.target(State.SPEAKING, False, 0)
    run(motion, 9)
    quiet = (motion.scale, motion.light, motion.flow, *motion.angles, *motion.radii)
    run(motion, 3)
    assert (
        motion.scale,
        motion.light,
        motion.flow,
        *motion.angles,
        *motion.radii,
    ) == pytest.approx(quiet, abs=0.00001)
    motion.target(State.SPEAKING, False, 0.55)
    run(motion, 0.1)
    assert motion.scale > quiet[0] and motion.flow > quiet[2]
