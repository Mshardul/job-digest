let pairs = [];
let entries = [];
let profiles = [];
// What is typed for each question, kept across reloads.
const drafts = new Map();

const state = () => byId("fresh-state").value;
const percent = item => Math.round(item.score * 100);
const show = keep => list.show(pairs.filter(item => item.kind === "new" && item.state === state()), keep);
const lines = text => (text || "").split("\n").map(line => line.trim()).filter(Boolean);

function setPairs(all) {
  const open = list.selected?.question;
  pairs = all;
  list.clear();
  show(true);
  list.pick(list.rows.find(item => item.question === open));
}

function forget(question) {
  unsaved.delete(drafts.get(question));
  drafts.delete(question);
}

async function decide(items, value, done) {
  if (!items.length) return;
  const reply = await request("/api/decide", {questions: items.map(item => item.question), state: value});
  if (reply.error) return notify(reply.error, "bad");
  if (value === "rejected") items.forEach(item => forget(item.question));
  setPairs(reply.pairs);
  notify(done, "ok");
}

async function discard(items) {
  const typed = items.filter(item => unsaved.has(drafts.get(item.question)));
  if (typed.length) {
    const note = el("p", "", "Discarding drops what you typed.");
    if (!await confirmBox("Unsaved text", [note], "Keep editing", "Discard")) return;
  }
  return decide(items, "rejected", "Discarded " + items.length + " question(s)");
}

async function write(item, change, title) {
  const data = await writeAnswers([change], title);
  if (!data) return;
  forget(item.question);
  entries = data.entries;
  profiles = data.profiles;
  if (data.pairs) setPairs(data.pairs);
}

function newFields(item, draft) {
  const variants = lines(draft.variants);
  // A reworded question must still match what the form asked.
  if (draft.question.trim() !== item.question) variants.push(item.question);
  const own = {};
  profiles.forEach(id => { if ((draft["profile:" + id] || "").trim()) own[id] = draft["profile:" + id]; });
  return {id: draft.id.trim(), question: draft.question.trim(), kind: draft.kind, answer: draft.answer, variants,
    profiles: own, trust: draft.trust || null, seen_on: lines(draft.seen)};
}

function form(item) {
  if (!drafts.has(item.question)) {
    drafts.set(item.question, {how: "new", into: "", id: slug(item.question), question: item.question,
      answer: "", kind: "fact", variants: "", trust: "", seen: ""});
  }
  const draft = drafts.get(item.question);
  const host = el("div", "field");
  const how = choice([["new", "a new entry"], ["into", "another wording of an existing entry"]], draft.how);
  const draw = () => {
    let ready = () => Boolean(draft.into);
    const save = button("Save", () => {
      if (draft.how === "into") {
        return write(item, {type: "variant", question: item.question, entry_id: draft.into}, "Entry " + draft.into + " after this change");
      }
      return write(item, {type: "entry", question: item.question, fields: newFields(item, draft)}, "New entry");
    }, "primary");
    const sync = () => {
      save.disabled = !ready();
      const typed = ["answer", "variants", "seen", ...profiles.map(id => "profile:" + id)];
      typed.some(name => (draft[name] || "").trim()) ? unsaved.add(draft) : unsaved.delete(draft);
    };
    if (draft.how === "new") {
      ready = () => Boolean(draft.id.trim() && draft.question.trim() && draft.answer.trim());
      const kind = choice(KINDS, draft.kind);
      kind.addEventListener("change", () => { draft.kind = kind.value; });
      const trust = choice([["", "not set"], ["high", "high"], ["medium", "medium"], ["low", "low"]], draft.trust);
      trust.addEventListener("change", () => { draft.trust = trust.value; });
      host.replaceChildren(
        field("Entry name", draftInput(draft, "id")),
        field("Question", draftInput(draft, "question")),
        field("Answer", draftInput(draft, "answer", 6)),
        field("Kind", kind),
        field("Other wordings, one per line", draftInput(draft, "variants", 2)),
        ...profiles.map(id => field("Answer for profile " + id + " (optional)", draftInput(draft, "profile:" + id, 2))),
        field("Trust", trust),
        field("Seen on, one per line (optional)", draftInput(draft, "seen", 1)),
      );
      host.querySelectorAll("input,textarea").forEach(node => node.addEventListener("input", sync));
    } else {
      host.replaceChildren(
        field("Entry", picker(draft.into, entries, id => { draft.into = id; sync(); }, "Entry")),
        el("div", "note", "The question is added as another wording; the entry's answer stays."),
      );
    }
    sync();
    const actions = el("div", "bar");
    actions.append(save, button("Discard", () => discard([item])));
    host.append(actions);
  };
  how.addEventListener("change", () => { draft.how = how.value; draw(); });
  draw();
  return [field("Save as", how), host];
}

function detail(item) {
  const meta = el("div", "pair");
  meta.append(el("span", "note", item.entry ? "closest, only a suggestion: " + item.entry : "nothing close in your answers file"), badge(percent(item)));
  const parts = [meta, el("div", "note", "Seen on: " + item.seen_on)];
  if (item.state === "undecided") return [...parts, ...form(item)];
  if (item.state === "approved") return [...parts, box("", [el("div", "", "Saved in entry " + item.entry + ".")])];
  return [...parts, button("Move back to undecided", () => decide([item], "undecided", "Back to undecided"))];
}

const list = frame("fresh", {
  sort: {key: "score", down: true},
  checks: true,
  empty: "Nothing here.",
  columns: [
    {key: "question", label: "Question", cls: "main", sort: item => item.question.toLowerCase(), cell: (item, rows) => rows.open(item, item.question)},
    {key: "score", label: "Match", down: true, sort: item => item.score, cell: item => badge(percent(item))},
    {key: "seen", label: "Seen on", cls: "wide", sort: item => item.seen_on, cell: item => item.seen_on},
  ],
  title: item => item.question,
  detail,
  overview: () => [
    tiles(["undecided", "approved", "rejected"].map(name => [name, pairs.filter(item => item.kind === "new" && item.state === name).length])),
    box("", [el("div", "", "Questions with a match under 50. Open one to save or discard it.")]),
  ],
  onChosen: chosen => { byId("fresh-discard").disabled = !chosen.size || state() !== "undecided"; },
});

byId("fresh-state").addEventListener("change", () => {
  list.clear();
  list.pick(null);
  show();
});
byId("fresh-discard").addEventListener("click", () => discard([...list.chosen]));
list.show([]);

registerTab("fresh", {onShow: async () => {
  showError("fresh-error", "");
  const known = await request("/api/entries");
  const review = await request("/api/pairs");
  if (known.error || review.error) return showError("fresh-error", known.error || review.error);
  entries = known.entries;
  profiles = known.profiles;
  setPairs(review.pairs);
}});
