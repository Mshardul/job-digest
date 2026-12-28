// The one list-and-details frame: every tab's table, paging and panel.
const PAGE_SIZES = [10, 25, 50, 100];
const frames = {};
let activeTab = "answer";

// On a small window the panel covers the list, so it starts closed.
const small = matchMedia("(max-width:800px)");
const setPanel = collapsible("panel", byId("side"), byId("panel-toggle"), shut => {
  byId("panel-toggle").textContent = shut ? "‹" : "›";
  byId("panel-toggle").setAttribute("aria-label", shut ? "Expand panel" : "Collapse panel");
}, () => !small.matches);
const fitPanel = () => setPanel(small.matches || remembered("panel"), false);
small.addEventListener("change", fitPanel);
fitPanel();

// One look for every score: 0 to 100, coloured by band.
function badge(value) {
  if (value === null) return el("span", "", "–");
  return el("span", "chip " + (value >= 80 ? "match" : value >= 50 ? "unsure" : "none"), String(value));
}

// The one good/bad pair.
function votes(label, chosen, pick) {
  const box = el("span", "acts");
  [["good", "✓"], ["bad", "✗"]].forEach(([value, mark]) => {
    const vote = el("button", chosen === value ? "vote on" : "vote", mark);
    vote.value = value;
    vote.title = value + " " + label;
    vote.setAttribute("aria-label", value + " " + label);
    vote.setAttribute("aria-pressed", String(chosen === value));
    vote.addEventListener("click", () => pick(value));
    box.append(vote);
  });
  return box;
}

function button(label, run, cls) {
  const node = el("button", cls, label);
  node.addEventListener("click", () => run(node));
  return node;
}

function copyButton(text, errorId) {
  const node = button("Copy", async () => {
    if (!await copy(text())) return showError(errorId, "The browser blocked copying.");
    node.textContent = "Copied";
    setTimeout(() => { node.textContent = "Copy"; }, 1200);
  });
  node.disabled = !text();
  return node;
}

function line(label, value, cls) {
  const node = el("div", cls ? "pair " + cls : "pair");
  node.append(el("span", "", label), el("span", "", String(value)));
  return node;
}

function box(title, lines) {
  const node = el("div", "box");
  if (title) node.append(el("h3", "", title));
  node.append(...lines);
  return node;
}

function tiles(entries) {
  const node = el("div", "tiles");
  entries.forEach(([label, value]) => {
    const tile = el("div", "tile");
    tile.append(el("b", "", String(value)), label);
    node.append(tile);
  });
  return node;
}

const compare = (a, b) => a > b ? 1 : a < b ? -1 : 0;

function storedSize(tab) {
  try {
    const size = Number(localStorage.getItem("job-digest-rows-" + tab));
    return PAGE_SIZES.includes(size) ? size : 50;
  } catch {
    return 50;
  }
}

// A tab that is not showing must not redraw the panel someone is typing in.
function renderPanel(tab) {
  if (tab !== activeTab) return;
  frames[tab]?.panel();
}

function frame(tab, config) {
  let rows = [];
  let page = 0;
  let size = storedSize(tab);
  let sort = {...config.sort};
  let selected = null;
  const chosen = new Set();
  // A row keeps its cells, so typed text survives sorting and paging.
  const built = new WeakMap();

  const mount = byId(tab + "-list");
  const scroll = el("div", "fill");
  const table = el("table");
  const head = el("tr");
  const thead = el("thead");
  const tbody = el("tbody");
  thead.append(head);
  table.append(thead, tbody);
  scroll.append(table);

  const count = el("span", "note");
  const range = el("span", "note");
  const sizes = el("select");
  sizes.setAttribute("aria-label", "Rows per page");
  PAGE_SIZES.forEach(value => sizes.append(el("option", "", String(value))));
  sizes.value = String(size);
  const prev = button("‹ Prev", () => { page--; draw(); });
  const next = button("Next ›", () => { page++; draw(); });
  const label = el("label", "note", "Rows ");
  label.append(sizes);
  const pager = el("div", "bar");
  pager.append(count, el("span", "sp"), range, label, prev, next);
  mount.append(scroll, pager);

  const pageRows = () => rows.slice(page * size, (page + 1) * size);

  const all = el("input");
  all.type = "checkbox";
  all.setAttribute("aria-label", "Select page");
  all.addEventListener("change", () => {
    pageRows().forEach(row => all.checked ? chosen.add(row) : chosen.delete(row));
    checks();
  });

  const headers = config.columns.map(column => {
    const th = el("th", column.cls);
    if (!column.key) {
      th.textContent = column.label;
      return {th, column};
    }
    const press = button(column.label, () => {
      sort = {key: column.key, down: sort.key === column.key ? !sort.down : Boolean(column.down)};
      page = 0;
      order();
      draw();
    });
    th.append(press);
    return {th, column, press};
  });
  if (config.checks) {
    const th = el("th");
    th.append(all);
    head.append(th);
  }
  head.append(...headers.map(item => item.th));

  function order() {
    const column = config.columns.find(item => item.key === sort.key);
    rows.sort((a, b) =>
      compare(column.sort(a), column.sort(b)) * (sort.down ? -1 : 1) ||
      (config.tie ? config.tie(a, b) : 0));
  }

  function build(row) {
    const tr = el("tr");
    let box = null;
    if (config.checks) {
      const td = el("td");
      box = el("input");
      box.type = "checkbox";
      box.setAttribute("aria-label", "Select: " + config.title(row));
      box.addEventListener("change", () => {
        box.checked ? chosen.add(row) : chosen.delete(row);
        checks();
      });
      td.append(box);
      tr.append(td);
    }
    config.columns.forEach(column => {
      const value = column.cell(row, list);
      const td = value instanceof HTMLTableCellElement ? value : el("td");
      if (td !== value) td.append(value);
      if (column.cls) td.classList.add(...column.cls.split(" "));
      tr.append(td);
    });
    tr.addEventListener("click", event => {
      // The links and controls in a row keep their own job.
      if (!event.target.closest("a,button,input,select,textarea,label")) list.select(row);
    });
    return {tr, box};
  }

  const node = row => {
    if (!built.has(row)) built.set(row, build(row));
    return built.get(row);
  };

  function checks() {
    pageRows().forEach(row => { if (config.checks) node(row).box.checked = chosen.has(row); });
    all.checked = pageRows().length > 0 && pageRows().every(row => chosen.has(row));
    count.textContent = chosen.size ? chosen.size + " selected" : "";
    if (config.onChosen) config.onChosen(chosen);
  }

  function mark() {
    pageRows().forEach(row => node(row).tr.classList.toggle("sel", row === selected));
  }

  function draw(keep) {
    page = Math.max(0, Math.min(page, Math.ceil(rows.length / size) - 1));
    const shown = pageRows();
    const top = scroll.scrollTop;
    if (shown.length) {
      tbody.replaceChildren(...shown.map(row => node(row).tr));
    } else {
      const tr = el("tr");
      const td = el("td", "note main", config.empty);
      td.colSpan = config.columns.length + (config.checks ? 1 : 0);
      tr.append(td);
      tbody.replaceChildren(tr);
    }
    scroll.scrollTop = keep ? top : 0;
    headers.forEach(({column, press}) => {
      if (!press) return;
      const on = column.key === sort.key;
      press.classList.toggle("sorted", on);
      press.textContent = column.label + (on ? (sort.down ? " ↓" : " ↑") : "");
    });
    range.textContent = rows.length ? (page * size + 1) + "–" + (page * size + shown.length) + " of " + rows.length : "0 of 0";
    prev.disabled = page === 0;
    next.disabled = (page + 1) * size >= rows.length;
    mark();
    checks();
    renderPanel(tab);
  }

  sizes.addEventListener("change", () => {
    size = Number(sizes.value);
    try {
      localStorage.setItem("job-digest-rows-" + tab, sizes.value);
    } catch {}
    page = 0;
    draw();
  });

  // Moves in the table's order, turning the page when needed.
  function step(by) {
    const at = rows.indexOf(selected) + by;
    if (at < 0 || at >= rows.length) return;
    const turned = Math.floor(at / size) !== page;
    selected = rows[at];
    page = Math.floor(at / size);
    draw(!turned);
    const tr = node(selected).tr;
    const above = tr.offsetTop - thead.offsetHeight;
    const below = tr.offsetTop + tr.offsetHeight - scroll.clientHeight;
    if (scroll.scrollTop > above) scroll.scrollTop = above;
    else if (scroll.scrollTop < below) scroll.scrollTop = below;
  }

  const list = {
    chosen,
    step,
    get selected() { return selected; },
    get rows() { return rows; },
    // keep=true leaves the page where it is, for a reload of the same list.
    show(fresh, keep) {
      rows = [...fresh];
      if (!keep) page = 0;
      order();
      if (!rows.includes(selected)) selected = null;
      [...chosen].forEach(row => { if (!rows.includes(row)) chosen.delete(row); });
      draw(keep);
    },
    select(row) {
      selected = selected === row ? null : row;
      if (selected) setPanel(false, !small.matches);
      mark();
      renderPanel(tab);
    },
    // Selects a row without toggling it off, after a reload.
    pick(row) {
      selected = row || null;
      mark();
      renderPanel(tab);
    },
    // Builds a changed row's cells again.
    renew(row) {
      built.delete(row);
      draw(true);
    },
    empty(text) {
      config.empty = text;
      draw(true);
    },
    clear() {
      chosen.clear();
      checks();
    },
    open(row, text) {
      const node = button(text, () => list.select(row), "open");
      return node;
    },
    panel() {
      byId("panel-title").textContent = selected ? config.title(selected) : "Overview";
      byId("panel-clear").hidden = !selected;
      byId("panel-moves").hidden = !selected;
      const at = rows.indexOf(selected);
      byId("panel-position").textContent = (at + 1) + " of " + rows.length;
      byId("panel-prev").disabled = at <= 0;
      byId("panel-next").disabled = at >= rows.length - 1;
      byId("panel-body").replaceChildren(...(selected ? config.detail(selected) : config.overview(rows)));
    },
  };
  frames[tab] = list;
  return list;
}

byId("panel-prev").addEventListener("click", () => frames[activeTab].step(-1));
byId("panel-next").addEventListener("click", () => frames[activeTab].step(1));
byId("panel-clear").addEventListener("click", () => {
  frames[activeTab].pick(null);
  if (small.matches) setPanel(true, false);
});
document.querySelectorAll("[data-tab]").forEach(tab => tab.addEventListener("click", () => {
  activeTab = tab.dataset.tab;
  renderPanel(activeTab);
}));
// The first tab is showing before its script has made its list.
queueMicrotask(() => renderPanel(activeTab));
