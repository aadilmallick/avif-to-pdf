from __future__ import annotations

from typing import Any

import streamlit as st

_CLIPBOARD_PASTE_HTML = """
<div class="paste-bar" id="paste-bar" tabindex="0" role="region" aria-label="Clipboard paste area">
  <div class="paste-row">
    <div class="paste-text">
      <span class="paste-icon" aria-hidden="true">&#x1F4CB;</span>
      <span>Press <kbd>Ctrl+V</kbd> / <kbd>&#x2318;+V</kbd> anywhere to paste screenshots from your clipboard</span>
    </div>
    <button type="button" class="paste-btn" id="paste-btn">Paste from clipboard</button>
  </div>
  <div class="paste-status" id="paste-status" aria-live="polite"></div>
</div>
"""

_CLIPBOARD_PASTE_CSS = """
.paste-bar {
  box-sizing: border-box;
  width: 100%;
  padding: 0.65rem 0.9rem;
  border-radius: 0.5rem;
  border: 1px dashed var(--st-border-color, rgba(128, 128, 128, 0.4));
  background: var(--st-secondary-background-color, rgba(128, 128, 128, 0.08));
  color: var(--st-text-color, inherit);
  font-family: var(--st-font, system-ui, -apple-system, sans-serif);
  font-size: 0.875rem;
  transition: border-color 0.15s ease, background-color 0.15s ease;
}
.paste-bar:focus {
  outline: none;
  border-color: var(--st-primary-color, #ff4b4b);
}
.paste-bar.active {
  border-color: var(--st-primary-color, #ff4b4b);
  background: color-mix(in srgb, var(--st-primary-color, #ff4b4b) 10%, transparent);
}
.paste-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.75rem;
  flex-wrap: wrap;
}
.paste-text {
  display: flex;
  align-items: center;
  gap: 0.45rem;
  line-height: 1.4;
}
.paste-icon {
  font-size: 1rem;
}
kbd {
  display: inline-block;
  padding: 0.1rem 0.35rem;
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  font-size: 0.78rem;
  border-radius: 0.25rem;
  border: 1px solid var(--st-border-color, rgba(128, 128, 128, 0.4));
  background: var(--st-background-color, rgba(255, 255, 255, 0.6));
}
.paste-btn {
  cursor: pointer;
  padding: 0.35rem 0.75rem;
  border-radius: 0.4rem;
  border: 1px solid var(--st-border-color, rgba(128, 128, 128, 0.4));
  background: var(--st-background-color, #ffffff);
  color: var(--st-text-color, inherit);
  font-family: inherit;
  font-size: 0.82rem;
  font-weight: 500;
  white-space: nowrap;
  transition: border-color 0.15s ease, color 0.15s ease;
}
.paste-btn:hover {
  border-color: var(--st-primary-color, #ff4b4b);
  color: var(--st-primary-color, #ff4b4b);
}
.paste-status {
  margin-top: 0.35rem;
  font-size: 0.8rem;
  opacity: 0.8;
  min-height: 0;
}
.paste-status:empty {
  display: none;
}
"""

_CLIPBOARD_PASTE_JS = """
export default function(component) {
  const { setTriggerValue, parentElement } = component;
  const pasteBar = parentElement.querySelector("#paste-bar");
  const pasteBtn = parentElement.querySelector("#paste-btn");
  const statusEl = parentElement.querySelector("#paste-status");

  let statusTimer = null;

  function setStatus(message, clearAfterMs = 3500) {
    if (!statusEl) return;
    statusEl.textContent = message;
    if (statusTimer) {
      window.clearTimeout(statusTimer);
      statusTimer = null;
    }
    if (message && clearAfterMs > 0) {
      statusTimer = window.setTimeout(() => {
        statusEl.textContent = "";
      }, clearAfterMs);
    }
  }

  function flashBar() {
    if (!pasteBar) return;
    pasteBar.classList.add("active");
    window.setTimeout(() => pasteBar.classList.remove("active"), 350);
  }

  function blobToBase64(blob) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => {
        const result = typeof reader.result === "string" ? reader.result : "";
        const commaIdx = result.indexOf(",");
        resolve(commaIdx >= 0 ? result.slice(commaIdx + 1) : result);
      };
      reader.onerror = () => reject(reader.error || new Error("Failed to read clipboard image"));
      reader.readAsDataURL(blob);
    });
  }

  async function emitImages(files) {
    const encoded = [];
    for (const file of files) {
      try {
        const dataBase64 = await blobToBase64(file);
        if (dataBase64) {
          encoded.push({
            name: file.name || "",
            mimeType: file.type || "image/png",
            dataBase64,
          });
        }
      } catch (_err) {
        // Ignore unreadable item and continue with remaining images.
      }
    }
    if (encoded.length === 0) {
      setStatus("Could not read image data from clipboard.");
      return;
    }
    flashBar();
    setStatus(`Pasted ${encoded.length} ${encoded.length === 1 ? "image" : "images"} from clipboard.`);
    setTriggerValue("pasted", {
      nonce: `${Date.now()}-${Math.random().toString(36).slice(2, 10)}`,
      images: encoded,
    });
  }

  function extractClipboardImageFiles(clipboardData) {
    if (!clipboardData) return [];
    const files = [];
    if (clipboardData.items && clipboardData.items.length > 0) {
      for (const item of clipboardData.items) {
        if (item.kind === "file" && item.type && item.type.startsWith("image/")) {
          const file = item.getAsFile();
          if (file) files.push(file);
        }
      }
    }
    if (files.length === 0 && clipboardData.files && clipboardData.files.length > 0) {
      for (const file of clipboardData.files) {
        if (file.type && file.type.startsWith("image/")) {
          files.push(file);
        }
      }
    }
    return files;
  }

  function onWindowPaste(event) {
    const imageFiles = extractClipboardImageFiles(event.clipboardData);
    if (imageFiles.length === 0) {
      return;
    }
    event.preventDefault();
    emitImages(imageFiles);
  }

  // Ensure only one active paste listener exists across reruns.
  if (window.__avifToPdfPasteHandler) {
    window.removeEventListener("paste", window.__avifToPdfPasteHandler);
  }
  window.__avifToPdfPasteHandler = onWindowPaste;
  window.addEventListener("paste", onWindowPaste);

  async function onPasteButtonClick() {
    if (!navigator.clipboard || typeof navigator.clipboard.read !== "function") {
      setStatus("Clipboard API unavailable here — press Ctrl+V / Cmd+V directly to paste.");
      return;
    }
    try {
      const clipboardItems = await navigator.clipboard.read();
      const imageBlobs = [];
      for (const item of clipboardItems) {
        const imageType = item.types.find((t) => t.startsWith("image/"));
        if (imageType) {
          const blob = await item.getType(imageType);
          imageBlobs.push(blob);
        }
      }
      if (imageBlobs.length === 0) {
        setStatus("No image found in your clipboard.");
        return;
      }
      await emitImages(imageBlobs);
    } catch (_err) {
      setStatus("Clipboard read blocked by browser — press Ctrl+V / Cmd+V anywhere on the page.");
    }
  }

  if (pasteBtn) {
    pasteBtn.addEventListener("click", onPasteButtonClick);
  }

  return () => {
    if (window.__avifToPdfPasteHandler === onWindowPaste) {
      window.removeEventListener("paste", onWindowPaste);
      window.__avifToPdfPasteHandler = null;
    }
    if (pasteBtn) {
      pasteBtn.removeEventListener("click", onPasteButtonClick);
    }
    if (statusTimer) {
      window.clearTimeout(statusTimer);
    }
  };
}
"""

_SORTABLE_GRID_HTML = """
<div class="wrapper">
  <div class="hint" id="hint"></div>
  <div class="grid" id="grid" role="list"></div>
</div>
"""

_SORTABLE_GRID_CSS = """
.wrapper {
  font-family: var(--st-font, system-ui, -apple-system, sans-serif);
  color: var(--st-text-color, inherit);
}
.hint {
  font-size: 0.82rem;
  opacity: 0.78;
  margin-bottom: 0.65rem;
}
.grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 0.75rem;
}
@media (max-width: 640px) {
  .grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
@media (max-width: 400px) {
  .grid {
    grid-template-columns: 1fr;
  }
}
.card {
  position: relative;
  display: flex;
  flex-direction: column;
  border-radius: 0.5rem;
  border: 1px solid var(--st-border-color, rgba(128, 128, 128, 0.3));
  background: var(--st-secondary-background-color, rgba(128, 128, 128, 0.06));
  overflow: hidden;
  cursor: grab;
  user-select: none;
  transition: transform 0.12s ease, border-color 0.12s ease, box-shadow 0.12s ease, opacity 0.12s ease;
}
.card:hover {
  border-color: color-mix(in srgb, var(--st-primary-color, #ff4b4b) 55%, var(--st-border-color, gray));
}
.card:active {
  cursor: grabbing;
}
.card.dragging {
  opacity: 0.4;
  border-style: dashed;
}
.card.drag-over {
  border-color: var(--st-primary-color, #ff4b4b);
  box-shadow: 0 0 0 2px color-mix(in srgb, var(--st-primary-color, #ff4b4b) 30%, transparent);
  transform: translateY(-2px);
}
.card-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0.35rem 0.5rem;
  font-size: 0.76rem;
  border-bottom: 1px solid var(--st-border-color, rgba(128, 128, 128, 0.2));
}
.card-left {
  display: flex;
  align-items: center;
  gap: 0.35rem;
}
.drag-grip {
  opacity: 0.55;
  letter-spacing: -1px;
  font-weight: 700;
}
.page-num {
  font-weight: 600;
}
.card-right {
  display: flex;
  align-items: center;
  gap: 0.3rem;
}
.source-pill {
  font-size: 0.68rem;
  padding: 0.05rem 0.35rem;
  border-radius: 999px;
  background: color-mix(in srgb, var(--st-primary-color, #ff4b4b) 16%, transparent);
  color: var(--st-text-color, inherit);
}
.remove-btn {
  cursor: pointer;
  border: none;
  background: transparent;
  color: var(--st-text-color, inherit);
  opacity: 0.6;
  font-size: 0.95rem;
  line-height: 1;
  padding: 0.1rem 0.25rem;
  border-radius: 0.25rem;
}
.remove-btn:hover {
  opacity: 1;
  background: rgba(255, 75, 75, 0.15);
  color: var(--st-primary-color, #ff4b4b);
}
.thumb-wrap {
  display: flex;
  align-items: center;
  justify-content: center;
  height: 130px;
  padding: 0.4rem;
  background: var(--st-background-color, rgba(255, 255, 255, 0.5));
}
.thumb-wrap img {
  max-width: 100%;
  max-height: 100%;
  object-fit: contain;
  pointer-events: none;
  user-select: none;
  border-radius: 0.2rem;
}
.thumb-placeholder {
  font-size: 0.78rem;
  opacity: 0.65;
}
.card-footer {
  padding: 0.45rem 0.55rem;
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
}
.filename {
  font-size: 0.78rem;
  font-weight: 500;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.badge {
  align-self: flex-start;
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  font-size: 0.7rem;
  padding: 0.1rem 0.35rem;
  border-radius: 0.25rem;
  background: rgba(128, 128, 128, 0.14);
}
.badge.avif {
  background: rgba(34, 197, 94, 0.16);
}
"""

_SORTABLE_GRID_JS = """
export default function(component) {
  const { data, setTriggerValue, parentElement } = component;
  const hintEl = parentElement.querySelector("#hint");
  const gridEl = parentElement.querySelector("#grid");

  if (!gridEl) return;

  let currentItems = Array.isArray(data?.items) ? [...data.items] : [];
  let draggedId = null;

  if (hintEl) {
    hintEl.textContent = data?.is_custom_order
      ? "Custom order active — drag and drop cards to rearrange pages."
      : "Drag and drop any card to rearrange pages (switches to Custom order).";
  }

  function render() {
    gridEl.replaceChildren();

    currentItems.forEach((item, idx) => {
      const card = document.createElement("div");
      card.className = "card";
      card.setAttribute("role", "listitem");
      card.setAttribute("draggable", "true");
      card.dataset.id = item.id;
      card.dataset.index = String(idx);

      const header = document.createElement("div");
      header.className = "card-header";

      const left = document.createElement("div");
      left.className = "card-left";

      const grip = document.createElement("span");
      grip.className = "drag-grip";
      grip.setAttribute("aria-hidden", "true");
      grip.textContent = "⋮⋮";

      const pageNum = document.createElement("span");
      pageNum.className = "page-num";
      pageNum.textContent = `Page ${idx + 1}`;

      left.append(grip, pageNum);

      const right = document.createElement("div");
      right.className = "card-right";

      if (item.source === "pasted") {
        const pill = document.createElement("span");
        pill.className = "source-pill";
        pill.textContent = "Pasted";
        right.appendChild(pill);

        const removeBtn = document.createElement("button");
        removeBtn.type = "button";
        removeBtn.className = "remove-btn";
        removeBtn.setAttribute("draggable", "false");
        removeBtn.setAttribute("aria-label", `Remove ${item.name}`);
        removeBtn.title = "Remove pasted image";
        removeBtn.textContent = "×";
        removeBtn.addEventListener("mousedown", (e) => e.stopPropagation());
        removeBtn.addEventListener("click", (e) => {
          e.stopPropagation();
          e.preventDefault();
          setTriggerValue("removed", {
            nonce: `${Date.now()}-${Math.random().toString(36).slice(2, 10)}`,
            id: item.id,
          });
        });
        right.appendChild(removeBtn);
      }

      header.append(left, right);

      const thumbWrap = document.createElement("div");
      thumbWrap.className = "thumb-wrap";
      if (item.thumb_data_url) {
        const img = document.createElement("img");
        img.src = item.thumb_data_url;
        img.alt = item.name;
        img.setAttribute("draggable", "false");
        thumbWrap.appendChild(img);
      } else {
        const ph = document.createElement("span");
        ph.className = "thumb-placeholder";
        ph.textContent = "Preview unavailable";
        thumbWrap.appendChild(ph);
      }

      const footer = document.createElement("div");
      footer.className = "card-footer";

      const nameEl = document.createElement("div");
      nameEl.className = "filename";
      nameEl.title = item.name;
      nameEl.textContent = item.name;

      const badgeEl = document.createElement("span");
      badgeEl.className = item.is_avif ? "badge avif" : "badge";
      badgeEl.textContent = item.badge;

      footer.append(nameEl, badgeEl);
      card.append(header, thumbWrap, footer);

      card.addEventListener("dragstart", (e) => {
        draggedId = item.id;
        card.classList.add("dragging");
        if (e.dataTransfer) {
          e.dataTransfer.effectAllowed = "move";
          e.dataTransfer.setData("text/plain", item.id);
        }
      });

      card.addEventListener("dragover", (e) => {
        e.preventDefault();
        if (e.dataTransfer) {
          e.dataTransfer.dropEffect = "move";
        }
        const sourceId = draggedId || (e.dataTransfer ? e.dataTransfer.getData("text/plain") : "");
        if (sourceId && sourceId !== item.id) {
          card.classList.add("drag-over");
        }
      });

      card.addEventListener("dragleave", () => {
        card.classList.remove("drag-over");
      });

      card.addEventListener("drop", (e) => {
        e.preventDefault();
        card.classList.remove("drag-over");
        const sourceId = draggedId || (e.dataTransfer ? e.dataTransfer.getData("text/plain") : "");
        if (!sourceId || sourceId === item.id) return;

        const fromIdx = currentItems.findIndex((it) => it.id === sourceId);
        const toIdx = currentItems.findIndex((it) => it.id === item.id);
        if (fromIdx === -1 || toIdx === -1 || fromIdx === toIdx) return;

        const [moved] = currentItems.splice(fromIdx, 1);
        currentItems.splice(toIdx, 0, moved);
        draggedId = null;
        render();

        setTriggerValue("reordered", {
          nonce: `${Date.now()}-${Math.random().toString(36).slice(2, 10)}`,
          order: currentItems.map((it) => it.id),
        });
      });

      card.addEventListener("dragend", () => {
        draggedId = null;
        gridEl.querySelectorAll(".card").forEach((el) => {
          el.classList.remove("dragging", "drag-over");
        });
      });

      gridEl.appendChild(card);
    });
  }

  render();
}
"""

_clipboard_paste_component = st.components.v2.component(
    "avif_to_pdf_clipboard_paste",
    html=_CLIPBOARD_PASTE_HTML,
    css=_CLIPBOARD_PASTE_CSS,
    js=_CLIPBOARD_PASTE_JS,
    isolate_styles=True,
)

_sortable_grid_component = st.components.v2.component(
    "avif_to_pdf_sortable_grid",
    html=_SORTABLE_GRID_HTML,
    css=_SORTABLE_GRID_CSS,
    js=_SORTABLE_GRID_JS,
    isolate_styles=True,
)


def render_clipboard_paste_area(*, key: str = "clipboard_paste") -> dict[str, Any] | None:
    """Mount the global Ctrl+V / Cmd+V clipboard paste listener and return any new paste trigger."""
    result = _clipboard_paste_component(
        key=key,
        on_pasted_change=lambda: None,
        width="stretch",
        height="content",
    )
    pasted = getattr(result, "pasted", None)
    return pasted if isinstance(pasted, dict) else None


def render_sortable_image_grid(
    items: list[dict[str, Any]],
    *,
    is_custom_order: bool,
    key: str = "sortable_image_grid",
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """Mount the drag-and-drop sortable screenshot grid and return (reordered, removed) triggers."""
    result = _sortable_grid_component(
        key=key,
        data={"items": items, "is_custom_order": is_custom_order},
        on_reordered_change=lambda: None,
        on_removed_change=lambda: None,
        width="stretch",
        height="content",
    )
    reordered = getattr(result, "reordered", None)
    removed = getattr(result, "removed", None)
    return (
        reordered if isinstance(reordered, dict) else None,
        removed if isinstance(removed, dict) else None,
    )
