"""Read the questions out of form HTML copied from a browser.

Only labels, types, required flags and option labels are taken. ``value``
attributes and textarea bodies are never read, so what was already typed into a
form cannot reach the page or a file.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from html.parser import HTMLParser

from job_digest.wingman.questions import CollectedQuestion
from job_digest.wingman.web.result import NO_QUESTIONS, FormResult

_VOID = frozenset(
    "area base br col embed hr img input link meta source track wbr".split()
)
# Their text is never part of a question.
_UNREAD = frozenset({"script", "style", "textarea", "select", "button", "svg"})
_CONTROLS = frozenset({"input", "select", "textarea"})
_SKIPPED_TYPES = frozenset({"hidden", "submit", "button", "reset", "image", "password"})
_PLACEHOLDER = re.compile(r"^(please select|--|$)", re.IGNORECASE)
# Also the start of real options ("Choose not to disclose"), so only dropped first.
_PROMPT = re.compile(r"^(select|choose)\b", re.IGNORECASE)


@dataclass(eq=False)
class _Node:
    tag: str
    attrs: dict[str, str]
    parent: _Node | None = None
    children: list[_Node | str] = field(default_factory=list)

    def walk(self) -> Iterator[_Node]:
        stack: list[_Node] = [self]
        while stack:
            node = stack.pop()
            yield node
            stack.extend(c for c in reversed(node.children) if isinstance(c, _Node))

    def ancestors(self) -> Iterator[_Node]:
        node = self.parent
        while node is not None:
            yield node
            node = node.parent


class _Tree(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = _Node("root", {})
        self._open = [self.root]

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        parent = self._open[-1]
        node = _Node(tag, {k: v or "" for k, v in attrs}, parent)
        parent.children.append(node)
        if tag not in _VOID:
            self._open.append(node)

    def handle_endtag(self, tag: str) -> None:
        for index in range(len(self._open) - 1, 0, -1):
            if self._open[index].tag == tag:
                del self._open[index:]
                return

    def handle_data(self, data: str) -> None:
        self._open[-1].children.append(data)


def _collect(node: _Node, skip_hidden: bool) -> str:
    parts: list[str] = []
    stack: list[_Node | str] = [node]
    while stack:
        item = stack.pop()
        if isinstance(item, str):
            parts.append(item)
            continue
        if item is not node and (
            item.tag in _UNREAD
            or (skip_hidden and item.attrs.get("aria-hidden") == "true")
        ):
            continue
        stack.extend(reversed(item.children))
    return " ".join("".join(parts).split())


def _is_custom_dropdown(node: _Node) -> bool:
    return (
        node.attrs.get("role") in ("combobox", "listbox")
        or node.attrs.get("aria-haspopup") == "listbox"
    )


def _first_text(node: _Node) -> str:
    for child in node.children:
        text = child if isinstance(child, str) else _collect(child, skip_hidden=True)
        if text.strip():
            return " ".join(text.split())
    return ""


def _label(node: _Node) -> tuple[str, bool]:
    """Text of a label element, and whether it carries a required marker."""
    everything = _collect(node, skip_hidden=False)
    # Sites repeat a label for screen readers and hide one copy from them.
    text = _collect(node, skip_hidden=True) or everything
    # A dropdown built from plain elements shows the chosen value as text.
    if any(_is_custom_dropdown(n) for n in node.walk()):
        text = _first_text(node)
    return text.rstrip(" *").strip(), "*" in everything


class _Form:
    def __init__(self, root: _Node) -> None:
        nodes = list(root.walk())
        self.controls = [
            n
            for n in nodes
            if n.tag in _CONTROLS
            and n.attrs.get("type", "").lower() not in _SKIPPED_TYPES
        ]
        self.has_frame = any(n.tag == "iframe" for n in nodes)
        self._by_id = {n.attrs["id"]: n for n in nodes if n.attrs.get("id")}
        self._labels = {
            n.attrs["for"]: n for n in nodes if n.tag == "label" and n.attrs.get("for")
        }

    def name_of(self, node: _Node) -> tuple[str, bool]:
        """A control's own label and required marker; empty when it has none."""
        label = self._labels.get(node.attrs.get("id", ""))
        if label is None:
            label = next((a for a in node.ancestors() if a.tag == "label"), None)
        if label is not None:
            text, marked = _label(label)
            if text:
                return text, marked
        text = node.attrs.get("aria-label", "") or self._labelled_by(node)
        text = text or node.attrs.get("placeholder", "")
        return text.rstrip(" *").strip(), text.rstrip().endswith("*")

    def group_of(self, node: _Node) -> _Node | None:
        for ancestor in node.ancestors():
            role = ancestor.attrs.get("role")
            if ancestor.tag == "fieldset" or role in ("radiogroup", "group"):
                return ancestor
        return None

    def group_name(self, group: _Node) -> tuple[str, bool]:
        for child in group.walk():
            if child.tag == "legend":
                return _label(child)
        text = group.attrs.get("aria-label", "") or self._labelled_by(group)
        return text.rstrip(" *").strip(), text.rstrip().endswith("*")

    def _labelled_by(self, node: _Node) -> str:
        ids = node.attrs.get("aria-labelledby", "").split()
        return " ".join(_label(self._by_id[i])[0] for i in ids if i in self._by_id)


def _is_required(node: _Node) -> bool:
    return "required" in node.attrs or node.attrs.get("aria-required") == "true"


def _field_type(node: _Node) -> str:
    if node.tag != "input":
        return node.tag
    kind = node.attrs.get("type", "").lower()
    return kind if kind in ("radio", "checkbox", "file") else "text"


def _select_options(node: _Node) -> list[str]:
    labels = [_collect(o, skip_hidden=False) for o in node.walk() if o.tag == "option"]
    return [
        text
        for index, text in enumerate(labels)
        if not (_PLACEHOLDER.match(text) or (index == 0 and _PROMPT.match(text)))
    ]


def parse_form(html: str) -> FormResult:
    tree = _Tree()
    tree.feed(html)
    tree.close()
    form = _Form(tree.root)

    questions: list[CollectedQuestion] = []
    grouped: set[object] = set()
    unlabelled = empty_dropdown = mixed_boxes = False
    for node in form.controls:
        kind = _field_type(node)
        options: list[str] = []
        required = _is_required(node)
        group = form.group_of(node) if kind in ("radio", "checkbox") else None
        members = [node]
        if kind in ("radio", "checkbox"):
            name = node.attrs.get("name")
            members = [
                other
                for other in form.controls
                if _field_type(other) == kind
                and (
                    form.group_of(other) is group
                    if group is not None
                    else kind == "radio" and name and other.attrs.get("name") == name
                )
            ] or [node]
        if kind == "radio" or len(members) > 1:
            key: object = group if group is not None else node.attrs.get("name") or node
            if key in grouped:
                continue
            grouped.add(key)
            # "q[0]" and "q[1]" are one field; "relocate" and "permit" are not.
            names = {m.attrs.get("name", "").split("[")[0] for m in members}
            if kind == "radio" and len(names) > 1:
                # The section heading names none of the questions inside it.
                unlabelled = True
                continue
            mixed_boxes = mixed_boxes or len(names) > 1
            label, marked = form.group_name(group) if group is not None else ("", False)
            options = [text for m in members if (text := form.name_of(m)[0])]
            required = required or any(_is_required(m) for m in members)
        else:
            label, marked = form.name_of(node)
            if not label and group is not None:
                label, marked = form.group_name(group)
        if kind == "select":
            options = _select_options(node)
            empty_dropdown = empty_dropdown or not options
        if not label:
            unlabelled = True
            continue
        questions.append(
            CollectedQuestion.model_validate(
                {
                    "label": label,
                    "field_type": kind,
                    "required": required or marked,
                    "options": options,
                }
            )
        )

    notes: list[str] = []
    if not questions:
        notes.append(NO_QUESTIONS)
    if unlabelled:
        notes.append("Some fields had no label and are not listed")
    if mixed_boxes:
        notes.append("Checkboxes listed together may be separate questions")
    if empty_dropdown:
        notes.append("Dropdown options may be missing: open the list, then copy again")
    if form.has_frame:
        notes.append("There is a frame: copy the form from inside the frame")
    return FormResult(questions, tuple(notes))
