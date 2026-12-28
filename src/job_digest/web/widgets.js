// Notifications, dialogs, the entry picker and the one way to write answers.

// Returns a function that changes the notification; .close() removes it.
function notify(text, kind) {
  const tray = byId("toasts");
  const node = el("div");
  const label = el("span");
  const close = el("button", "", "✕");
  close.setAttribute("aria-label", "Dismiss");
  node.setAttribute("role", "status");
  node.append(label, close);
  const remove = () => {
    node.remove();
    tray.hidden = !tray.querySelector(".toast");
  };
  close.addEventListener("click", remove);
  let timer;
  const set = (text, kind) => {
    clearTimeout(timer);
    label.textContent = text;
    node.className = "toast " + (kind === "bad" ? "failed" : kind || "");
    // A failure is shown even if its "Saving…" was dismissed.
    if (!node.isConnected && (kind !== "ok" || !label.dataset.seen)) tray.append(node);
    label.dataset.seen = "yes";
    tray.hidden = !tray.querySelector(".toast");
    if (kind === "ok") timer = setTimeout(remove, 6000);
  };
  set.close = remove;
  set(text, kind);
  return set;
}

byId("toasts-clear").addEventListener("click", () => {
  byId("toasts").querySelectorAll(".toast").forEach(node => node.remove());
  byId("toasts").hidden = true;
});

// Text that has been typed and is not in the answers file.
const unsaved = new Set();
window.addEventListener("beforeunload", event => { if (unsaved.size) event.preventDefault(); });

// Resolves to true for the second button.
function confirmBox(title, body, cancel, confirm) {
  return new Promise(resolve => {
    const box = el("dialog");
    const done = answer => {
      box.remove();
      resolve(answer);
    };
    const actions = el("div", "bar");
    const no = el("button", "", cancel);
    const yes = el("button", "primary", confirm);
    no.addEventListener("click", () => done(false));
    yes.addEventListener("click", () => done(true));
    box.addEventListener("cancel", () => done(false));
    actions.append(el("span", "sp"), no, yes);
    box.append(el("h2", "", title), ...body, actions);
    document.body.append(box);
    box.showModal();
  });
}

let writing = false;

// With a title, the entries are shown as they will be written before writing.
async function writeAnswers(changes, title) {
  if (writing) {
    notify("Still saving the last change. Press again in a moment.", "ok");
    return null;
  }
  writing = true;
  try {
    return await write(changes, title);
  } finally {
    writing = false;
  }
}

async function write(changes, title) {
  if (title) {
    const shown = await request("/api/save", {changes, write: false});
    if (shown.error) {
      notify(shown.error, "bad");
      return null;
    }
    const go = await confirmBox(title, [el("pre", "yaml", shown.preview)], "Back to edit", "Write to answers.yaml");
    if (!go) return null;
  }
  const note = notify("Saving to answers.yaml…", "busy");
  // Text typed now would not be in what is being saved.
  const open = [...byId("panel-body").querySelectorAll("input,textarea,select")].filter(node => !node.disabled);
  open.forEach(node => { node.disabled = true; });
  const data = await request("/api/save", {changes, write: true});
  open.forEach(node => { node.disabled = false; });
  if (data.error) {
    note(data.error, "bad");
    return null;
  }
  note("Saved to answers.yaml (backup kept)", "ok");
  if (data.warning) notify(data.warning, "bad");
  return data;
}

const closeMenus = () => document.querySelectorAll(".menu").forEach(menu => menu.remove());
document.addEventListener("click", closeMenus);

// A button that opens a searchable list of entries.
function picker(value, entries, choose, label) {
  let chosen = value;
  const open = el("button", "", (chosen || "choose entry…") + " ▾");
  open.setAttribute("aria-label", label);
  open.addEventListener("click", event => {
    event.stopPropagation();
    closeMenus();
    const menu = el("div", "menu");
    const search = el("input");
    const options = el("div", "options");
    search.placeholder = "Search name or question";
    const draw = () => {
      const wanted = search.value.toLowerCase();
      const hits = entries.filter(entry => (entry.id + " " + entry.question).toLowerCase().includes(wanted));
      options.replaceChildren(...hits.map(entry => {
        const option = el("button", entry.id === chosen ? "option on" : "option");
        option.append(el("span", "", entry.id), el("span", "note", entry.question));
        option.addEventListener("click", () => {
          closeMenus();
          chosen = entry.id;
          open.textContent = chosen + " ▾";
          choose(chosen);
        });
        return option;
      }));
      if (!hits.length) options.append(el("div", "note", "No entry matches"));
    };
    search.addEventListener("input", draw);
    search.addEventListener("keydown", event => { if (event.key === "Enter") options.querySelector("button")?.click(); });
    menu.addEventListener("click", inner => inner.stopPropagation());
    menu.addEventListener("keydown", inner => { if (inner.key === "Escape") closeMenus(); });
    menu.append(search, options);
    document.body.append(menu);
    draw();
    const at = open.getBoundingClientRect();
    const gap = 8;
    menu.style.left = Math.max(gap, Math.min(at.left, innerWidth - menu.offsetWidth - gap)) + "px";
    menu.style.top = (at.bottom + menu.offsetHeight > innerHeight ? Math.max(gap, at.top - menu.offsetHeight) : at.bottom) + "px";
    search.focus();
  });
  return open;
}

function field(label, control) {
  const node = el("label", "field");
  node.append(el("span", "note", label), control);
  return node;
}

function choice(options, value) {
  const node = el("select");
  options.forEach(([key, text]) => {
    const option = el("option", "", text);
    option.value = key;
    node.append(option);
  });
  node.value = value;
  return node;
}

// A text control that keeps what is typed in draft[name].
function draftInput(draft, name, rows) {
  const node = el(rows ? "textarea" : "input");
  if (rows) node.rows = rows;
  node.value = draft[name] || "";
  node.addEventListener("input", () => { draft[name] = node.value; });
  return node;
}

const slug = text => text.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^[-0-9]+|-$/g, "").slice(0, 40).replace(/-$/, "") || "answer";
const KINDS = [["fact", "fact"], ["choice", "choice"], ["narrative", "narrative"]];
