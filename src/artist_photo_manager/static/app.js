const workspace = document.querySelector(".workspace");
const csrf = workspace?.dataset.csrf || "";
const base = workspace?.dataset.base || "";
const imageFilename = workspace?.dataset.imageFilename || "artist.jpg";
const state = { scanId: null, report: null, available: false, writable: false, overrides: new Map(), uploads: new Map(), messages: {} };
let uploadPreviewUrl = "";

function tr(key, values = {}) {
  let message = state.messages[key] || key;
  Object.entries(values).forEach(([name, value]) => { message = message.replaceAll(`{${name}}`, String(value)); });
  return message;
}

function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>'"]/g, (character) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", "'": "&#39;", '"': "&quot;",
  })[character]);
}

async function api(url, options = {}) {
  const response = await fetch(url, { ...options, headers: { ...(options.headers || {}), "X-CSRF-Token": csrf } });
  let body = {};
  try { body = await response.json(); } catch {}
  if (response.status === 401) window.location.assign(`${base}/login`);
  if (!response.ok) throw new Error(body.detail || tr("http.error", { status: response.status }));
  return body;
}

function statusCounts() {
  return (state.report?.items || []).reduce((result, item) => {
    result[item.status] = (result[item.status] || 0) + 1;
    return result;
  }, {});
}

function guidanceDownload(ready) {
  if (!ready) return "";
  const enabled = state.available && state.writable && state.scanId;
  const explanation = !state.available ? tr("action.library_unavailable") : !state.writable ? tr("action.write_required") : tr("action.only_ready");
  return `<div class="guidance-action"><button type="button" class="primary guidance-download"${enabled ? "" : " disabled"}>${tr("guidance.download_now")}</button><small>${explanation}</small></div>`;
}

function refreshActions() {
  const counts = statusCounts();
  const ready = counts.ready || 0;
  const review = counts.review || 0;
  const button = document.querySelector("#apply");
  const help = document.querySelector("#download-help");
  const guidance = document.querySelector("#guidance");
  button.textContent = !state.report ? tr("action.download_ready") : ready ? tr("action.download_count", { count: ready }) : tr("action.none_ready");
  button.disabled = !state.available || !state.writable || !state.scanId || ready === 0;
  button.title = !state.available ? tr("action.library_unavailable") : !state.writable ? tr("action.write_required") : ready === 0 ? tr("action.none_ready") : "";

  help.className = "action-help";
  if (!state.available) {
    help.textContent = tr("action.library_unavailable"); help.classList.add("warning");
  } else if (!state.writable) {
    help.textContent = ready ? tr("action.read_only_ready", { count: ready }) : tr("action.read_only"); help.classList.add("warning");
  } else if (!state.report) {
    help.textContent = tr("action.analysis_safe");
  } else if (ready) {
    help.textContent = tr("action.safe_write", { filename: imageFilename }); help.classList.add("success");
  } else if (review) {
    help.textContent = tr("action.resolve_reviews", { count: review });
  } else {
    help.textContent = tr("action.no_new");
  }

  if (!state.report) { guidance.hidden = true; guidance.innerHTML = ""; return; }
  guidance.hidden = false;
  if (ready && review) {
    guidance.className = "guidance attention";
    guidance.innerHTML = `<span class="guidance-icon" aria-hidden="true">${ready}</span><div class="guidance-copy"><strong>${tr("guidance.ready_and_review_title", { count: ready })}</strong><p>${tr("guidance.ready_and_review", { count: review })}</p></div>${guidanceDownload(ready)}`;
  } else if (ready) {
    guidance.className = "guidance success";
    guidance.innerHTML = `<span class="guidance-icon" aria-hidden="true">✓</span><div class="guidance-copy"><strong>${tr("guidance.exact_title", { count: ready })}</strong><p>${tr("guidance.exact")}</p></div>${guidanceDownload(ready)}`;
  } else if (review) {
    guidance.className = "guidance attention";
    guidance.innerHTML = `<span class="guidance-icon" aria-hidden="true">!</span><div class="guidance-copy"><strong>${tr("guidance.review_title", { count: review })}</strong><p>${tr("guidance.review")}</p></div>`;
  } else {
    guidance.className = "guidance neutral";
    guidance.innerHTML = `<span class="guidance-icon" aria-hidden="true">✓</span><div class="guidance-copy"><strong>${tr("guidance.done_title")}</strong><p>${tr("guidance.done")}</p></div>`;
  }
}

async function loadStatus() {
  const access = document.querySelector("#access");
  try {
    const status = await api(`${base}/api/status`);
    state.available = status.available; state.writable = status.writable;
    document.querySelector("#root").textContent = status.root;
    document.querySelector("#artist-count").textContent = status.available ? status.artist_count : tr("status.unavailable");
    document.querySelector("#image-count").textContent = status.available ? status.image_count : "—";
    access.textContent = !status.available ? tr("access.unavailable") : status.writable ? tr("access.writable") : tr("access.read_only");
    access.className = `chip ${!status.available || !status.writable ? "warning" : "success"}`;
    refreshActions();
  } catch (error) {
    access.textContent = tr("access.check_failed"); document.querySelector("#status").textContent = error.message;
  }
}

async function waitForJob(jobId) {
  const status = document.querySelector("#status");
  for (;;) {
    const job = await api(`${base}/api/jobs/${encodeURIComponent(jobId)}`);
    status.textContent = `${job.message || job.status} · ${Number(job.progress) || 0}%`;
    if (["completed", "failed"].includes(job.status)) return job;
    await new Promise((resolve) => window.setTimeout(resolve, 1500));
  }
}

function renderReport() {
  const labels = { ready: tr("status.ready"), review: tr("status.review"), error: tr("status.error"), ignored_existing: tr("status.existing"), downloaded: tr("status.downloaded") };
  const report = state.report;
  if (!report) return;
  const counts = statusCounts();
  const summary = document.querySelector("#summary");
  summary.hidden = false;
  summary.innerHTML = Object.entries(counts).map(([name, count]) => `<span>${escapeHtml(labels[name] || name)}: ${Number(count)}</span>`).join("");
  const visible = report.items.filter((item) => item.status !== "ignored_existing");
  const results = document.querySelector("#results");
  if (!visible.length) { results.innerHTML = `<div class="empty">${tr("report.all_existing")}</div>`; refreshActions(); return; }
  results.innerHTML = visible.map((item) => {
    const match = item.match || {};
    const selectedManually = Boolean(match.selected_manually);
    const selectedUpload = Boolean(match.uploaded_manually);
    const photoSource = item.upload_token
      ? `${base}/api/uploads/${encodeURIComponent(item.upload_token)}`
      : item.local_photo
        ? `${base}/api/library-photo?folder=${encodeURIComponent(item.folder)}`
        : item.image_url
          ? `${base}/api/image?url=${encodeURIComponent(item.image_url)}`
          : "";
    const photo = photoSource
      ? `<img class="photo" src="${photoSource}" alt="${escapeHtml(tr("report.preview", { name: match.name || item.folder }))}" loading="lazy">`
      : '<div class="photo placeholder" aria-hidden="true">?</div>';
    const candidates = (item.candidates || []).map((candidate) => `<div class="candidate-option">
      <div class="candidate-photo loading" data-candidate-photo><span aria-hidden="true">…</span></div>
      <div class="candidate-copy"><strong>${escapeHtml(candidate.name)}</strong><a href="${escapeHtml(candidate.url)}" target="_blank" rel="noreferrer">${tr("review.view_lastfm")} ↗</a></div>
      <button type="button" class="secondary candidate-resolve" data-url="${escapeHtml(candidate.url)}">${tr("review.approve_candidate")}</button>
    </div>`).join("");
    const readyLabel = selectedManually ? tr("status.ready_reviewed") : tr("status.ready_automatic");
    const stateControl = item.status === "review"
      ? `<button type="button" class="state review review-toggle" aria-expanded="false">${tr("workflow.review")} <span aria-hidden="true">⌄</span></button>`
      : `<span class="state ${escapeHtml(item.status)}">${escapeHtml(item.status === "ready" ? readyLabel : labels[item.status] || item.status)}</span>`;
    const candidateField = candidates
      ? `<div class="candidate-section"><span class="review-label">${tr("review.found")}</span><div class="candidate-list">${candidates}</div></div>`
      : `<p class="no-candidates">${tr("review.no_candidates")}</p>`;
    const review = item.status === "review" ? `<div class="review-panel" hidden>
      <p>${candidates ? tr("review.instructions") : tr("review.manual_instructions")}</p>${candidateField}
      <details class="manual-review"${candidates ? "" : " open"}>
        <summary>${tr("review.manual_summary")}</summary>
        <div class="manual-fields">
          <label><span>${tr("review.link")}</span><input class="link" type="url" inputmode="url" autocomplete="off" placeholder="https://www.last.fm/music/..." maxlength="1000"></label>
          <div class="review-actions"><button type="button" class="primary manual-resolve">${tr("review.validate_manual")}</button><small>${tr("review.validation_help")}</small></div>
        </div>
      </details>
      <div class="upload-choice"><span>${tr("upload.or")}</span><button type="button" class="secondary upload-open">${tr("upload.open")}</button><small>${tr("upload.card_help")}</small></div>
    </div>` : "";
    const readyMessage = selectedUpload ? tr("upload.ready") : selectedManually ? tr("review.manual_ready") : tr("review.auto_ready");
    const readyNote = item.status === "ready" ? `<p class="ready-note"><span aria-hidden="true">✓</span>${readyMessage}</p>` : "";
    return `<article class="card" data-folder="${escapeHtml(item.folder)}">${photo}<div class="body">
      <div class="heading"><h2>${escapeHtml(item.folder)}</h2>${stateControl}</div>
      ${match.name && match.url ? `<p class="match">Last.fm: <a href="${escapeHtml(match.url)}" target="_blank" rel="noreferrer">${escapeHtml(match.name)}</a></p>` : ""}
      ${readyNote}${item.reason || item.error ? `<p class="reason">${escapeHtml(item.reason || item.error)}</p>` : ""}${review}
    </div></article>`;
  }).join("");
  refreshActions();
}

async function resolveReview(card, button, url) {
  const originalLabel = button.textContent;
  button.disabled = true; button.textContent = tr("review.validating");
  try {
    const resolved = await api(`${base}/api/resolve`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ folder: card.dataset.folder, url }) });
    const index = state.report.items.findIndex((item) => item.folder === card.dataset.folder);
    state.report.items[index] = { ...state.report.items[index], ...resolved };
    state.overrides.set(card.dataset.folder, url); renderReport();
  } catch (error) {
    window.alert(error.message); button.disabled = false; button.textContent = originalLabel;
  }
}

async function loadCandidatePreviews(panel) {
  if (panel.dataset.previewsLoaded === "true" || panel.dataset.previewsLoading === "true") return;
  const options = Array.from(panel.querySelectorAll(".candidate-option"));
  const urls = options.map((option) => option.querySelector(".candidate-resolve")?.dataset.url).filter(Boolean);
  if (!urls.length) return;
  panel.dataset.previewsLoading = "true";
  try {
    const response = await api(`${base}/api/candidates/preview`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ urls }),
    });
    const previews = new Map(response.items.map((item) => [item.requested_url, item]));
    options.forEach((option) => {
      const button = option.querySelector(".candidate-resolve");
      const photo = option.querySelector("[data-candidate-photo]");
      const preview = previews.get(button.dataset.url);
      photo.classList.remove("loading");
      if (preview?.image_url) {
        photo.innerHTML = `<img src="${base}/api/image?url=${encodeURIComponent(preview.image_url)}" alt="${escapeHtml(tr("report.preview", { name: preview.name }))}" loading="lazy">`;
        option.querySelector(".candidate-copy strong").textContent = preview.name;
      } else {
        photo.innerHTML = '<span aria-hidden="true">?</span>';
        if (preview?.error) photo.title = preview.error;
      }
    });
    panel.dataset.previewsLoaded = "true";
  } catch (error) {
    options.forEach((option) => {
      const photo = option.querySelector("[data-candidate-photo]");
      photo.classList.remove("loading"); photo.innerHTML = '<span aria-hidden="true">?</span>'; photo.title = error.message;
    });
  } finally {
    panel.dataset.previewsLoading = "false";
  }
}

function closeUploadDialog() {
  const dialog = document.querySelector("#photo-upload-dialog");
  if (uploadPreviewUrl) URL.revokeObjectURL(uploadPreviewUrl);
  uploadPreviewUrl = "";
  dialog?.close();
}

function openUploadDialog(card) {
  const dialog = document.querySelector("#photo-upload-dialog");
  const form = document.querySelector("#photo-upload-form");
  form.reset();
  form.dataset.folder = card.dataset.folder;
  document.querySelector("#upload-artist-name").textContent = card.dataset.folder;
  document.querySelector("#upload-preview").hidden = true;
  document.querySelector("#upload-error").hidden = true;
  document.querySelector("#upload-submit").disabled = false;
  dialog.showModal();
  document.querySelector("#photo-file").focus();
}

document.querySelector("#results")?.addEventListener("click", async (event) => {
  const toggle = event.target.closest(".review-toggle");
  if (toggle) {
    const panel = toggle.closest(".card")?.querySelector(".review-panel");
    if (!panel) return;
    const willOpen = panel.hidden; panel.hidden = !willOpen;
    toggle.setAttribute("aria-expanded", String(willOpen));
    if (willOpen) {
      panel.querySelector(".candidate-resolve, .link")?.focus();
      loadCandidatePreviews(panel);
    }
    return;
  }
  const candidateButton = event.target.closest(".candidate-resolve");
  if (candidateButton) {
    const card = candidateButton.closest(".card");
    await resolveReview(card, candidateButton, candidateButton.dataset.url);
    return;
  }
  const uploadButton = event.target.closest(".upload-open");
  if (uploadButton) {
    openUploadDialog(uploadButton.closest(".card"));
    return;
  }
  const button = event.target.closest(".manual-resolve");
  if (!button) return;
  const card = button.closest(".card");
  const url = card.querySelector(".link").value.trim();
  if (!url) { window.alert(tr("review.link_required")); return; }
  await resolveReview(card, button, url);
});

document.querySelectorAll(".upload-close").forEach((button) => button.addEventListener("click", closeUploadDialog));

document.querySelector("#photo-upload-dialog")?.addEventListener("click", (event) => {
  if (event.target === event.currentTarget) closeUploadDialog();
});

document.querySelector("#photo-file")?.addEventListener("change", (event) => {
  const file = event.target.files?.[0];
  const preview = document.querySelector("#upload-preview");
  const error = document.querySelector("#upload-error");
  if (uploadPreviewUrl) URL.revokeObjectURL(uploadPreviewUrl);
  uploadPreviewUrl = ""; error.hidden = true;
  if (!file) { preview.hidden = true; return; }
  if (!(["image/jpeg", "image/jpg", "image/pjpeg"].includes(file.type)) || file.size > 20 * 1024 * 1024) {
    preview.hidden = true; error.textContent = file.size > 20 * 1024 * 1024 ? tr("upload.too_large") : tr("upload.jpeg_only"); error.hidden = false; return;
  }
  uploadPreviewUrl = URL.createObjectURL(file);
  preview.querySelector("img").src = uploadPreviewUrl;
  document.querySelector("#upload-filename").textContent = file.name;
  document.querySelector("#upload-file-details").textContent = tr("upload.file_size", { size: (file.size / 1024 / 1024).toFixed(2) });
  preview.hidden = false;
});

document.querySelector("#photo-upload-form")?.addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const file = document.querySelector("#photo-file").files?.[0];
  const submit = document.querySelector("#upload-submit");
  const error = document.querySelector("#upload-error");
  if (!file) { error.textContent = tr("upload.required"); error.hidden = false; return; }
  const originalLabel = submit.textContent;
  submit.disabled = true; submit.textContent = tr("upload.validating"); error.hidden = true;
  const payload = new FormData();
  payload.append("scan_job_id", state.scanId);
  payload.append("folder", form.dataset.folder);
  payload.append("photo", file, file.name);
  try {
    const resolved = await api(`${base}/api/uploads`, { method: "POST", body: payload });
    const index = state.report.items.findIndex((item) => item.folder === form.dataset.folder);
    state.report.items[index] = { ...state.report.items[index], ...resolved };
    state.uploads.set(form.dataset.folder, resolved.upload_token);
    state.overrides.delete(form.dataset.folder);
    closeUploadDialog(); renderReport();
  } catch (uploadError) {
    error.textContent = uploadError.message; error.hidden = false;
    submit.disabled = false; submit.textContent = originalLabel;
  }
});

document.querySelector("#guidance")?.addEventListener("click", (event) => {
  if (event.target.closest(".guidance-download")) document.querySelector("#apply")?.click();
});

document.querySelector("#scan")?.addEventListener("click", async () => {
  const button = document.querySelector("#scan"); const status = document.querySelector("#status");
  button.disabled = true; state.scanId = null; state.report = null; state.overrides.clear(); state.uploads.clear(); refreshActions();
  try {
    const created = await api(`${base}/api/jobs/scan`, { method: "POST" }); state.scanId = created.id;
    const job = await waitForJob(created.id);
    if (job.status !== "completed") throw new Error(job.error || tr("scan.failed"));
    state.report = await api(`${base}/api/reports/scan/${encodeURIComponent(created.id)}`);
    status.textContent = statusCounts().review ? tr("scan.review_done") : tr("scan.ready_done"); renderReport();
  } catch (error) { status.textContent = error.message; } finally { button.disabled = false; }
});

document.querySelector("#apply")?.addEventListener("click", async () => {
  const ready = statusCounts().ready || 0;
  if (!window.confirm(tr("download.confirm", { count: ready, filename: imageFilename }))) return;
  const status = document.querySelector("#status");
  try {
    const created = await api(`${base}/api/jobs/apply`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ scan_job_id: state.scanId, overrides: Object.fromEntries(state.overrides), uploads: Object.fromEntries(state.uploads) }) });
    const job = await waitForJob(created.id);
    if (job.status !== "completed") throw new Error(job.error || tr("download.failed"));
    state.report = await api(`${base}/api/reports/apply/${encodeURIComponent(created.id)}`);
    state.scanId = null; state.overrides.clear(); state.uploads.clear(); renderReport(); status.textContent = tr("download.complete"); await loadStatus();
  } catch (error) { status.textContent = error.message; } finally { refreshActions(); }
});

async function initialize() {
  state.messages = await api(`${base}/api/messages`);
  document.querySelectorAll("[data-i18n]").forEach((element) => { element.textContent = tr(element.dataset.i18n); });
  await loadStatus();
}

initialize().catch((error) => { document.querySelector("#status").textContent = error.message; });
