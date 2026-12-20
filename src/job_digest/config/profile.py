"""Profile model and validation for Job Digest."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import yaml
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    field_validator,
    model_validator,
)

PROFILE_ENV_VAR = "JOB_DIGEST_PROFILE"
PROFILE_FILE = Path("profile.yaml")
PROFILE_ID_PATTERN = r"^[a-z][a-z0-9-]*$"


class RoleTier(BaseModel):
    model_config = ConfigDict(extra="forbid")

    points: int = Field(ge=0, le=40)
    titles: list[str] = Field(min_length=1)

    @field_validator("titles")
    @classmethod
    def titles_not_blank(cls, value: list[str]) -> list[str]:
        if any(not title.strip() for title in value):
            raise ValueError("titles must not contain blank values")
        return value


class Skill(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1)
    weight: float = Field(ge=0)
    aliases: list[str] = Field(default_factory=list)
    case_sensitive: bool = False
    require_near: list[str] | str | None = None
    scope: Literal["title_tags"] | None = None

    @field_validator("aliases")
    @classmethod
    def aliases_not_blank(cls, value: list[str]) -> list[str]:
        if any(not alias.strip() for alias in value):
            raise ValueError("aliases must not contain blank values")
        return value


class Exclude(BaseModel):
    model_config = ConfigDict(extra="forbid")

    roles: list[str] = Field(default_factory=list)
    levels: list[str] = Field(default_factory=list)
    title_languages: list[str] = Field(default_factory=list)

    @field_validator("roles", "levels", "title_languages")
    @classmethod
    def values_not_blank(cls, value: list[str]) -> list[str]:
        if any(not item.strip() for item in value):
            raise ValueError("must not contain blank values")
        return value


class Scoring(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role_fit: int = Field(default=40, ge=0)
    skills_fit: int = Field(default=40, ge=0)
    region_known: int = Field(default=10, ge=0)
    pay_listed: int = Field(default=10, ge=0)
    language_penalty: int = Field(default=20, ge=0)


class Profile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, pattern=PROFILE_ID_PATTERN)
    name: str = Field(min_length=1)
    enabled: bool = True
    profile_version: int = Field(ge=1)
    user_id: str = Field(min_length=1)
    timezone: str = Field(min_length=1)
    eligible_regions: list[str] = Field(min_length=1)
    role_tiers: list[RoleTier] = Field(min_length=1)
    skills: list[Skill] = Field(default_factory=list)
    skills_saturation: float | None = Field(default=None, gt=0)
    exclude: Exclude = Field(default_factory=Exclude)
    primary_languages: list[str] = Field(default_factory=list)
    scoring: Scoring = Field(default_factory=Scoring)
    min_fit: int = Field(ge=0)

    @field_validator("name")
    @classmethod
    def name_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("name must not be blank")
        return value

    @field_validator("eligible_regions", "primary_languages")
    @classmethod
    def string_items_not_blank(cls, value: list[str]) -> list[str]:
        if any(not item.strip() for item in value):
            raise ValueError("must not contain blank values")
        return value

    @field_validator("timezone")
    @classmethod
    def timezone_must_be_iana(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except ZoneInfoNotFoundError as exc:
            raise ValueError("timezone must be a valid IANA zone") from exc
        return value

    @model_validator(mode="after")
    def default_skills_saturation(self) -> Profile:
        if self.skills_saturation is None:
            total_weight = sum(skill.weight for skill in self.skills)
            self.skills_saturation = total_weight / 2 if total_weight > 0 else 1.0
        return self


class ProfileEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, pattern=PROFILE_ID_PATTERN)
    name: str = Field(min_length=1)
    enabled: bool = True
    profile_version: int = Field(ge=1)
    role_tiers: list[RoleTier] = Field(min_length=1)
    skills: list[Skill] = Field(default_factory=list)
    skills_saturation: float | None = Field(default=None, gt=0)
    exclude: Exclude = Field(default_factory=Exclude)
    min_fit: int | None = Field(default=None, ge=0)
    scoring: Scoring | None = None

    @field_validator("name")
    @classmethod
    def name_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("name must not be blank")
        return value


class ProfileFile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_id: str = Field(min_length=1)
    timezone: str = Field(min_length=1)
    eligible_regions: list[str] = Field(min_length=1)
    primary_languages: list[str] = Field(default_factory=list)
    exclude: Exclude = Field(default_factory=Exclude)
    min_fit: int | None = Field(default=None, ge=0)
    scoring: Scoring = Field(default_factory=Scoring)
    profiles: list[ProfileEntry] = Field(min_length=1)

    @field_validator("eligible_regions", "primary_languages")
    @classmethod
    def string_items_not_blank(cls, value: list[str]) -> list[str]:
        if any(not item.strip() for item in value):
            raise ValueError("must not contain blank values")
        return value

    @field_validator("timezone")
    @classmethod
    def timezone_must_be_iana(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except ZoneInfoNotFoundError as exc:
            raise ValueError("timezone must be a valid IANA zone") from exc
        return value

    @model_validator(mode="before")
    @classmethod
    def reject_flat_legacy_file(cls, data: Any) -> Any:
        if isinstance(data, dict) and "profiles" not in data:
            raise ValueError(
                "profile file must contain a profiles list; "
                "the flat single-profile shape is no longer accepted"
            )
        return data

    @model_validator(mode="after")
    def unique_profile_ids(self) -> ProfileFile:
        seen: set[str] = set()
        for entry in self.profiles:
            if entry.id in seen:
                raise ValueError(f"duplicate profile id: {entry.id}")
            seen.add(entry.id)
        return self


def _union(shared: list[str], extra: list[str]) -> list[str]:
    merged: list[str] = []
    seen: set[str] = set()
    for item in [*shared, *extra]:
        if item not in seen:
            merged.append(item)
            seen.add(item)
    return merged


def merge(file: ProfileFile) -> list[Profile]:
    profiles: list[Profile] = []
    missing_min_fit: list[str] = []
    for entry in file.profiles:
        min_fit = entry.min_fit if entry.min_fit is not None else file.min_fit
        if min_fit is None:
            missing_min_fit.append(entry.id)
            continue
        scoring = entry.scoring if entry.scoring is not None else file.scoring
        saturation = (
            entry.skills_saturation if entry.skills_saturation is not None else None
        )
        profiles.append(
            Profile(
                id=entry.id,
                name=entry.name,
                enabled=entry.enabled,
                profile_version=entry.profile_version,
                user_id=file.user_id,
                timezone=file.timezone,
                eligible_regions=list(file.eligible_regions),
                role_tiers=list(entry.role_tiers),
                skills=list(entry.skills),
                skills_saturation=saturation,
                exclude=Exclude(
                    roles=_union(file.exclude.roles, entry.exclude.roles),
                    levels=_union(file.exclude.levels, entry.exclude.levels),
                    title_languages=_union(
                        file.exclude.title_languages, entry.exclude.title_languages
                    ),
                ),
                primary_languages=list(file.primary_languages),
                scoring=scoring.model_copy(),
                min_fit=min_fit,
            )
        )
    if missing_min_fit:
        names = ", ".join(missing_min_fit)
        raise ValueError(f"min_fit is required for profile {names}")
    return profiles


def format_validation_error(error: ValidationError) -> list[str]:
    messages: list[str] = []
    for item in error.errors():
        location = ".".join(str(part) for part in item["loc"]) or "profile"
        msg = item["msg"]
        if msg.startswith("Value error, "):
            msg = msg.removeprefix("Value error, ")
        messages.append(f"{location}: {msg}")
    return messages


def load_profile_data() -> tuple[dict[str, Any], str]:
    raw_env = os.getenv(PROFILE_ENV_VAR)
    if raw_env is not None:
        source = PROFILE_ENV_VAR
        try:
            data = yaml.safe_load(raw_env)
        except yaml.YAMLError as exc:
            raise ValueError(
                f"{source} is not valid YAML: {exc.__class__.__name__}"
            ) from exc
    else:
        source = str(PROFILE_FILE)
        if not PROFILE_FILE.exists():
            raise FileNotFoundError(f"Profile file not found: {PROFILE_FILE}")
        try:
            text = PROFILE_FILE.read_text(encoding="utf-8")
        except OSError as exc:
            raise OSError(f"Could not read profile file: {PROFILE_FILE}") from exc
        try:
            data = yaml.safe_load(text)
        except yaml.YAMLError as exc:
            raise ValueError(f"Profile file is not valid YAML: {PROFILE_FILE}") from exc

    if data is None:
        raise ValueError(f"Profile is empty: {source}")
    if not isinstance(data, dict):
        raise ValueError(f"Profile must be a mapping: {source}")
    return data, source


def load_profile_file() -> ProfileFile:
    data, _ = load_profile_data()
    try:
        return ProfileFile.model_validate(data)
    except ValidationError as exc:
        raise ValueError("\n".join(format_validation_error(exc))) from exc


def load_profiles() -> list[Profile]:
    try:
        return merge(load_profile_file())
    except ValueError:
        raise
    except ValidationError as exc:
        raise ValueError("\n".join(format_validation_error(exc))) from exc


def validate_profile() -> tuple[list[str], list[str]]:
    try:
        data, _ = load_profile_data()
    except (FileNotFoundError, OSError, ValueError) as exc:
        return [str(exc)], []

    try:
        profile_file = ProfileFile.model_validate(data)
    except ValidationError as exc:
        return format_validation_error(exc), []

    try:
        profiles = merge(profile_file)
    except ValueError as exc:
        return [str(exc)], []

    warnings: list[str] = []
    if not any(profile.enabled for profile in profiles):
        warnings.append("no profile is enabled; run will send no digest.")
    for profile in profiles:
        if profile.min_fit <= profile.scoring.skills_fit:
            warnings.append(
                f"{profile.id}: min_fit is at or below scoring.skills_fit; "
                "skills alone could qualify (SPEC §6.1)."
            )
    return [], warnings
