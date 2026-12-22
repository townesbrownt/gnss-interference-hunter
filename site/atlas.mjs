// The page: choices, loading, wording. Drawing belongs to the two views, which share one interface:
// region(box), show(grid, options), fit(bounds), bounds(), home(), zoom(factor), redraw().
import { dayScale, deltaScale, PAPER } from "./render.mjs";
import { eligible, share, summary, survives, STRIDE } from "./coverage.mjs";
import { REGIONS, KM_PER_DEG, date, place } from "./places.mjs";
import { createOutline } from "./outline.mjs";

const $ = id => document.getElementById(id);
const fmt = n => n.toLocaleString("en-US");
const picked = name => document.querySelector(`input[name=${name}]:checked`).value;
const kind = () => +picked("type");
const min = () => +$("support").value;
const compare = () => $("compare").checked;
const stress = () => compare() && $("stress").checked;
const options = () => ({ k: kind(), cutoff: min(), both: compare(), strict: stress(), marks: compare() ? [] : marks.filter(m => $(m.toggle).checked) });
const days = region => index.filter(e => e.region === region);

let marks = []; // everything pinned on the map: jammer estimates, then false positions
let index, grid, entry, previous, loading, view;
let wantComparison = false,
  playing = null,
  failed = false,
  pending = null, // the street map while it loads, so a second click does not start another
  notice = ""; // outlives a day that finishes loading while it is shown
const views = {};

function message(text) {
  $("message").hidden = !text;
  $("message").textContent = text;
}
function tip(text, px, py) {
  const el = $("tip"),
    { clientWidth: width, clientHeight: height } = $("frame");
  el.textContent = text;
  el.hidden = false;
  el.style.left = Math.max(6, Math.min(width - el.offsetWidth - 6, px + 13)) + "px";
  el.style.top = Math.max(6, Math.min(height - el.offsetHeight - 6, py + 13)) + "px";
}
const handlers = {
  onLeave: () => ($("tip").hidden = true),
  onInspect(lat, lon, px, py) {
    if (grid) tip(describe(grid.byId.get(h3.latLngToCell(lat, lon, 6))), px, py);
  },
  onMark: (mark, px, py) => tip(mark.text, px, py),
};
function describe(i) {
  const c = grid.counts,
    k = kind(),
    both = compare();
  if (i === undefined) return "No qualifying cell here";
  if (!eligible(c, i, min(), both)) return both ? "Insufficient coverage on one or both dates" : "Below the selected minimum";
  const fraction = j => c[j + k] + " of " + c[j] + " (" + ((100 * c[j + k]) / c[j]).toFixed(1) + "%)";
  const text = ["", "Affected", "Jamming", "Spoofing"][k] + " · " + fraction(i);
  if (!both) return text + "\nJamming " + c[i + 2] + " · Spoofing " + c[i + 3];
  const change = share(c, i, k, true) * 100;
  const verdict = !stress() ? "" : survives(c, i, k) ? "\nDirection survives check" : "\nWithin sensitivity limit";
  return `${text}\nEarlier · ${fraction(i + 4)}\nChange · ${change > 0 ? "+" : ""}${change.toFixed(1)} pp${verdict}`;
}
// The views draw marks without knowing what they stand for: a new kind of finding only needs an entry here.
const jammerMark = (s, i) => ({
  ...s,
  toggle: "rings",
  label: i + 1,
  color: PAPER.source,
  name: `Likely jammer ${i + 1}`,
  item: `${place(s.center)}, give or take ${s.radius} km`,
  text: `Likely jammer ${i + 1} · ${place(s.center)}\nProbably within ${s.radius} km\nSeen in ${s.windows} of 4 six-hour periods\nAn estimate, not a confirmed site`,
});
const spotMark = (s, i) => ({
  ...s,
  toggle: "falseSpots",
  label: String.fromCharCode(65 + i),
  color: PAPER.spot,
  name: `False position ${String.fromCharCode(65 + i)}`,
  item: `${place(s.center)}, claimed by ${s.aircraft} aircraft`,
  text: `False position ${String.fromCharCode(65 + i)} · ${place(s.center)}\n${s.aircraft} aircraft claimed this spot in crowds of 4 or more\nThe aircraft were really elsewhere`,
});

function focus({ toggle, center: [lat, lon], radius = 60 }) {
  $(toggle).checked = true;
  const y = (1.8 * radius) / KM_PER_DEG,
    x = y / Math.cos((lat * Math.PI) / 180);
  update();
  view.fit([lon - x, lat - y, lon + x, lat + y]);
}
function button(text, onclick) {
  return Object.assign(document.createElement("button"), { textContent: text, onclick });
}
function drawMarkLists() {
  const list = grid?.sources,
    latest = index.find(e => e.sources),
    recent = Date.now() - Date.parse(entry.day) < 9 * 864e5; // seven full days, then the next daily run
  $("rings").disabled = compare() || !list?.length;
  $("sourceNote").textContent = compare()
    ? "Hidden while comparing days."
    : list?.length
      ? "Select one to zoom in."
      : list
        ? "None passed the checks on this day. That cannot rule one out."
        : !index.some(e => e.region === entry.region && e.sources)
          ? "Not published here. Too few aircraft can be tracked without GPS to test an estimate."
          : entry.sources
            ? "Estimates could not be loaded. Choose the day again to retry."
            : recent
              ? "Held back for seven full days for safety."
              : "Not available for this day.";
  const spots = grid?.spots;
  $("falseSpots").disabled = compare() || !spots?.length;
  $("spotNote").textContent = compare()
    ? "Hidden while comparing days."
    : spots?.length
      ? "Many aircraft, far apart in height, claimed one spot at the same moment."
      : spots
        ? "None found on this day."
        : "Not checked for this day.";
  for (const [id, toggle] of [["sourceList", "rings"], ["spotList", "falseSpots"]]) {
    const at = [...$(id).children].findIndex(li => li.contains(document.activeElement));
    $(id).replaceChildren(
      ...(compare() ? [] : marks.filter(m => m.toggle === toggle)).map(m => {
        const item = document.createElement("li"),
          b = button("", () => focus(m));
        const pin = Object.assign(document.createElement("i"), { className: "pin", textContent: m.label });
        pin.style.background = m.color;
        b.append(pin, Object.assign(document.createElement("span"), { textContent: m.item }));
        item.append(b);
        return item;
      })
    );
    $(id).children[at]?.firstChild.focus({ preventScroll: true }); // rebuilding the list must not lose the keyboard's place
  }
  $("recent").hidden = !latest || entry.sources;
  if (latest) {
    $("recent").textContent = `See ${latest.region === entry.region ? "" : REGIONS[latest.region].name + " "}estimates for ${date(latest.day)} →`;
    $("recent").onclick = () => pick(latest);
  }
}

// One column per calendar day, so missing days show as gaps instead of closing up.
function drawDays() {
  const list = days(entry.region).reverse(),
    k = kind(),
    part = e => (e.counts?.[0] ? e.counts[k] / e.counts[0] : 0),
    top = Math.max(...list.map(part), 0.01);
  const byDay = new Map(list.map(e => [e.day, e])),
    columns = [];
  for (let t = Date.parse(list[0].day); t <= Date.parse(list.at(-1).day); t += 864e5) {
    const day = new Date(t).toISOString().slice(0, 10),
      e = byDay.get(day),
      label = document.createElement(e ? "label" : "div");
    if (e) {
      const input = Object.assign(document.createElement("input"), { type: "radio", name: "day", value: day, checked: e === entry });
      const percent = (100 * part(e)).toFixed(1) + "% of cells affected";
      input.setAttribute("aria-label", `${date(day)}, ${percent}${e.sources ? ", jammer estimates available" : ""}${e.spots ? ", false positions found" : ""}`);
      label.title = `${date(day)} · ${percent}`;
      const bar = document.createElement("i");
      bar.style.height = (100 * part(e)) / top + "%";
      const well = Object.assign(document.createElement("span"), { className: "well" });
      well.append(bar);
      label.append(input, well);
      label.classList.toggle("dot", e.sources);
      label.classList.toggle("falsified", e.spots > 0);
    } else label.title = date(day) + " · no data";
    const number = +day.slice(8);
    label.append(Object.assign(document.createElement("b"), { textContent: number }));
    if (number === 1 || !columns.length)
      label.append(Object.assign(document.createElement("small"), { textContent: date(day, { month: "short" }) }));
    columns.push(label);
  }
  const focused = document.activeElement?.name === "day";
  $("strip").replaceChildren(...columns);
  const now = $("strip").querySelector(":checked");
  if (focused) now.focus();
  $("strip").scrollLeft = now.parentElement.offsetLeft - $("strip").clientWidth / 2;
}

function update() {
  $("cutoff").textContent = min();
  if (!entry) return;
  const query = new URLSearchParams({ region: entry.region, day: entry.day, kind: "_ajs"[kind()], view: picked("view") });
  history.replaceState(null, "", "?" + query + location.hash);
  if (!grid) {
    view.show(null, options()); // never leave another day's cells under this day's title
    return message(notice || (failed ? "Could not load this day" : "Loading observations…"));
  }
  const both = compare(),
    strict = stress();
  const [n, hit] = summary(grid.tables, min(), kind(), both, strict);
  $("sensitivity").hidden = !both;
  $("summary").replaceChildren(
    Object.assign(document.createElement("b"), { textContent: fmt(hit) }),
    `of ${fmt(n)} cells ${strict ? "rose after the check" : both ? "rose" : "affected"}`
  );
  $("context").textContent = !n
    ? "No cells meet the selected coverage."
    : both
      ? "Shared coverage · " + date(previous.day) + " → " + date(entry.day)
      : fmt(grid.ids.length - n) + " published cells filtered out";
  $("scaleTitle").textContent = both ? "Change in affected share (pp)" : "Share of aircraft affected";
  $("scale").replaceChildren(
    ...(both ? deltaScale : dayScale).map(([name, color]) => {
      const item = document.createElement("span"),
        swatch = document.createElement("i");
      swatch.style.background = color;
      item.append(swatch, strict && name === "Equal" ? "Within limit" : name);
      return item;
    })
  );
  $("dateTitle").textContent = both ? date(previous.day) + " → " + date(entry.day) : date(entry.day) + " · UTC";
  drawMarkLists();
  message(n ? notice : "No cells meet this minimum");
  view.show(grid, options());
}

const before = e => {
  const list = days(e.region);
  return list[list.indexOf(e) + 1];
};
function load(e) {
  const worker = new Worker("data-worker.js");
  const job = new Promise((ok, fail) => {
    worker.onerror = fail;
    worker.onmessage = ({ data }) => (data.error ? fail(Error(data.error)) : ok(data));
  }).finally(() => worker.terminate());
  worker.postMessage({ entry: e, previous: before(e) });
  return Object.assign(job, { stop: () => worker.terminate() });
}

function show(data) {
  grid = data;
  marks = [...(grid.sources || []).map(jammerMark), ...(grid.spots || []).map(spotMark)];
  grid.byId = new Map(grid.ids.map((id, i) => [id, i * STRIDE]));
  $("compare").disabled = !data.hasPrevious;
  $("compare").checked = wantComparison && data.hasPrevious;
  if (previous && !data.hasPrevious) $("compareText").textContent = "Earlier data unavailable";
  update();
}

// data: the day's grid if it is already here. Without it the map is cleared until the job delivers.
function choose(e, job = load(e), data = null) {
  const moved = e.region !== entry?.region;
  entry = e;
  previous = before(e);
  grid = null;
  marks = [];
  failed = false;
  $("region").value = entry.region;
  $("dateTitle").textContent = date(e.day) + " · UTC";
  $("compare").disabled = true;
  $("compare").checked = false;
  $("sensitivity").hidden = true;
  $("compareText").textContent = previous ? "Compare with " + date(previous.day) : "No earlier date available";
  $("summary").textContent = "Loading observations…";
  $("context").textContent = "";
  $("sourceNote").textContent = "";
  $("sourceList").replaceChildren();
  $("spotNote").textContent = "";
  $("spotList").replaceChildren();
  $("recent").hidden = true;
  handlers.onLeave();
  drawDays();
  if (!data) update();
  if (moved) view.region(REGIONS[e.region].box);
  loading?.stop();
  loading = job;
  if (data) return show(data);
  job.then(
    data => {
      if (loading === job) show(data);
    },
    () => {
      if (loading !== job) return;
      failed = true;
      update();
      $("summary").textContent = "Data unavailable. Choose the day again to retry, or try another.";
    }
  );
}

// Step through the region's days. The next day loads while this one is shown, so the map never goes blank between them.
function pause() {
  playing = null;
  $("play").textContent = "Play days";
}
async function play() {
  if (playing) return pause();
  const run = (playing = {}),
    list = days(entry.region).reverse(),
    from = (list.indexOf(entry) + 1) % list.length;
  $("play").textContent = "Pause";
  for (const e of list.slice(from)) {
    const job = load(e);
    const [data] = await Promise.all([job.catch(() => null), new Promise(ok => setTimeout(ok, e === list[0] ? 0 : 1200))]);
    if (playing !== run) return job.stop();
    choose(e, job, data);
  }
  pause();
}

async function switchView() {
  const name = picked("view");
  if (name === "streets" && !views.streets) {
    // Unhide first: the map measures its container. Inert, so the outline underneath still works.
    $("streets").hidden = false;
    $("streets").inert = true;
    notice = "Loading streets…";
    update();
    try {
      pending ??= import("./streets.mjs").then(m => m.createStreets($("streets"), handlers)).finally(() => (pending = null));
      views.streets = await pending;
    } catch {
      if (picked("view") !== name) return; // changed back while loading
      $("streets").hidden = true;
      $("view").querySelector("[value=outline]").checked = true;
      const text = (notice = "Streets need an internet connection. Showing the outline.");
      update();
      setTimeout(() => {
        if (notice !== text) return;
        notice = "";
        update();
      }, 4000);
      return;
    }
    if (picked("view") !== name) return;
    $("streets").inert = false;
  }
  notice = "";
  handlers.onLeave();
  const bounds = view.bounds(),
    changed = view !== views[name];
  view = views[name];
  $("outline").hidden = name !== "outline";
  $("streets").hidden = name !== "streets";
  if (changed) {
    view.region(REGIONS[entry.region].box);
    if (bounds) view.fit(bounds);
  }
  update();
}

// A choice made by hand ends playback.
function pick(e) {
  pause();
  choose(e);
}
$("play").onclick = play;
$("plus").onclick = () => view?.zoom(1.6);
$("minus").onclick = () => view?.zoom(1 / 1.6);
$("home").onclick = () => entry && view.home();
$("support").oninput = $("stress").onchange = $("rings").onchange = $("falseSpots").onchange = update;
$("kind").onchange = () => {
  if (entry) drawDays();
  update();
};
$("compare").onchange = () => {
  wantComparison = compare();
  update();
};
$("region").onchange = () => {
  const list = days($("region").value);
  pick(list.find(e => e.day === entry.day) || list[0]);
};
$("strip").onchange = e => pick(days(entry.region).find(d => d.day === e.target.value));
// A radio button that is already chosen fires no change event, so a retry needs the click.
$("strip").onclick = e => {
  if (e.target.value !== entry.day) return;
  pause();
  if (failed || (grid && entry.sources && !grid.sources)) choose(entry);
};
$("view").onchange = () => entry && switchView();

try {
  const json = async path => {
    const r = await fetch(path);
    if (!r.ok) throw Error(path);
    return r.json();
  };
  const [data, polygons] = await Promise.all([json("data/index.json"), json("vendor/land.json")]);
  index = data.filter(e => Object.hasOwn(REGIONS, e.region)).sort((a, b) => b.day.localeCompare(a.day));
  if (!index.length) throw Error("empty index");
  view = views.outline = createOutline($("outline"), polygons, handlers);
  for (const [id, { name }] of Object.entries(REGIONS)) if (days(id).length) $("region").add(new Option(name, id));
  $("region").disabled = false;
  const query = new URLSearchParams(location.search),
    chosen = "_ajs".indexOf(query.get("kind") || "a");
  if (chosen > 0) $("kind").querySelector(`[value="${chosen}"]`).checked = true;
  if (query.get("view") === "streets") $("view").querySelector("[value=streets]").checked = true;
  const list = days(query.get("region"));
  choose(list.find(e => e.day === query.get("day")) || list[0] || days($("region").value)[0]);
  $("play").disabled = false;
  if (picked("view") === "streets") switchView();
  document.fonts.ready.then(() => view.redraw());
} catch (error) {
  console.error(error);
  message("Atlas unavailable");
  $("summary").textContent = "Serve the complete site over HTTP, including data and vendor files.";
}
