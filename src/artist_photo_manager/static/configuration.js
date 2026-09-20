const shell = document.querySelector(".configuration");
const base = shell?.dataset.base || "";
const csrf = shell?.dataset.csrf || "";
const mode = shell?.dataset.mode || "setup";
let messages = {};
let browserState = null;

function tr(key, values = {}) {
  let message = messages[key] || key;
  Object.entries(values).forEach(([name, value]) => { message = message.replaceAll(`{${name}}`, String(value)); });
  return message;
}

async function request(url, body) {
  const response = await fetch(`${base}${url}`, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf },
    body: JSON.stringify(body),
  });
  let payload = {};
  try { payload = await response.json(); } catch {}
  if (!response.ok) throw new Error(payload.detail || `HTTP ${response.status}`);
  return payload;
}

function setupToken() {
  return mode === "setup" ? (document.querySelector("#setup-token")?.value || "") : "";
}

function showResult(element, ok, html) {
  element.hidden = false;
  element.className = `test-result ${ok ? "success" : "error"}`;
  element.innerHTML = html;
}

async function testDirectory(button = document.querySelector("#test-directory")) {
  const result = document.querySelector("#directory-result");
  button.disabled = true;
  try {
    const diagnostic = await request("/api/setup/directory-test", {
      path: document.querySelector("#music-root").value.trim(),
      setup_token: setupToken(),
    });
    const overall = diagnostic.readable
      ? diagnostic.writable ? tr("directory.write_ok") : tr("directory.write_failed")
      : tr("directory.invalid");
    const rows = diagnostic.checks.map((check) => `
      <li class="${check.ok ? "ok" : "failed"}">
        <span aria-hidden="true">${check.ok ? "✓" : "×"}</span>
        <div><strong>${tr(check.name)}</strong>${check.detail ? `<small>${escapeHtml(check.detail)}</small>` : ""}</div>
        <b>${check.ok ? tr("directory.ok") : tr("directory.failed")}</b>
      </li>`).join("");
    showResult(result, diagnostic.readable && diagnostic.writable, `<p>${overall}</p><ul>${rows}</ul>`);
  } catch (error) {
    showResult(result, false, `<p>${escapeHtml(error.message)}</p>`);
  } finally {
    button.disabled = false;
  }
}

document.querySelector("#test-directory")?.addEventListener("click", async (event) => {
  await testDirectory(event.currentTarget);
});

function permissionLabel(readable, writable) {
  if (!readable) return tr("browser.blocked");
  return writable ? tr("browser.read_write") : tr("browser.read_only");
}

function pathButton(entry, className = "") {
  return `<button type="button" class="${className}" data-path="${escapeHtml(entry.path)}">${escapeHtml(entry.name)}</button>`;
}

function renderDirectoryBrowser(payload) {
  browserState = payload;
  const shortcuts = document.querySelector("#directory-shortcuts");
  const breadcrumbs = document.querySelector("#directory-breadcrumbs");
  const list = document.querySelector("#directory-list");
  const status = document.querySelector("#directory-browser-status");
  const select = document.querySelector("#select-directory");

  shortcuts.innerHTML = payload.shortcuts.map((entry) => pathButton(entry, "shortcut-button")).join("");
  breadcrumbs.innerHTML = payload.breadcrumbs.map((entry) => pathButton(entry, "breadcrumb-button")).join('<span aria-hidden="true">›</span>');
  const parent = payload.parent
    ? `<button type="button" class="directory-entry parent-entry" data-path="${escapeHtml(payload.parent)}"><span class="folder-icon" aria-hidden="true">↰</span><span><strong>${tr("browser.up")}</strong><small>${escapeHtml(payload.parent)}</small></span></button>`
    : "";
  const directories = payload.directories.map((entry) => `
    <button type="button" class="directory-entry" data-path="${escapeHtml(entry.path)}"${entry.readable ? "" : " disabled"}>
      <span class="folder-icon" aria-hidden="true">▰</span>
      <span><strong>${escapeHtml(entry.name)}</strong><small>${permissionLabel(entry.readable, entry.writable)}</small></span>
      <span aria-hidden="true">›</span>
    </button>`).join("");
  list.innerHTML = parent + directories || `<div class="browser-empty">${tr("browser.empty")}</div>`;
  status.textContent = payload.truncated ? tr("browser.truncated", { limit: payload.limit }) : "";
  status.className = "browser-status";
  document.querySelector("#directory-current").textContent = payload.path;
  document.querySelector("#directory-permissions").textContent = permissionLabel(payload.readable, payload.writable);
  select.disabled = !payload.readable;
}

async function loadDirectory(path) {
  const status = document.querySelector("#directory-browser-status");
  const list = document.querySelector("#directory-list");
  status.textContent = tr("browser.loading");
  status.className = "browser-status";
  list.innerHTML = '<div class="browser-loading" aria-hidden="true"></div>';
  document.querySelector("#select-directory").disabled = true;
  try {
    const payload = await request("/api/setup/directory-browse", {
      path,
      setup_token: setupToken(),
    });
    renderDirectoryBrowser(payload);
  } catch (error) {
    status.textContent = error.message;
    status.className = "browser-status error";
    list.innerHTML = "";
  }
}

document.querySelector("#browse-directory")?.addEventListener("click", async () => {
  const dialog = document.querySelector("#directory-browser");
  dialog.showModal();
  const selected = document.querySelector("#music-root").value.trim();
  await loadDirectory(selected.startsWith("/") ? selected : "/");
});

document.querySelector("#close-directory-browser")?.addEventListener("click", () => {
  document.querySelector("#directory-browser").close();
});

document.querySelector("#directory-browser")?.addEventListener("click", async (event) => {
  if (event.target === event.currentTarget) { event.currentTarget.close(); return; }
  const navigation = event.target.closest("[data-path]");
  if (navigation && !navigation.disabled) await loadDirectory(navigation.dataset.path);
});

document.querySelector("#select-directory")?.addEventListener("click", async () => {
  if (!browserState?.path) return;
  document.querySelector("#music-root").value = browserState.path;
  document.querySelector("#directory-browser").close();
  await testDirectory();
});

document.querySelector("#test-api-key")?.addEventListener("click", async (event) => {
  const button = event.currentTarget;
  const result = document.querySelector("#api-key-result");
  button.disabled = true;
  try {
    const response = await request("/api/setup/lastfm-test", {
      api_key: document.querySelector("#api-key").value.trim(),
      setup_token: setupToken(),
    });
    showResult(result, response.ok, `<p>${escapeHtml(response.message)}</p>`);
  } catch (error) {
    showResult(result, false, `<p>${escapeHtml(error.message)}</p>`);
  } finally {
    button.disabled = false;
  }
});

function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>'"]/g, (character) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", "'": "&#39;", '"': "&quot;",
  })[character]);
}

fetch(`${base}/api/messages`).then((response) => response.json()).then((value) => {
  messages = value;
}).catch(() => {});
