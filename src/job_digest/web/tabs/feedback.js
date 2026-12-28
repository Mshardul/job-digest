let pairs = [];
let entries = [];

const state = () => byId("feedback-state").value;
const percent = item => Math.round(item.score * 100);
const show = keep => list.show(pairs.filter(item => item.kind === "match" && item.state === state()), keep);

function setPairs(all) {
  const open = list.selected?.question;
  pairs = all;
  list.clear();
  show(true);
  list.pick(list.rows.find(item => item.question === open));
}

async function decide(items, change, done) {
  if (!items.length) return;
  const reply = await request("/api/decide", {questions: items.map(item => item.question), ...change});
  if (reply.error) return notify(reply.error, "bad");
  setPairs(reply.pairs);
  if (done) notify(done, "ok");
}

async function approve(items) {
  if (!items.length) return;
  const changes = items.map(item => ({type: "variant", question: item.question, entry_id: item.entry}));
  const title = items.length > 1 ? "Entries after this change" : "Entry " + items[0].entry + " after this change";
  const data = await writeAnswers(changes, title);
  if (!data) return;
  entries = data.entries;
  if (data.pairs) setPairs(data.pairs);
}

const reject = items => decide(items, {state: "rejected"}, "Rejected " + items.length + " match(es)");

function entryCell(item) {
  if (item.state !== "undecided") return el("span", "", item.entry);
  return picker(item.entry, entries, id => decide([item], {entry: id}), "Entry for: " + item.question);
}

function detail(item) {
  const head = el("div", "pair");
  head.append(el("span", "note", "Does the question mean this entry?"), badge(percent(item)));
  const stored = entries.find(entry => entry.id === item.entry);
  const actions = el("div", "bar");
  if (item.state === "undecided") {
    actions.append(button("Approve", () => approve([item])), button("Reject", () => reject([item])));
  }
  if (item.state === "rejected") {
    actions.append(
      button("Move back to undecided", () => decide([item], {state: "undecided"}, "Back to undecided")),
      button("Write new answer", () => decide([item], {state: "undecided", kind: "new"}, "Moved to New questions")),
    );
  }
  const note = stored ? stored.question : "This entry is no longer in your answers file.";
  return [head, box("Matched entry", [entryCell(item), el("div", "note", note)]), actions];
}

const list = frame("feedback", {
  sort: {key: "score", down: true},
  checks: true,
  empty: "Nothing here.",
  columns: [
    {key: "question", label: "Question", cls: "main", sort: item => item.question.toLowerCase(), cell: (item, rows) => rows.open(item, item.question)},
    {key: "entry", label: "Entry", sort: item => item.entry.toLowerCase(), cell: entryCell},
    {key: "score", label: "Match", down: true, sort: item => item.score, cell: item => badge(percent(item))},
  ],
  title: item => item.question,
  detail,
  overview: () => [
    tiles(["undecided", "approved", "rejected"].map(name => [name, pairs.filter(item => item.kind === "match" && item.state === name).length])),
    box("", [el("div", "", "Close matches, 50 to 99. Approve adds the wording to the entry.")]),
  ],
  onChosen: chosen => ["pair-approve", "pair-reject"].forEach(id => { byId(id).disabled = !chosen.size || state() !== "undecided"; }),
});

byId("feedback-state").addEventListener("change", () => {
  list.clear();
  list.pick(null);
  show();
});
byId("pair-approve").addEventListener("click", () => approve([...list.chosen]));
byId("pair-reject").addEventListener("click", () => reject([...list.chosen]));
list.show([]);

registerTab("feedback", {onShow: async () => {
  showError("feedback-error", "");
  const known = await request("/api/entries");
  const review = await request("/api/pairs");
  if (known.error || review.error) return showError("feedback-error", known.error || review.error);
  entries = known.entries;
  setPairs(review.pairs);
}});
