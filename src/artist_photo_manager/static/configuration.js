const shell = document.querySelector(".configuration");
const base = shell?.dataset.base || "";
const csrf = shell?.dataset.csrf || "";
const mode = shell?.dataset.mode || "setup";
let messages = {};

function tr(key) {
  return messages[key] || key;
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

document.querySelector("#test-directory")?.addEventListener("click", async (event) => {
  const button = event.currentTarget;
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
