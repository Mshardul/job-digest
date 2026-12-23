from __future__ import annotations

import random
import re
import statistics
import string

import pytest

from job_digest.wingman.humanizer import (
    PROFILES,
    Backspace,
    Humanizer,
    Key,
    Pause,
    TypeAction,
)


def _replay(actions: list[TypeAction]) -> str:
    buffer: list[str] = []
    for action in actions:
        if isinstance(action, Key):
            buffer.append(action.char)
        elif isinstance(action, Backspace):
            assert buffer, "cannot backspace an empty buffer"
            buffer.pop()
    return "".join(buffer)


def test_same_seed_same_plan() -> None:
    text = "Hello, world! This is a deterministic test."
    assert Humanizer("normal@v1", 42).plan_typing(text, "name") == Humanizer(
        "normal@v1", 42
    ).plan_typing(text, "name")


def test_different_seed_differs() -> None:
    text = "Hello, world! This is a deterministic test."
    assert Humanizer("normal@v1", 1).plan_typing(text, "name") != Humanizer(
        "normal@v1", 2
    ).plan_typing(text, "name")


def test_different_key_differs() -> None:
    text = "Hello, world! This is a deterministic test."
    humanizer = Humanizer("normal@v1", 42)
    assert humanizer.plan_typing(text, "first name") != humanizer.plan_typing(
        text, "last name"
    )


def test_call_order_does_not_change_a_field_plan() -> None:
    text = "Hello, world! This is a deterministic test."
    alone = Humanizer("normal@v1", 42).plan_typing(text, "email")
    busy = Humanizer("normal@v1", 42)
    busy.plan_typing("something else entirely", "phone")
    busy.field_delay_ms("phone")
    busy.job_delay_ms("job-1")
    assert busy.plan_typing(text, "email") == alone
    assert busy.plan_typing(text, "email") == alone


def test_purposes_use_independent_streams() -> None:
    humanizer = Humanizer("normal@v1", 42)
    assert humanizer.field_delay_ms("x") != humanizer.job_delay_ms("x")


def test_profile_id_and_seed_properties() -> None:
    humanizer = Humanizer("careful@v1", 12345)
    assert humanizer.profile_id == "careful@v1"
    assert humanizer.seed == 12345


def test_replaying_actions_yields_the_text() -> None:
    humanizer = Humanizer("normal@v1", 7)
    samples = [
        "",
        "a" * 5000 + " " + "Z" * 5000,
        "Café naïve — résumé 日本語 🚀\n\tline 2",
    ]
    rng = random.Random(99)
    alphabet = string.ascii_letters + string.digits + string.punctuation + " \n\téñ中"
    for _ in range(200):
        length = rng.randint(0, 80)
        samples.append("".join(rng.choice(alphabet) for _ in range(length)))
    for sample in samples:
        assert _replay(humanizer.plan_typing(sample, "field")) == sample


def test_normal_median_near_110ms() -> None:
    text = "a" * 5000
    actions = Humanizer("normal@v1", 101).plan_typing(text, "field")
    delays = [action.delay_ms for action in actions if isinstance(action, Key)]
    assert 95.0 <= statistics.median(delays) <= 125.0


def test_typo_rate_between_1_and_2_percent() -> None:
    rng = random.Random(202)
    text = "".join(rng.choice(string.ascii_lowercase) for _ in range(20000))
    actions = Humanizer("normal@v1", 203).plan_typing(text, "field")
    typos = sum(1 for action in actions if isinstance(action, Backspace))
    rate = typos / len(text)
    assert 0.01 <= rate <= 0.02


def test_bursts_between_3_and_10() -> None:
    humanizer = Humanizer("normal@v1", 303)
    rng = random.Random(303)
    draws = [humanizer._sample_burst_length(rng) for _ in range(1000)]
    assert all(3 <= length <= 10 for length in draws)
    assert set(draws) == set(range(3, 11))


def test_think_pause_rate_near_5_percent() -> None:
    normal = PROFILES["normal@v1"]
    text = "a" * 50000
    actions = Humanizer("normal@v1", 353).plan_typing(text, "field")
    pauses = [action for action in actions if isinstance(action, Pause)]
    mean_burst = (normal.burst_min + normal.burst_max) / 2
    expected_bursts = (len(text) - 1) / mean_burst
    rate = len(pauses) / expected_bursts
    assert 0.035 <= rate <= 0.065


def test_think_pauses_within_400_to_1200_ms() -> None:
    text = "a" * 50000
    actions = Humanizer("normal@v1", 353).plan_typing(text, "field")
    pauses = [action for action in actions if isinstance(action, Pause)]
    assert pauses
    assert all(400.0 <= pause.delay_ms <= 1200.0 for pause in pauses)


def test_field_delay_within_500_to_1000_ms() -> None:
    humanizer = Humanizer("normal@v1", 404)
    draws = [humanizer.field_delay_ms(f"f{i}") for i in range(500)]
    assert all(500.0 <= delay <= 1000.0 for delay in draws)


def test_job_delay_within_20000_to_60000_ms() -> None:
    humanizer = Humanizer("normal@v1", 505)
    draws = [humanizer.job_delay_ms(f"j{i}") for i in range(500)]
    assert all(20000.0 <= delay <= 60000.0 for delay in draws)


def test_careful_and_fast_scale_delays_only() -> None:
    normal = PROFILES["normal@v1"]
    for profile_id, factor in (("careful@v1", 1.5), ("fast@v1", 0.6)):
        profile = PROFILES[profile_id]
        assert profile.median_keystroke_ms == pytest.approx(
            normal.median_keystroke_ms * factor
        )
        assert profile.think_pause_ms == pytest.approx(
            (normal.think_pause_ms[0] * factor, normal.think_pause_ms[1] * factor)
        )
        assert profile.field_delay_ms == pytest.approx(
            (normal.field_delay_ms[0] * factor, normal.field_delay_ms[1] * factor)
        )
        assert profile.job_delay_ms == pytest.approx(
            (normal.job_delay_ms[0] * factor, normal.job_delay_ms[1] * factor)
        )
        assert profile.lognorm_sigma == normal.lognorm_sigma
        assert profile.think_pause_rate == normal.think_pause_rate
        assert profile.typo_rate == normal.typo_rate
        assert profile.burst_min == normal.burst_min
        assert profile.burst_max == normal.burst_max


def test_unknown_profile_raises_value_error() -> None:
    with pytest.raises(ValueError, match="unknown"):
        Humanizer("turbo@v1", 0)


def test_profiles_are_versioned() -> None:
    assert set(PROFILES) == {"careful@v1", "normal@v1", "fast@v1"}
    pattern = re.compile(r"^[a-z]+@v\d+$")
    assert all(pattern.match(key) for key in PROFILES)
