let rows = [];
// One save at a time, so a late answer cannot undo a newer one.
let queue = Promise.resolve();
// Status saves still on their way, per job: its dropdowns must not be reset.
const pendingStatus = new Map();
let statuses = [];

const key = data => [data.user_id, data.profile_id, data.job_id].join("\u0000");
const jobKey = data => [data.user_id, data.job_id].join("\u0000");

// Updates in place: a redraw would wipe a note being typed in another row.
function apply(row, fresh) {
  if (!row.dirty && document.activeElement !== row.note) row.note.value = fresh.note;
  if (!pendingStatus.get(jobKey(fresh))) row.status.value = fresh.status;
  row.data = fresh;
  row.under.textContent = " · " + fresh.profile + (fresh.applied_days === null ? "" : " · applied " + fresh.applied_days + "d ago");
  row.applied.textContent = fresh.applied_days === null ? "–" : fresh.applied_days + "d";
  row.score.replaceChildren(badge(fresh.score));
  row.verdict.replaceChildren(votes("verdict: " + fresh.title, fresh.verdict, value => saveVerdict(row, value)));
}

function merge(changed) {
  const fresh = new Map(changed.map(item => [key(item), item]));
  rows.forEach(row => { if (fresh.has(key(row.data))) apply(row, fresh.get(key(row.data))); });
  renderPanel("jobs");
}

function report(row, error) {
  // A note that failed to save stays flagged until it is stored.
  const failed = error || row.noteError;
  row.note.classList.toggle("unsaved", Boolean(row.noteError));
  row.toast(failed ? row.data.title + ": " + failed : "Saved: " + row.data.title, failed ? "bad" : "ok");
}

function save(row, path, body, done = () => {}) {
  row.toast?.close();
  row.toast = notify("Saving: " + row.data.title + "…", "busy");
  queue = queue.then(async () => {
    const data = await request(path, body());
    done(data.error);
    if (data.error) {
      if (!pendingStatus.get(jobKey(row.data))) row.status.value = row.data.status;
      report(row, data.error);
      return;
    }
    merge(data.rows);
    report(row, "");
  });
}

// A second click on the chosen verdict clears it.
function saveVerdict(row, value) {
  save(row, "/api/verdict", () => ({
    user_id: row.data.user_id, profile_id: row.data.profile_id, job_id: row.data.job_id,
    verdict: row.data.verdict === value ? null : value,
  }));
}

// One request for every selected row.
function saveChosen(change) {
  const items = [...list.chosen].map(row => ({
    user_id: row.data.user_id, profile_id: row.data.profile_id, job_id: row.data.job_id,
  }));
  if (!items.length) return;
  const what = change.status ? "status " + change.status : "verdict " + change.verdict;
  const note = notify("Saving " + what + " for " + items.length + " jobs…", "busy");
  queue = queue.then(async () => {
    const data = await request("/api/bulk", {items, ...change});
    if (data.error) return note(data.error, "bad");
    merge(data.rows);
    note("Saved " + what + " for " + items.length + " jobs", "ok");
    // The change replaced whatever had failed on these rows; a note has not.
    const done = new Set(data.rows.map(jobKey));
    rows.filter(row => !row.noteError && done.has(jobKey(row.data))).forEach(row => row.toast?.close());
  });
}

// Each save carries only what changed, so a stale control cannot undo another.
const jobFields = row => ({user_id: row.data.user_id, job_id: row.data.job_id});

function saveStatus(row) {
  const job = jobKey(row.data);
  const body = {...jobFields(row), status: row.status.value};
  pendingStatus.set(job, (pendingStatus.get(job) || 0) + 1);
  save(row, "/api/tracking", () => body, () => pendingStatus.set(job, pendingStatus.get(job) - 1));
}

function saveNote(row) {
  if (!row.dirty || row.sending === row.note.value) return;
  const sent = row.note.value;
  const body = {...jobFields(row), note: sent};
  row.sending = sent;
  save(row, "/api/tracking", () => body, error => {
    row.sending = null;
    row.noteError = error ? "Note not saved: " + error : "";
    if (!error && row.note.value === sent) row.dirty = false;
  });
}

// One row's controls, kept for as long as the row is.
function build(data) {
  const row = {data, dirty: false, sending: null, noteError: ""};
  row.status = el("select");
  row.status.setAttribute("aria-label", "Status: " + data.title);
  statuses.forEach(status => row.status.append(el("option", "", status)));
  row.note = el("input");
  row.note.placeholder = "Note";
  row.note.maxLength = 500;
  row.note.value = data.note;
  row.note.setAttribute("aria-label", "Note: " + data.title);
  row.status.addEventListener("change", () => saveStatus(row));
  row.note.addEventListener("input", () => { row.dirty = true; });
  row.note.addEventListener("change", () => saveNote(row));
  row.note.addEventListener("keydown", event => { if (event.key === "Enter") saveNote(row); });
  // Leaving the field retries a failed save, or picks up a note saved elsewhere.
  row.note.addEventListener("blur", () => {
    if (row.dirty) saveNote(row);
    else row.note.value = row.data.note;
  });
  // Shows the folded columns when the table is narrow.
  row.under = el("span", "narrow");
  row.applied = el("span");
  row.score = el("span");
  row.verdict = el("span");
  apply(row, data);
  return row;
}

function jobCell(row, table) {
  const under = el("div", "note", row.data.company);
  if (row.data.url) {
    const link = el("a", "", "apply ↗");
    Object.assign(link, {href: row.data.url, target: "_blank", rel: "noreferrer"});
    under.append(" · ", link);
  }
  under.append(row.under);
  const cell = el("td");
  cell.append(table.open(row, row.data.title), under);
  return cell;
}

// This year's dates drop the year to save width.
function sentCell(row) {
  const sent = row.data.sent;
  const cell = el("span", "", sent.startsWith(String(new Date().getFullYear())) ? sent.slice(5) : sent);
  cell.title = sent;
  return cell;
}

// Every stored digit, so 0.25 is not shown as 0.3.
const factorText = factor => "×" + (Number.isInteger(factor) ? factor.toFixed(1) : String(factor));

function detail(data) {
  const head = el("div", "note", data.company + " · " + data.profile);
  if (!data.breakdown) return [head, box("", [el("div", "", "No score is stored for this job.")])];
  // Older scoring rules stored fewer parts.
  const part = name => data.breakdown[name] ?? 0;
  const tier = data.breakdown.matched_tier ?? null;
  const skills = (data.breakdown.skills ?? []).map(skill =>
    line(skill.name + " · in " + skill.location, factorText(skill.factor ?? 0), "skill"));
  const penalty = part("language_penalty");
  return [head, box("", [
    line("Role title" + (tier === null ? " (no tier)" : " (tier " + tier + ")"), part("role_points")),
    line("Skills", part("skills_fit")),
    ...skills,
    line("Other-language penalty", penalty ? "−" + penalty : 0),
    line("Fit", part("fit")),
    line("Region known", part("region_known")),
    line("Pay listed", part("pay_listed")),
    line("Total", data.breakdown.total ?? data.score, "total"),
  ]), el("div", "note", "Profile v" + data.profile_version + ", scored " + data.scored)];
}

// Good and bad counts for each key, from the rows that have a verdict.
function verdictBox(title, marked, keysOf, order) {
  const counts = new Map();
  marked.forEach(data => keysOf(data).forEach(name => {
    const count = counts.get(name) || {good: 0, bad: 0};
    count[data.verdict]++;
    counts.set(name, count);
  }));
  const lines = [...counts.keys()].sort(order).map(name => {
    const node = el("div", "pair");
    const value = el("span");
    value.append(el("span", "good", "good " + counts.get(name).good), " · ", el("span", "bad", "bad " + counts.get(name).bad));
    node.append(el("span", "", name), value);
    return node;
  });
  return box(title, lines.length ? lines : [el("div", "note", "No verdicts yet")]);
}

// Highest first; "none" and "unknown" go last.
const rank = name => Number.isNaN(parseInt(name, 10)) ? -1 : parseInt(name, 10);
const highestFirst = (a, b) => rank(b) - rank(a);
const byName = (a, b) => a.toLowerCase().localeCompare(b.toLowerCase());

// The same bands as the feedback command: a full score joins the band below.
function band(data) {
  if (data.score === null) return "unknown";
  const low = Math.min(Math.floor(data.score / 10) * 10, 90);
  return low + "-" + (low === 90 ? 100 : low + 9);
}

function overview(shown) {
  const data = shown.map(row => row.data);
  // Status belongs to the job, so a job sent to two profiles counts once.
  const jobs = [...new Map(data.map(item => [jobKey(item), item])).values()];
  const scores = data.map(item => item.score).filter(score => score !== null);
  const average = scores.length ? Math.round(scores.reduce((sum, score) => sum + score, 0) / scores.length) : "–";
  const hidden = shown.length < rows.length;
  const byStatus = statuses
    .map(status => [status, jobs.filter(item => item.status === status).length])
    .filter(([, count]) => count)
    .map(([status, count]) => line(status, count));
  const marked = data.filter(item => item.verdict);
  return [
    ...(hidden ? [el("div", "note", "Filtered: " + shown.length + " of " + rows.length + " rows")] : []),
    tiles([["sent", jobs.length], ["applied", jobs.filter(item => item.applied_days !== null).length], ["avg match", average]]),
    box("By status", byStatus.length ? byStatus : [el("div", "note", "No jobs shown")]),
    verdictBox("Verdicts by match", marked, item => [band(item)], highestFirst),
    verdictBox("Verdicts by role tier", marked, item => [item.tier === null ? "none" : String(item.tier)], highestFirst),
    verdictBox("Verdicts by skill", marked, item => item.skills, byName),
  ];
}

const list = frame("jobs", {
  sort: {key: "sent", down: true},
  checks: true,
  empty: "No sent jobs to show.",
  // Equal rows fall back to newest, then highest match.
  tie: (a, b) => compare(b.data.sent, a.data.sent) || compare(b.data.score ?? -1, a.data.score ?? -1),
  columns: [
    {key: "sent", label: "Sent", down: true, cls: "num", sort: row => row.data.sent, cell: sentCell},
    {key: "profile", label: "Profile", cls: "wide", sort: row => row.data.profile.toLowerCase(), cell: row => row.data.profile},
    {key: "title", label: "Job", cls: "main", sort: row => row.data.title.toLowerCase(), cell: jobCell},
    {key: "score", label: "Match", down: true, sort: row => row.data.score ?? -1, cell: row => row.score},
    {label: "Verdict", cell: row => row.verdict},
    {key: "status", label: "Status", sort: row => statuses.indexOf(row.data.status), cell: row => row.status},
    {key: "applied", label: "Applied", down: true, cls: "num wide", sort: row => row.data.applied_days ?? -1, cell: row => row.applied},
    {label: "Note", cls: "grow", cell: row => row.note},
  ],
  title: row => row.data.title,
  detail: row => detail(row.data),
  overview,
  onChosen: chosen => ["bulk-status", "bulk-good", "bulk-bad", "bulk-clear"].forEach(id => { byId(id).disabled = !chosen.size; }),
});

function filter() {
  const profile = byId("job-profile").value;
  const status = byId("job-status").value;
  const verdict = byId("job-verdict").value;
  const visible = rows.filter(row => !(
    (profile && row.data.profile_id !== profile) ||
    (status && row.data.status !== status) ||
    (verdict && (row.data.verdict || "none") !== verdict)));
  list.show(visible);
}

byId("bulk-status").addEventListener("change", event => {
  if (event.target.value) saveChosen({status: event.target.value});
  event.target.value = "";
});
byId("bulk-good").addEventListener("click", () => saveChosen({verdict: "good"}));
byId("bulk-bad").addEventListener("click", () => saveChosen({verdict: "bad"}));
byId("bulk-clear").addEventListener("click", () => list.clear());

async function load() {
  list.empty("Loading…");
  showError("jobs-error", "");
  const data = await request("/api/rows");
  if (data.error) {
    showError("jobs-error", data.error);
    list.empty("No sent jobs to show.");
    return false;
  }
  statuses = data.statuses;
  statuses.forEach(status => {
    byId("job-status").append(el("option", "", status));
    byId("bulk-status").append(el("option", "", status));
  });
  const names = new Map(data.rows.map(row => [row.profile_id, row.profile]));
  names.forEach((name, id) => {
    const option = el("option", "", name);
    option.value = id;
    byId("job-profile").append(option);
  });
  rows = data.rows.map(build);
  list.empty("No sent jobs to show.");
  filter();
  return true;
}

["job-profile", "job-status", "job-verdict"].forEach(id => byId(id).addEventListener("change", () => { list.clear(); filter(); }));
list.show([]);

// Loaded once, so filters and typed notes stay. A failed load runs again.
let loading = null;
registerTab("jobs", {onShow: () => {
  loading = loading || load().then(ok => { if (!ok) loading = null; });
}});
