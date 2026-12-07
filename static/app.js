const els = {
  width: document.getElementById("width"),
  height: document.getElementById("height"),
  frameCode: document.getElementById("frameCode"),
  frameSuggest: document.getElementById("frameSuggest"),
  frameMeta: document.getElementById("frameMeta"),
  mountNeeded: document.getElementById("mountNeeded"),
  mountFields: document.getElementById("mountFields"),
  mountCode: document.getElementById("mountCode"),
  mountSuggest: document.getElementById("mountSuggest"),
  mountMeta: document.getElementById("mountMeta"),
  glassNeeded: document.getElementById("glassNeeded"),
  accessoriesNeeded: document.getElementById("accessoriesNeeded"),
  multiplier: document.getElementById("multiplier"),
  boxFrame: document.getElementById("boxFrame"),
  frameTabs: document.getElementById("frameTabs"),
  removeFrame: document.getElementById("removeFrame"),
  billTo: document.getElementById("billTo"),
  outputQuote: document.getElementById("outputQuote"),
  quoteStatus: document.getElementById("quoteStatus"),
  quoteBody: document.getElementById("quoteBody"),
};

let latestQuote = null;
let quoteRevision = 0;
let exporting = false;

const rand = (n) => Intl.NumberFormat("en-ZA", { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(n);
const rnum = (n, digits = 2) => Number(n).toLocaleString("en-ZA", { minimumFractionDigits: digits, maximumFractionDigits: digits });

function money(n) {
  return `R ${rand(n)}`;
}

function hide(node) {
  node.hidden = true;
  node.innerHTML = "";
}

async function search(kind, query) {
  const res = await fetch(`/api/${kind}?q=${encodeURIComponent(query)}`);
  return res.json();
}

function renderSuggest(container, rows, onPick) {
  container.replaceChildren();
  container.hidden = !rows.length;
  for (const row of rows) {
    const extra = row.material
      ? `${row.material} · ${row.width_mm} mm · R ${rand(row.base)} / m`
      : `${row.width_mm} × ${row.height_mm} mm · R ${rand(row.price)} / sheet`;
    const button = element("button", "", `${row.code} · ${row.description} · ${extra}`);
    button.type = "button";
    button.addEventListener("mousedown", (event) => event.preventDefault());
    button.addEventListener("click", () => onPick(row));
    container.append(button);
  }
}

function bindAutocomplete(input, suggest, kind, meta, formatter) {
  let timer = null;
  input.addEventListener("input", () => {
    clearTimeout(timer);
    meta.textContent = "";
    hide(suggest);
    const query = input.value.trim();
    const revision = frameViewRevision;
    if (query.length < 2) return;
    timer = setTimeout(async () => {
      try {
        const rows = await search(kind, query);
        if (revision !== frameViewRevision || query !== input.value.trim() ||
            document.activeElement !== input) return;
        renderSuggest(suggest, rows, (row) => {
          input.value = row.code;
          meta.textContent = formatter(row);
          hide(suggest);
          quote();
        });
      } catch {
        if (revision === frameViewRevision && query === input.value.trim()) hide(suggest);
      }
    }, 160);
  });
  input.addEventListener("blur", (event) => {
    if (!suggest.contains(event.relatedTarget)) hide(suggest);
  });
}

bindAutocomplete(els.frameCode, els.frameSuggest, "mouldings", els.frameMeta, (row) => {
  return `${row.description} · ${row.material} · ${row.width_mm} mm wide · R ${rand(row.base)} / m excl VAT`;
});

bindAutocomplete(els.mountCode, els.mountSuggest, "boards", els.mountMeta, (row) => {
  return `${row.description} · ${row.width_mm} × ${row.height_mm} mm · R ${rand(row.price)} / sheet excl VAT`;
});

els.mountNeeded.addEventListener("change", () => {
  els.mountFields.hidden = !els.mountNeeded.checked;
  quote();
});

const frameInputs = {
  width_mm: els.width,
  height_mm: els.height,
  frame_code: els.frameCode,
  mount_needed: els.mountNeeded,
  mount_code: els.mountCode,
  glass_needed: els.glassNeeded,
  accessories_needed: els.accessoriesNeeded,
  multiplier: els.multiplier,
  box_frame: els.boxFrame,
};

function readFrame() {
  return Object.fromEntries(Object.entries(frameInputs).map(([key, input]) =>
    [key, input.type === "checkbox" ? input.checked : input.value]));
}

const initialFrame = readFrame();
const frames = [{ ...initialFrame }];
let activeFrame = 0;
let frameViewRevision = 0;

function saveFrame() {
  frames[activeFrame] = {
    ...readFrame(),
    frameMeta: els.frameMeta.textContent,
    mountMeta: els.mountMeta.textContent,
  };
}

function showFrame(index, focusInput = false) {
  activeFrame = index;
  frameViewRevision++;
  const frame = frames[index];
  for (const [key, input] of Object.entries(frameInputs)) {
    if (input.type === "checkbox") input.checked = frame[key];
    else input.value = frame[key];
  }
  els.mountFields.hidden = !frame.mount_needed;
  els.frameMeta.textContent = frame.frameMeta || "";
  els.mountMeta.textContent = frame.mountMeta || "";
  hide(els.frameSuggest);
  hide(els.mountSuggest);
  renderTabs();
  if (focusInput) els.width.focus();
}

function renderTabs() {
  els.frameTabs.replaceChildren();
  frames.forEach((_, index) => {
    const button = element("button", "", `Frame ${index + 1}`);
    button.type = "button";
    button.setAttribute("aria-pressed", String(index === activeFrame));
    button.addEventListener("click", () => {
      saveFrame();
      showFrame(index);
      els.frameTabs.children[index].focus();
    });
    els.frameTabs.append(button);
  });
  const add = element("button", "", "+");
  add.type = "button";
  add.setAttribute("aria-label", "Add frame");
  add.addEventListener("click", () => {
    saveFrame();
    frames.push({ ...initialFrame });
    showFrame(frames.length - 1, true);
    quote();
  });
  els.frameTabs.append(add);
  els.removeFrame.hidden = frames.length === 1;
}

els.removeFrame.addEventListener("click", () => {
  if (frames.length === 1) return;
  frames.splice(activeFrame, 1);
  showFrame(Math.min(activeFrame, frames.length - 1), true);
  quote();
});

for (const input of Object.values(frameInputs)) {
  if (input !== els.mountNeeded) input.addEventListener("input", quote);
}

function element(tag, className, text = "") {
  const node = document.createElement(tag);
  node.className = className;
  node.textContent = text;
  return node;
}

function lineDetail(line) {
  if (line.type === "frame") {
    if (line.purchased_metres !== undefined) {
      const percent = Math.round(line.offcut_allowance * 100);
      return `${rnum(line.billed_metres, 1)} m billed (${line.required_metres} m required + ${percent}% of ${line.spare_metres} m spare from ${line.purchased_metres} m purchased) × R ${rand(line.base_per_m)} / m + 15% VAT`;
    }
    return `${line.billed_metres} m billed (${rnum(line.perimeter_metres, 3)} m perimeter + 0.5 m, rounded up) × R ${rand(line.base_per_m)} / m + 15% VAT`;
  }
  if (line.type === "mount_board") {
    const pct = (line.percent_used * 100).toFixed(1);
    if (line.full_sheet) {
      return `${pct}% of ${line.sheet_w_mm} × ${line.sheet_h_mm} mm sheet (over 50%, full sheet charged) + 15% VAT`;
    }
    return `${pct}% of ${line.sheet_w_mm} × ${line.sheet_h_mm} mm sheet at R ${rand(line.sheet_price)} + 15% VAT`;
  }
  if (line.type === "glass") {
    const minNote = line.minimum_applied ? ` · minimum R ${rand(line.minimum_excl)} applied` : "";
    return `${rnum(line.area_m2, 3)} m² × R ${rand(line.effective_rate)} / m² (${line.size_factor}× size factor)${minNote}`;
  }
  if (line.type === "accessories") {
    const rate = line.tier === "large" ? `R50 over ${line.threshold_m2} m²` : `R30 up to ${line.threshold_m2} m²`;
    return `${rnum(line.area_m2, 3)} m² · ${rate}`;
  }
  return "";
}

function costRow(title, amount, detail) {
  const row = element("div", "line");
  const heading = element("div", "line-top");
  heading.append(element("span", "", title), element("span", "", amount));
  row.append(heading);
  if (detail) row.append(element("p", "", detail));
  return row;
}

function renderQuote(data) {
  latestQuote = data.ok ? data : null;
  updateQuoteActions();
  els.quoteBody.replaceChildren();

  const items = data.items || [];
  const pricedCount = items.filter((item) => item.ok).length;
  const number = savedQuote ? `${savedQuote.number} · ` : "";
  els.quoteStatus.textContent = data.ok
    ? `${number}${items.length} ${items.length === 1 ? "frame" : "frames"}`
    : "Complete every frame to download a quote.";

  items.forEach((item, index) => {
    const name = `Frame ${index + 1}`;
    if (!item.ok) {
      els.quoteBody.append(element("p", "error", `${name}: ${item.errors.join(" ")}`));
      return;
    }
    const { width_mm, height_mm, box_frame } = item.frame;
    const moulding = item.lines[0];
    const row = costRow(
      `${name} · ${width_mm} × ${height_mm} mm`,
      money(item.totals.quote),
      `${moulding.code} · ${moulding.description}${box_frame ? " · Box frame" : ""}`,
    );
    const details = element("details", "frame-costs");
    details.open = items.length === 1;
    details.append(element("summary", "", "Cost breakdown"));
    for (const line of item.lines) {
      details.append(costRow(line.description, money(line.incl), lineDetail(line)));
    }
    details.append(costRow("Materials", money(item.totals.materials),
      `× ${item.totals.multiplier} for overcuts, mistakes and labour`));
    if (box_frame) details.append(costRow("Box frame (+10%)", money(item.totals.box_surcharge)));
    row.append(details);
    els.quoteBody.append(row);
  });

  if (pricedCount) {
    const total = element("div", "totals grand");
    total.append(element("span", "", data.ok ? "Quote total" : "Priced frames subtotal"),
      element("span", "", money(data.totals.quote)));
    els.quoteBody.append(total);
  }
}

let quoteTimer = null;
function quote() {
  clearTimeout(quoteTimer);
  const revision = ++quoteRevision;
  latestQuote = null;
  updateQuoteActions();
  const payload = currentPayload();
  if (frames.length === 1 && !payload.frames[0].frame_code.trim()) {
    els.quoteStatus.textContent = "Enter a frame code to cost this job.";
    els.quoteBody.replaceChildren();
    return;
  }
  els.quoteStatus.textContent = "Calculating quote…";
  els.quoteBody.replaceChildren();
  quoteTimer = setTimeout(async () => {
    try {
      const res = await fetch("/api/quote", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = await res.json();
      if (revision === quoteRevision) renderQuote(data);
    } catch {
      if (revision === quoteRevision) {
        els.quoteStatus.textContent = "Could not calculate the quote. Check that the app is running.";
      }
    }
  }, 180);
}

function currentPayload() {
  saveFrame();
  return {
    frames: frames.map(({ frameMeta, mountMeta, ...frame }) => frame),
    bill_to: els.billTo.value,
  };
}

els.outputQuote.addEventListener("click", async () => {
  if (!latestQuote || exporting || saving) return;
  exporting = true;
  const revision = quoteRevision;
  updateQuoteActions();
  try {
    const payload = currentPayload();
    let res;
    if (signedIn) {
      const saved = await storeDraft(payload);
      res = await fetch(`/api/archive/quotes/${encodeURIComponent(saved.number)}/pdf`);
    } else {
      res = await fetch("/api/quote.pdf", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
    }
    if (!res.ok) {
      const data = await res.json();
      if (revision === quoteRevision) {
        els.quoteStatus.textContent = (data.errors || [data.error || "Could not create the PDF."]).join(" ");
      }
      return;
    }
    const blob = await res.blob();
    const match = /filename="?([^"]+)"?/.exec(res.headers.get("Content-Disposition") || "");
    const name = match ? match[1] : "quote.pdf";
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = name;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    if (revision === quoteRevision) els.quoteStatus.textContent = `Downloaded ${name}`;
  } catch (error) {
    if (revision === quoteRevision) els.quoteStatus.textContent = error.message || "Could not download the PDF.";
  } finally {
    exporting = false;
    updateQuoteActions();
  }
});

const archive = Object.fromEntries([
  "saveQuote", "archiveSignOut", "archiveLogin", "archivePassword", "archivePanel",
  "archiveSearch", "archiveList", "archiveStatus", "newQuote",
].map((id) => [id, document.getElementById(id)]));
let signedIn = false;
let saving = false;
let savedQuote = null;
let savedDraft = null;
let searchRevision = 0;
let searchTimer = null;

function updateQuoteActions() {
  archive.saveQuote.hidden = !signedIn;
  archive.saveQuote.disabled = els.outputQuote.disabled = !latestQuote || exporting || saving;
  archive.newQuote.disabled = exporting || saving;
  archive.archiveSignOut.disabled = exporting || saving;
}

async function archiveRequest(path, options = {}) {
  const response = await fetch(`/api/archive/${path}`, options);
  const data = await response.json();
  if (response.status === 401 && signedIn) setSignedIn(false);
  if (!response.ok) throw new Error(data.error || "Could not access saved quotes.");
  return data;
}

function jsonPost(data) {
  return { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) };
}

function setSignedIn(value) {
  signedIn = value;
  archive.archiveLogin.hidden = value;
  archive.archivePanel.hidden = !value;
  archive.archiveSignOut.hidden = !value;
  archive.archiveStatus.textContent = value ? "" : "Sign in to save or reopen quotes.";
  archive.archiveList.replaceChildren();
  searchRevision++;
  updateQuoteActions();
}

async function refreshSavedQuotes() {
  const revision = ++searchRevision;
  const search = archive.archiveSearch.value.trim();
  try {
    const results = await archiveRequest(`quotes?q=${encodeURIComponent(search)}`);
    if (revision !== searchRevision) return;
    archive.archiveList.replaceChildren();
    for (const result of results) {
      const row = element("li", "");
      const button = element("button", "", `${result.number} · ${result.customer || "Unnamed customer"}`);
      const date = new Intl.DateTimeFormat("en-ZA", {
        dateStyle: "medium", timeZone: "Africa/Johannesburg",
      }).format(new Date(result.updated_at));
      button.type = "button";
      button.addEventListener("click", () => openSavedQuote(result.number));
      row.append(button, element("span", "meta", date));
      archive.archiveList.append(row);
    }
    archive.archiveStatus.textContent = results.length
      ? (search ? "Showing up to 10 matching quotes." : "Showing the 10 most recent saved quotes.")
      : (search ? "No matching quotes." : "No quotes saved yet.");
  } catch (error) {
    if (revision === searchRevision) archive.archiveStatus.textContent = error.message;
  }
}

async function storeDraft(payload) {
  const snapshot = JSON.stringify(payload);
  if (savedQuote && snapshot === savedDraft) return savedQuote;
  savedQuote = await archiveRequest("quotes", jsonPost({ ...payload, ...savedQuote }));
  savedDraft = snapshot;
  void refreshSavedQuotes();
  return savedQuote;
}

function canReplaceQuote() {
  if (exporting || saving) return false;
  const draft = currentPayload();
  const emptyDraft = JSON.stringify({ frames: [initialFrame], bill_to: "" });
  const snapshot = JSON.stringify(draft);
  return snapshot === savedDraft || snapshot === emptyDraft ||
    window.confirm("Discard unsaved changes to this quote?");
}

function loadDraft(draft, identity = null) {
  savedQuote = identity;
  frames.splice(0, frames.length, ...draft.frames.map((frame) => ({ ...initialFrame, ...frame })));
  els.billTo.value = draft.bill_to;
  showFrame(0);
  savedDraft = identity ? JSON.stringify(currentPayload()) : null;
  quote();
}

async function openSavedQuote(number) {
  if (!canReplaceQuote()) return;
  const previous = JSON.stringify(currentPayload());
  const identity = savedQuote;
  try {
    const result = await archiveRequest(`quotes/${encodeURIComponent(number)}`);
    if (!signedIn || savedQuote !== identity || previous !== JSON.stringify(currentPayload())) return;
    loadDraft(result, { number: result.number, version: result.version });
    els.width.focus();
  } catch (error) {
    archive.archiveStatus.textContent = error.message;
  }
}

archive.saveQuote.addEventListener("click", async () => {
  const revision = quoteRevision;
  saving = true;
  updateQuoteActions();
  try {
    const saved = await storeDraft(currentPayload());
    if (revision === quoteRevision) els.quoteStatus.textContent = `Saved ${saved.number}`;
  } catch (error) {
    if (revision === quoteRevision) els.quoteStatus.textContent = error.message;
  } finally {
    saving = false;
    updateQuoteActions();
  }
});

archive.archiveLogin.addEventListener("submit", async (event) => {
  event.preventDefault();
  const submit = event.submitter;
  if (submit) submit.disabled = true;
  try {
    await archiveRequest("session", jsonPost({ password: archive.archivePassword.value }));
    archive.archivePassword.value = "";
    setSignedIn(true);
    await refreshSavedQuotes();
  } catch (error) {
    archive.archiveStatus.textContent = error.message;
  } finally {
    if (submit) submit.disabled = false;
  }
});

archive.archiveSignOut.addEventListener("click", async () => {
  if (!canReplaceQuote()) return;
  try {
    await archiveRequest("session", { method: "DELETE" });
    loadDraft({ frames: [initialFrame], bill_to: "" });
    setSignedIn(false);
  } catch (error) {
    archive.archiveStatus.textContent = error.message;
  }
});

archive.newQuote.addEventListener("click", () => {
  if (!canReplaceQuote()) return;
  loadDraft({ frames: [initialFrame], bill_to: "" });
  els.width.focus();
});

archive.archiveSearch.addEventListener("input", () => {
  clearTimeout(searchTimer);
  searchRevision++;
  searchTimer = setTimeout(refreshSavedQuotes, 180);
});

renderTabs();
quote();
archiveRequest("session").then(({ signed_in }) => {
  setSignedIn(signed_in);
  if (signed_in) void refreshSavedQuotes();
}).catch((error) => {
  setSignedIn(false);
  archive.archiveStatus.textContent = error.message;
});
