(() => {
  const panel = document.getElementById("spotify-history");
  const form = panel.querySelector("form");
  const list = panel.querySelector("ul");
  const refresh = panel.querySelector("[data-summary]");
  refresh.addEventListener("click", () => window.location.reload());
  const fields = JSON.parse(document.getElementById("spotify-fields").textContent);

  async function send(url, options) {
    const response = await fetch(url, options);
    if (response.status === 413) throw new Error("Upload exceeds the server limit.");
    if (!response.headers.get("content-type")?.includes("application/json")) {
      throw new Error("Refresh the page and try again.");
    }
    const result = await response.json();
    if (!response.ok || result.error) throw new Error(result.error || "Upload failed.");
    return result;
  }

  async function upload(file) {
    const status = document.createElement("li");
    list.append(status);
    const summaries = [];
    function show(message) {
      status.textContent = [file.name, ...summaries, message].filter(Boolean).join(" · ");
    }
    try {
      show("Reading…");
      const rows = JSON.parse(await file.text());
      if (!Array.isArray(rows) || !rows.length) throw new Error("Expected an array of Spotify listens.");
      for (let start = 0; start < rows.length; start += 10000) {
        const batch = rows.slice(start, start + 10000);
        show("Importing " + Math.min(start + batch.length, rows.length) + " / " + rows.length + "…");
        const body = new FormData();
        body.append("csrfmiddlewaretoken", form.elements.csrfmiddlewaretoken.value);
        body.append("history", new Blob([JSON.stringify(batch, fields)], {type: "application/json"}), "history.json");
        const {url} = await send(form.action, {method: "POST", body});
        let result;
        do {
          await new Promise(resolve => setTimeout(resolve, 1200));
          result = await send(url);
        } while (result.pending);
        summaries.push(result.summary);
      }
      show("");
    } catch (error) {
      status.classList.add("text-red-400");
      show(error instanceof SyntaxError ? "Invalid JSON. Choose an unzipped audio JSON file." : error.message);
    }
  }

  form.addEventListener("submit", async event => {
    event.preventDefault();
    const files = Array.from(form.elements.history.files);
    const button = form.querySelector("button");
    button.disabled = form.elements.history.disabled = true;
    refresh.hidden = true;
    list.replaceChildren();
    try {
      for (const file of files) await upload(file);
    } finally {
      button.disabled = form.elements.history.disabled = false;
      refresh.hidden = false;
    }
  });
})();
