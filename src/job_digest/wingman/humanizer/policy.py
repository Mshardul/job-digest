"""Typing-timing policy. The caller applies the timings."""

from __future__ import annotations

import math
import random
from dataclasses import dataclass

_QWERTY_NEIGHBORS: dict[str, str] = {
    "a": "qwsz",
    "b": "vghn",
    "c": "xdfv",
    "d": "serfcx",
    "e": "wsdr",
    "f": "drtgvc",
    "g": "ftyhbv",
    "h": "gyujnb",
    "i": "ujko",
    "j": "huikmn",
    "k": "jiolm",
    "l": "kop",
    "m": "njk",
    "n": "bhjm",
    "o": "iklp",
    "p": "ol",
    "q": "wa",
    "r": "edft",
    "s": "awedxz",
    "t": "rfgy",
    "u": "yhji",
    "v": "cfgb",
    "w": "qase",
    "x": "zsdc",
    "y": "tghu",
    "z": "asx",
}


@dataclass(frozen=True)
class Key:
    char: str
    delay_ms: float


@dataclass(frozen=True)
class Backspace:
    delay_ms: float


@dataclass(frozen=True)
class Pause:
    delay_ms: float


TypeAction = Key | Backspace | Pause


@dataclass(frozen=True)
class Profile:
    name: str
    version: int
    median_keystroke_ms: float
    lognorm_sigma: float
    burst_min: int
    burst_max: int
    think_pause_rate: float
    think_pause_ms: tuple[float, float]
    typo_rate: float
    field_delay_ms: tuple[float, float]
    job_delay_ms: tuple[float, float]


_NORMAL_V1 = Profile(
    name="normal",
    version=1,
    median_keystroke_ms=110.0,
    lognorm_sigma=0.35,
    burst_min=3,
    burst_max=10,
    think_pause_rate=0.05,
    think_pause_ms=(400.0, 1200.0),
    typo_rate=0.015,
    field_delay_ms=(500.0, 1000.0),
    job_delay_ms=(20000.0, 60000.0),
)


def _scale_delays(name: str, version: int, factor: float) -> Profile:
    base = _NORMAL_V1
    return Profile(
        name=name,
        version=version,
        median_keystroke_ms=base.median_keystroke_ms * factor,
        lognorm_sigma=base.lognorm_sigma,
        burst_min=base.burst_min,
        burst_max=base.burst_max,
        think_pause_rate=base.think_pause_rate,
        think_pause_ms=(
            base.think_pause_ms[0] * factor,
            base.think_pause_ms[1] * factor,
        ),
        typo_rate=base.typo_rate,
        field_delay_ms=(
            base.field_delay_ms[0] * factor,
            base.field_delay_ms[1] * factor,
        ),
        job_delay_ms=(
            base.job_delay_ms[0] * factor,
            base.job_delay_ms[1] * factor,
        ),
    )


PROFILES: dict[str, Profile] = {
    "careful@v1": _scale_delays("careful", 1, 1.5),
    "normal@v1": _NORMAL_V1,
    "fast@v1": _scale_delays("fast", 1, 0.6),
}


class Humanizer:
    """Typing and pacing plans for a named profile."""

    def __init__(self, profile_id: str, seed: int) -> None:
        profile = PROFILES.get(profile_id)
        if profile is None:
            raise ValueError(f"unknown humanizer profile: {profile_id!r}")
        self._profile_id = profile_id
        self._profile = profile
        self._seed = seed

    @property
    def profile_id(self) -> str:
        return self._profile_id

    @property
    def seed(self) -> int:
        return self._seed

    def _rng(self, purpose: str, key: str) -> random.Random:
        # A str seed is SHA-512 hashed, so it is stable across processes.
        return random.Random(f"{self._seed}:{purpose}:{key}")

    def _sample_burst_length(self, rng: random.Random) -> int:
        return rng.randint(self._profile.burst_min, self._profile.burst_max)

    def _key_delay_ms(self, rng: random.Random) -> float:
        return rng.lognormvariate(
            math.log(self._profile.median_keystroke_ms),
            self._profile.lognorm_sigma,
        )

    def _typo_char(self, rng: random.Random, char: str) -> str | None:
        neighbors = _QWERTY_NEIGHBORS.get(char.lower())
        if not neighbors:
            return None
        chosen = rng.choice(neighbors)
        return chosen.upper() if char.isupper() else chosen

    def plan_typing(self, text: str, key: str) -> list[TypeAction]:
        if not text:
            return []
        rng = self._rng("typing", key)
        actions: list[TypeAction] = []
        remaining = self._sample_burst_length(rng)
        last_index = len(text) - 1
        for index, char in enumerate(text):
            if rng.random() < self._profile.typo_rate:
                wrong = self._typo_char(rng, char)
                if wrong is not None:
                    actions.append(Key(wrong, self._key_delay_ms(rng)))
                    actions.append(Backspace(self._key_delay_ms(rng)))
            actions.append(Key(char, self._key_delay_ms(rng)))
            remaining -= 1
            if remaining == 0 and index < last_index:
                if rng.random() < self._profile.think_pause_rate:
                    actions.append(Pause(rng.uniform(*self._profile.think_pause_ms)))
                remaining = self._sample_burst_length(rng)
        return actions

    def field_delay_ms(self, key: str) -> float:
        return self._rng("field", key).uniform(*self._profile.field_delay_ms)

    def job_delay_ms(self, key: str) -> float:
        return self._rng("job", key).uniform(*self._profile.job_delay_ms)
