"""The only writer of the answers file.

Comments and layout are kept, the previous file is kept beside it, and a result
that would not load is never written. Errors never hold answer text.
"""

from __future__ import annotations

import io
import os
import re
import shutil
import tempfile
import textwrap
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml as pyyaml
from pydantic import ValidationError
from ruamel.yaml import YAML
from ruamel.yaml.comments import CommentedMap, CommentedSeq
from ruamel.yaml.error import YAMLError
from ruamel.yaml.scalarstring import DoubleQuotedScalarString, LiteralScalarString

from job_digest.wingman.answers import AnswersError, AnswersFile
from job_digest.wingman.matcher import question_key

_ORDER = (
    "id",
    "question",
    "variants",
    "kind",
    "answer",
    "profiles",
    "trust",
    "seen_on",
)


@dataclass(frozen=True)
class AddVariant:
    entry_id: str
    wording: str


@dataclass(frozen=True)
class SetAnswer:
    entry_id: str
    answer: str
    profile: str | None = None


@dataclass(frozen=True)
class AddEntry:
    fields: dict[str, Any]


Change = AddVariant | SetAnswer | AddEntry


def _text(value: str) -> str:
    value = value.replace("\r\n", "\n").replace("\r", "\n")
    # Several lines read best as a block.
    if "\n" in value:
        return _block(value)
    # The file is read as YAML 1.1, where a bare Yes or 12:30 is not text.
    reader: Any = pyyaml.resolver.Resolver()
    read_as = reader.resolve(pyyaml.ScalarNode, value, (True, False))
    if read_as != "tag:yaml.org,2002:str":
        return _quoted(value)
    return value


def _block(value: str) -> str:
    block: str = LiteralScalarString(value)
    return block


def _quoted(value: str) -> str:
    quoted: str = DoubleQuotedScalarString(value)
    return quoted


def _yaml(source: str) -> YAML:
    yaml = YAML()
    yaml.preserve_quotes = True
    yaml.width = 4096
    # Follow the list indentation the file already uses.
    found = re.search(r"^entries:[^\n]*\n(?:\s*#[^\n]*\n)*( *)-", source, re.M)
    offset = len(found.group(1)) if found else 2
    yaml.indent(mapping=2, sequence=offset + 2, offset=offset)
    return yaml


def _find(entries: list[Any], entry_id: str) -> Any:
    for entry in entries:
        if entry.get("id") == entry_id:
            return entry
    raise AnswersError(f"No entry '{entry_id}' in the answers file.")


def _append(items: list[Any], value: Any) -> None:
    """Append, keeping a blank line or comment that trailed the old last item."""
    if isinstance(items, CommentedSeq) and items:
        last = len(items) - 1
        trailing = items.ca.items.pop(last, None)
        items.append(value)
        if trailing:
            items.ca.items[last + 1] = trailing
    else:
        items.append(value)


def _new_entry(fields: dict[str, Any]) -> CommentedMap:
    entry = CommentedMap()
    for name in _ORDER:
        value = fields.get(name)
        if value in (None, "", [], {}):
            continue
        if name == "answer":
            value = _text(value)
        elif name == "profiles":
            value = CommentedMap((_text(k), _text(v)) for k, v in value.items())
        elif name in ("variants", "seen_on"):
            value = CommentedSeq(_text(item) for item in value)
        elif isinstance(value, str):
            value = _text(value)
        entry[name] = value
    return entry


def _apply(entries: list[Any], change: Change) -> Any:
    if isinstance(change, AddEntry):
        entry = _new_entry(change.fields)
        entries.append(entry)
        return entry
    entry = _find(entries, change.entry_id)
    if isinstance(change, SetAnswer):
        if not change.answer.strip():
            raise AnswersError("The answer must not be blank.")
        if change.profile is None:
            entry["answer"] = _text(change.answer)
        else:
            profiles = entry.setdefault("profiles", CommentedMap())
            profiles[_text(change.profile)] = _text(change.answer)
        return entry
    wordings = [entry.get("question", ""), *entry.get("variants", [])]
    if question_key(change.wording) not in {question_key(w) for w in wordings}:
        if "variants" not in entry:
            # Beside the question it rewords.
            at = list(entry).index("question") + 1
            entry.insert(at, "variants", CommentedSeq())
        _append(entry["variants"], _text(change.wording.strip()))
    return entry


def _check(document: Any) -> AnswersFile:
    try:
        answers = AnswersFile.model_validate(document)
    except ValidationError as exc:
        fields = sorted(
            {
                str(error["loc"][-1]) + ": " + error["msg"]
                for error in exc.errors(include_input=False, include_url=False)
            }
        )
        raise AnswersError("Not saved. " + "; ".join(fields)) from None
    ids = [entry.id for entry in answers.entries]
    repeated = sorted({i for i in ids if ids.count(i) > 1})
    if repeated:
        raise AnswersError(f"Not saved. Entry '{repeated[0]}' already exists.")
    return answers


def _loaded(text: str) -> AnswersFile | None:
    """What the reader of this file would get, or nothing if it would not load."""
    try:
        return _check(pyyaml.safe_load(text))
    except (pyyaml.YAMLError, AnswersError):
        return None


def _refuse_shared(before: AnswersFile, after: AnswersFile, asked: set[str]) -> None:
    """An anchor can make one edit reach entries nobody asked to change."""
    new = {entry.id: entry for entry in after.entries}
    for entry in before.entries:
        if entry.id not in asked and new.get(entry.id) != entry:
            raise AnswersError(
                f"Not saved. Entry '{entry.id}' shares a YAML anchor with the "
                "one being changed. Edit the file by hand."
            )


def _replace(path: Path, backup: Path, text: str) -> None:
    shutil.copy2(path, backup)
    handle, name = tempfile.mkstemp(dir=path.parent, prefix=path.name, suffix=".tmp")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as file:
            file.write(text)
        shutil.copymode(path, name)
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def change_answers(path: Path, changes: Sequence[Change], write: bool) -> str:
    """Return the changed entries as YAML, and store them when ``write`` is set."""
    try:
        source = path.read_text(encoding="utf-8")
        yaml = _yaml(source)
        document = yaml.load(source)
        entries = document["entries"]
    except (OSError, YAMLError, KeyError, TypeError) as exc:
        raise AnswersError(
            f"{path}: cannot read answers file ({type(exc).__name__})"
        ) from None

    touched: list[Any] = []
    for change in changes:
        entry = _apply(entries, change)
        if not any(entry is other for other in touched):
            touched.append(entry)
    wanted = _check(document)

    out = io.StringIO()
    yaml.dump(document, out)
    text = out.getvalue()
    result = _loaded(text)
    if result != wanted:
        raise AnswersError(
            "Not saved. The file would not read back as typed. "
            "Remove unusual characters and try again."
        )
    before = _loaded(source)
    if before is not None:
        _refuse_shared(before, result, {str(entry.get("id")) for entry in touched})

    # Writing nothing new would only replace the backup with the current file.
    if write and result != before:
        target = path.resolve()
        _replace(target, path.with_name(path.name + ".bak"), text)

    # The same style as the file, without the list's own indent.
    shown = io.StringIO()
    yaml.dump(touched, shown)
    return textwrap.dedent(shown.getvalue()).rstrip() + "\n"
