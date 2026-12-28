const token = new URLSearchParams(location.search).get("token") || "";
const byId = id => document.getElementById(id);
const tabs = {};

function el(tag, cls, text) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text !== undefined) node.textContent = text;
  return node;
}

function showError(id, message) {
  byId(id).textContent = message;
  byId(id).hidden = !message;
}

// Resolves to the data, or to {error} when the request did not work.
async function request(path, body) {
  const options = {headers: {"X-Job-Digest-Token": token}};
  if (body) Object.assign(options, {method: "POST", body: JSON.stringify(body)});
  try {
    const response = await fetch(path, options);
    const data = await response.json();
    return response.ok ? data : {error: data.error};
  } catch {
    return {error: "Job Digest is not reachable. Is it still running?"};
  }
}

async function copy(text) {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    return false;
  }
}

function registerTab(name, hooks) {
  tabs[name] = hooks;
}

// Storage can be blocked; a pane then just starts open.
function remembered(name) {
  try {
    return localStorage.getItem("job-digest-" + name) === "shut";
  } catch {
    return false;
  }
}

function remember(name, shut) {
  try {
    localStorage.setItem("job-digest-" + name, shut ? "shut" : "open");
  } catch {}
}

// Returns a function that opens or shuts the pane.
function collapsible(name, target, button, apply, keeps = () => true) {
  // keep=false changes what is shown, not what the browser remembers.
  const set = (shut, keep = true) => {
    target.classList.toggle("shut", shut);
    button.setAttribute("aria-expanded", String(!shut));
    if (keep) remember(name, shut);
    apply(shut);
  };
  button.addEventListener("click", () => set(!target.classList.contains("shut"), keeps()));
  set(remembered(name));
  return set;
}

collapsible("menu", document.querySelector("nav"), byId("menu-toggle"), shut => {
  byId("menu-toggle").textContent = shut ? "›" : "‹";
  byId("menu-toggle").setAttribute("aria-label", shut ? "Expand menu" : "Collapse menu");
  document.querySelectorAll("[data-tab]").forEach(tab => {
    tab.textContent = shut ? tab.dataset.short : tab.title;
  });
});

document.querySelectorAll("[data-tab]").forEach(button => button.addEventListener("click", () => {
  document.querySelectorAll("[data-tab]").forEach(other => {
    const on = other === button;
    other.classList.toggle("on", on);
    on ? other.setAttribute("aria-current", "page") : other.removeAttribute("aria-current");
    byId("tab-" + other.dataset.tab).hidden = !on;
  });
  tabs[button.dataset.tab]?.onShow?.();
}));
