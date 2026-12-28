const WORDS = {match: "match", unsure: "unsure", none: "no match"};
const PREVIEW = 60;
// The profile the shown answers were picked for.
let shownFor = "";

const api = async (path, body) => {
  const data = await request(path, body);
  if (!data.error) return data;
  showError("answer-error", data.error);
  return null;
};

const tone = row => row.entry_id === null ? "none" : row.unsure ? "unsure" : "match";
const percent = row => Math.round(row.score * 100);
// Under the no-match line the closest entry is only a suggestion.
const matched = row => row.entry_id !== null && row.score >= 0.5 && row.vote !== "bad";
const preview = text => !text ? "–" : text.length > PREVIEW ? text.slice(0, PREVIEW) + "…" : text;

function score(row) {
  const chip = badge(percent(row));
  chip.title = WORDS[tone(row)];
  chip.setAttribute("aria-label", percent(row) + " " + WORDS[tone(row)]);
  return chip;
}

function question(row, list) {
  const open = list.open(row, row.question);
  if (row.required) open.append(el("span", "req", " *"));
  return open;
}

function answerCell(row) {
  row.preview = el("span", unsaved.has(row) ? "edited" : "", preview(row.text));
  return row.preview;
}

function copyCell(row) {
  row.copier = copyButton(() => row.text, "answer-error");
  return row.copier;
}

async function judge(row, value, group) {
  if (value === "good") {
    const change = {type: "variant", question: row.question, entry_id: row.entry_id};
    if (!await writeAnswers([change], "Entry " + row.entry_id + " after this change")) return;
    Object.assign(row, {score: 1, unsure: false, exact: true, wording: row.question});
    list.renew(row);
    return;
  }
  const reply = await request("/api/decide", {questions: [row.question], state: "rejected"});
  if (reply.error) return notify(reply.error, "bad");
  row.vote = value;
  notify("Rejected: " + row.question, "ok");
  // Saving now must add a new entry, not overwrite the rejected one.
  renderPanel("answer");
}

// After a save, rows on the same entry show what is now stored for them.
function stored(row, profile, sent) {
  list.rows.forEach(other => {
    const same = other.entry_id === row.entry_id && (profile || !other.from_profile);
    if (other === row || !same || unsaved.has(other)) return;
    other.text = other.answer = sent;
    other.from_profile = Boolean(profile);
    list.renew(other);
  });
  if (!profile && row.from_profile) {
    notify("Saved as the default. Profile " + shownFor + " keeps its own answer.", "ok");
    if (row.text === sent) row.text = row.answer;
  } else {
    row.answer = sent;
    row.from_profile = Boolean(profile);
  }
  row.text === row.answer ? unsaved.delete(row) : unsaved.add(row);
  list.renew(row);
  renderPanel("answer");
}

function saveParts(row, answer) {
  const draft = row.draft ||= {id: slug(row.question), kind: "fact", remember: true,
    target: row.from_profile ? shownFor : ""};
  const parts = [];
  if (matched(row)) {
    const targets = [["", "default answer of " + row.entry_id]];
    if (shownFor) targets.push([shownFor, "only profile " + shownFor]);
    const target = choice(targets, draft.target);
    target.addEventListener("change", () => { draft.target = target.value; });
    parts.push(field("Save to", target));
    if (!row.exact) {
      const box = el("input");
      box.type = "checkbox";
      box.checked = draft.remember;
      box.addEventListener("change", () => { draft.remember = box.checked; });
      const label = el("label");
      label.append(box, " Also remember this wording");
      parts.push(label);
    }
  } else {
    const kind = choice(KINDS, draft.kind);
    kind.addEventListener("change", () => { draft.kind = kind.value; });
    parts.push(el("div", "note", "No entry yet. Saving adds a new one."), field("Entry name", draftInput(draft, "id")), field("Kind", kind));
  }
  const save = button("Save", async () => {
    const sent = row.text;
    if (matched(row)) {
      const remember = !row.exact && draft.remember;
      const profile = draft.target || null;
      const change = {type: "answer", entry_id: row.entry_id, answer: sent, profile, question: row.question, remember};
      if (!await writeAnswers([change])) return;
      if (remember) Object.assign(row, {score: 1, unsure: false, exact: true, wording: row.question});
      stored(row, profile, sent);
    } else {
      const id = draft.id;
      const fields = {id, question: row.question, kind: draft.kind, answer: sent};
      if (!await writeAnswers([{type: "entry", question: row.question, fields}], "New entry")) return;
      Object.assign(row, {entry_id: id, score: 1, unsure: false, exact: true, wording: row.question, vote: null, from_profile: false});
      stored(row, null, sent);
    }
  }, "primary");
  const undo = button("Undo", () => {
    row.text = row.answer;
    answer.value = row.answer;
    answer.dispatchEvent(new Event("input"));
  });
  const tag = el("span", "chip unsure", "not saved");
  const sync = () => {
    const dirty = unsaved.has(row);
    save.disabled = matched(row) ? !dirty || !row.text.trim() : !row.text.trim();
    undo.disabled = !dirty;
    tag.hidden = !dirty;
    if (row.preview) row.preview.classList.toggle("edited", dirty);
  };
  answer.addEventListener("input", () => {
    row.text === row.answer ? unsaved.delete(row) : unsaved.add(row);
    sync();
  });
  sync();
  const actions = el("div", "bar");
  actions.append(save, undo, tag);
  return [...parts, actions];
}

function detail(row) {
  const meta = el("div", "pair");
  const found = matched(row) ? "matched: “" + row.wording + "”"
    : row.wording ? "closest, only a suggestion: “" + row.wording + "”" : "nothing close in your answers file";
  meta.append(el("span", "note", found), score(row));
  const parts = [meta];
  if (row.entry_id !== null && row.score >= 0.5 && !row.exact) {
    const group = votes("match", row.vote, value => judge(row, value, group));
    parts.push(group);
  }
  if (row.options.length) {
    const options = el("div", "opts");
    row.options.forEach(option => options.append(el("span", option === row.picked_option ? "opt on" : "opt", option)));
    parts.push(options);
  }
  const answer = el("textarea");
  answer.value = row.text;
  answer.rows = 10;
  answer.placeholder = "Write your answer";
  answer.setAttribute("aria-label", row.question);
  const copier = copyButton(() => row.text, "answer-error");
  // The panel is not redrawn while typing; the row follows along.
  answer.addEventListener("input", () => {
    row.text = answer.value;
    if (row.preview) row.preview.textContent = preview(row.text);
    if (row.copier) row.copier.disabled = !row.text;
    copier.disabled = !row.text;
  });
  return [...parts, answer, ...saveParts(row, answer), copier];
}

const list = frame("answer", {
  sort: {key: "n", down: false},
  empty: "Paste a form's questions above, then press Find answers.",
  columns: [
    {key: "n", label: "#", cls: "num", sort: row => row.n, cell: row => String(row.n)},
    {key: "question", label: "Question", cls: "main", sort: row => row.question.toLowerCase(), cell: question},
    {key: "score", label: "Match", down: true, sort: row => row.score, cell: score},
    {key: "answer", label: "Answer", sort: row => row.text.toLowerCase(), cell: answerCell},
    {label: "", cell: copyCell},
  ],
  title: row => row.question,
  detail,
  overview: rows => [
    tiles([
      ["questions", rows.length],
      ["to check", rows.filter(row => row.unsure).length],
      ["no match", rows.filter(row => row.entry_id === null).length],
    ]),
    box("", [el("div", "", "Click a question to read, edit and save its answer.")]),
  ],
});

function mayReplace(rows) {
  const what = rows.length + (rows.length > 1 ? " edited answers are" : " edited answer is") + " not saved";
  const note = el("p", "", "Finding answers again replaces what you typed.");
  return confirmBox(what, [note], "Keep editing", "Replace them");
}

const edits = () => list.rows.filter(row => unsaved.has(row));

async function review() {
  const select = byId("answer-profile");
  const agreed = new Map(edits().map(row => [row, row.text]));
  if (agreed.size && !await mayReplace([...agreed.keys()])) {
    select.value = shownFor;
    return;
  }
  showError("answer-error", "");
  const data = await api("/api/review", {input: byId("input").value, profile: select.value || null});
  if (!data) {
    select.value = shownFor;
    if (edits().length) return;
    byId("summary").textContent = "";
    list.show([]);
    return;
  }
  // Typing done while waiting was not part of what was agreed to.
  const late = edits().filter(row => agreed.get(row) !== row.text);
  if (late.length && !await mayReplace(late)) {
    select.value = shownFor;
    return;
  }
  edits().forEach(row => unsaved.delete(row));
  const chosen = select.value;
  select.replaceChildren(el("option", "", "default profile"));
  select.firstChild.value = "";
  data.profiles.forEach(id => select.append(el("option", "", id)));
  select.value = data.profiles.includes(chosen) ? chosen : "";
  shownFor = select.value;
  byId("summary").textContent = data.notes.join(" · ");
  list.show(data.rows.map((row, at) => ({...row, n: at + 1, text: row.answer, vote: null})));
}

byId("go").addEventListener("click", review);
byId("answer-profile").addEventListener("change", () => { if (byId("input").value.trim()) review(); });
list.show([]);
