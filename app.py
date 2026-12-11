from __future__ import annotations

import base64
from dataclasses import dataclass
import hashlib
import io
from typing import Any, Literal

from PIL import Image, ImageOps, UnidentifiedImageError
import pillow_avif  # noqa: F401
import streamlit as st

from avif_to_pdf import (
    AvifToPdfConverter,
    PdfGenerationResult,
    natural_sort_key,
)
from ui_components import (
    render_clipboard_paste_area,
    render_sortable_image_grid,
)

SUPPORTED_EXTENSIONS = [
    "png",
    "jpg",
    "jpeg",
    "webp",
    "avif",
    "bmp",
    "tiff",
    "tif",
    "gif",
]

SORT_NATURAL = "Natural filename order (1, 2, 10...)"
SORT_UPLOAD = "Upload order"
SORT_CUSTOM = "Custom order (drag & drop)"
SORT_OPTIONS = [SORT_NATURAL, SORT_UPLOAD, SORT_CUSTOM]

_GENERIC_CLIPBOARD_NAMES = {
    "",
    "blob",
    "image",
    "image.png",
    "image.jpg",
    "image.jpeg",
    "image.webp",
    "image.avif",
    "image.gif",
    "image.bmp",
}

_FORMAT_EXTENSIONS = {
    "PNG": "png",
    "JPEG": "jpg",
    "WEBP": "webp",
    "AVIF": "avif",
    "BMP": "bmp",
    "TIFF": "tiff",
    "GIF": "gif",
}


@dataclass(frozen=True)
class ImageEntry:
    id: str
    name: str
    raw_bytes: bytes
    source: Literal["uploaded", "pasted"]
    image_format: str


def compute_image_id(raw_bytes: bytes) -> str:
    """Hash base64-encoded image bytes with SHA-256 and return the first 20 hex chars."""
    b64_bytes = base64.b64encode(raw_bytes)
    return hashlib.sha256(b64_bytes).hexdigest()[:20]


def format_bytes(num_bytes: int) -> str:
    size = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024.0 or unit == "GB":
            return f"{size:.1f} {unit}" if unit != "B" else f"{int(size)} B"
        size /= 1024.0
    return f"{num_bytes} B"


def normalize_pdf_filename(raw_name: str) -> str:
    cleaned = raw_name.strip() or "screenshots.pdf"
    if not cleaned.lower().endswith(".pdf"):
        cleaned = f"{cleaned}.pdf"
    return cleaned


def detect_image_format(raw_bytes: bytes) -> str:
    try:
        with Image.open(io.BytesIO(raw_bytes)) as img:
            fmt = (img.format or "UNKNOWN").upper()
            img.load()
            return fmt
    except (UnidentifiedImageError, OSError):
        return "INVALID"


def build_thumbnail_data_url(raw_bytes: bytes, max_width: int = 320) -> str | None:
    try:
        with Image.open(io.BytesIO(raw_bytes)) as img:
            transposed = ImageOps.exif_transpose(img)
            thumb = transposed.copy()
            if transposed is not img:
                transposed.close()
            thumb.thumbnail((max_width, max_width))

            buf = io.BytesIO()
            if thumb.mode in ("RGBA", "LA") or (
                thumb.mode == "P" and "transparency" in thumb.info
            ):
                if thumb.mode != "RGBA":
                    thumb = thumb.convert("RGBA")
                thumb.save(buf, format="PNG", optimize=True)
                mime = "image/png"
            else:
                if thumb.mode != "RGB":
                    thumb = thumb.convert("RGB")
                thumb.save(buf, format="JPEG", quality=82)
                mime = "image/jpeg"
            thumb.close()

            encoded = base64.b64encode(buf.getvalue()).decode("ascii")
            return f"data:{mime};base64,{encoded}"
    except (UnidentifiedImageError, OSError):
        return None


def get_cached_thumbnail(image_id: str, raw_bytes: bytes) -> str | None:
    cache: dict[str, str | None] = st.session_state.setdefault("thumb_cache", {})
    if image_id not in cache:
        cache[image_id] = build_thumbnail_data_url(raw_bytes)
    return cache[image_id]


def resolve_pasted_filename(raw_name: str, image_format: str, counter: int) -> str:
    cleaned = raw_name.strip()
    if cleaned.lower() not in _GENERIC_CLIPBOARD_NAMES:
        return cleaned
    ext = _FORMAT_EXTENSIONS.get(image_format.upper(), "png")
    return f"pasted_{counter}.{ext}"


def compute_request_fingerprint(
    ordered_entries: list[ImageEntry],
    *,
    avif_quality: int,
    resolution: float,
) -> str:
    hasher = hashlib.sha256()
    hasher.update(f"q={avif_quality}|dpi={resolution}".encode("utf-8"))
    for entry in ordered_entries:
        hasher.update(entry.id.encode("utf-8"))
        hasher.update(entry.name.encode("utf-8"))
    return hasher.hexdigest()


def sync_order_list(order: list[str], active_ids: list[str]) -> list[str]:
    active_set = set(active_ids)
    synced = [img_id for img_id in order if img_id in active_set]
    seen = set(synced)
    for img_id in active_ids:
        if img_id not in seen:
            synced.append(img_id)
            seen.add(img_id)
    return synced


def validate_reordered_ids(proposed_order: list[Any], active_ids: list[str]) -> list[str]:
    active_set = set(active_ids)
    validated: list[str] = []
    seen: set[str] = set()
    for item_id in proposed_order:
        if isinstance(item_id, str) and item_id in active_set and item_id not in seen:
            validated.append(item_id)
            seen.add(item_id)
    for item_id in active_ids:
        if item_id not in seen:
            validated.append(item_id)
            seen.add(item_id)
    return validated


def process_clipboard_paste(
    paste_payload: dict[str, Any],
    uploaded_ids: set[str],
) -> None:
    nonce = paste_payload.get("nonce")
    if nonce and nonce == st.session_state.get("last_paste_nonce"):
        return
    st.session_state["last_paste_nonce"] = nonce

    pasted_store: dict[str, ImageEntry] = st.session_state.setdefault(
        "pasted_images", {}
    )
    existing_ids = uploaded_ids | set(pasted_store.keys())

    added_count = 0
    duplicate_count = 0
    invalid_count = 0

    for item in paste_payload.get("images", []):
        if not isinstance(item, dict):
            continue
        data_b64 = item.get("dataBase64", "")
        if not isinstance(data_b64, str) or not data_b64:
            continue

        try:
            raw_bytes = base64.b64decode(data_b64, validate=True)
        except Exception:
            invalid_count += 1
            continue

        img_format = detect_image_format(raw_bytes)
        if img_format == "INVALID":
            invalid_count += 1
            continue

        img_id = compute_image_id(raw_bytes)
        if img_id in existing_ids:
            duplicate_count += 1
            continue

        counter = st.session_state.get("paste_counter", 0) + 1
        st.session_state["paste_counter"] = counter
        filename = resolve_pasted_filename(
            str(item.get("name", "")),
            img_format,
            counter,
        )
        pasted_store[img_id] = ImageEntry(
            id=img_id,
            name=filename,
            raw_bytes=raw_bytes,
            source="pasted",
            image_format=img_format,
        )
        existing_ids.add(img_id)
        added_count += 1

    if added_count > 0 and duplicate_count > 0:
        st.toast(
            f"Pasted {added_count} {'image' if added_count == 1 else 'images'} "
            f"({duplicate_count} duplicate skipped)."
        )
    elif added_count > 0:
        st.toast(
            f"Pasted {added_count} {'image' if added_count == 1 else 'images'} from clipboard."
        )
    elif duplicate_count > 0:
        st.toast("Skipped duplicate clipboard image (already added).")
    elif invalid_count > 0:
        st.warning("Clipboard content could not be decoded as a valid image.")


def main() -> None:
    st.set_page_config(
        page_title="AVIF to PDF",
        page_icon="📄",
        layout="centered",
    )

    if "pending_sort_mode" in st.session_state:
        st.session_state["sort_mode"] = st.session_state.pop("pending_sort_mode")
    if "pending_reverse_order" in st.session_state:
        st.session_state["reverse_order"] = st.session_state.pop(
            "pending_reverse_order"
        )

    st.session_state.setdefault("sort_mode", SORT_NATURAL)
    st.session_state.setdefault("reverse_order", False)
    st.session_state.setdefault("pasted_images", {})
    st.session_state.setdefault("arrival_order", [])
    st.session_state.setdefault("custom_order", [])
    st.session_state.setdefault("custom_order_dirty", False)

    st.title("Screenshots to PDF")
    st.caption(
        "Drag and drop screenshots or press Ctrl+V / Cmd+V to paste from your clipboard. "
        "Non-AVIF images are automatically converted to AVIF, then combined into a single downloadable PDF."
    )

    with st.sidebar:
        st.header("PDF Settings")
        raw_filename = st.text_input(
            "Output PDF filename",
            value="screenshots.pdf",
        )
        sort_mode = st.selectbox(
            "Page order",
            options=SORT_OPTIONS,
            key="sort_mode",
        )
        reverse_order = st.checkbox(
            "Reverse page order",
            key="reverse_order",
        )
        avif_quality = st.slider(
            "AVIF quality (for converted images)",
            min_value=1,
            max_value=100,
            value=80,
            help="Quality used when converting non-AVIF screenshots to AVIF.",
        )
        resolution = st.number_input(
            "PDF resolution (DPI)",
            min_value=72,
            max_value=600,
            value=300,
            step=1,
        )

    output_filename = normalize_pdf_filename(raw_filename)

    uploaded_files = st.file_uploader(
        "Drag and drop screenshots here",
        type=SUPPORTED_EXTENSIONS,
        accept_multiple_files=True,
        help="Upload one or more PNG, JPG, WebP, AVIF, BMP, TIFF, or GIF files.",
    )

    # Deduplicate uploaded files by content hash (first 20 chars of SHA-256 of base64).
    uploaded_entries: dict[str, ImageEntry] = {}
    duplicate_uploads = 0
    for uploaded in uploaded_files or []:
        raw_bytes = uploaded.getvalue()
        img_id = compute_image_id(raw_bytes)
        if img_id in uploaded_entries:
            duplicate_uploads += 1
            continue
        uploaded_entries[img_id] = ImageEntry(
            id=img_id,
            name=uploaded.name,
            raw_bytes=raw_bytes,
            source="uploaded",
            image_format=detect_image_format(raw_bytes),
        )

    paste_payload = render_clipboard_paste_area(key="clipboard_paste")
    if paste_payload is not None:
        process_clipboard_paste(paste_payload, set(uploaded_entries.keys()))

    pasted_store: dict[str, ImageEntry] = st.session_state["pasted_images"]

    # Merge uploaded and pasted images while deduplicating identical image content.
    active_by_id: dict[str, ImageEntry] = dict(uploaded_entries)
    cross_source_duplicates = 0
    for img_id, entry in pasted_store.items():
        if img_id in active_by_id:
            cross_source_duplicates += 1
            continue
        active_by_id[img_id] = entry

    total_duplicates = duplicate_uploads + cross_source_duplicates
    if total_duplicates > 0:
        st.caption(
            f"Skipped {total_duplicates} duplicate "
            f"{'image' if total_duplicates == 1 else 'images'} (matched by content hash)."
        )

    if not active_by_id:
        st.session_state.pop("pdf_result", None)
        st.session_state.pop("pdf_fingerprint", None)
        st.session_state["arrival_order"] = []
        st.session_state["custom_order"] = []
        st.session_state["custom_order_dirty"] = False
        st.session_state.pop("last_rendered_order", None)
        st.info(
            "Upload one or more screenshots or press Ctrl+V / Cmd+V to paste from your clipboard."
        )
        return

    # Prune stale thumbnails from cache.
    thumb_cache: dict[str, str | None] = st.session_state.setdefault("thumb_cache", {})
    for cached_id in list(thumb_cache.keys()):
        if cached_id not in active_by_id:
            thumb_cache.pop(cached_id, None)

    active_ids = list(active_by_id.keys())
    arrival_order = sync_order_list(st.session_state["arrival_order"], active_ids)
    st.session_state["arrival_order"] = arrival_order

    if sort_mode == SORT_CUSTOM and not st.session_state["custom_order_dirty"]:
        seed_order = st.session_state.get("last_rendered_order", arrival_order)
        custom_order = sync_order_list(seed_order, active_ids)
    else:
        custom_order = sync_order_list(st.session_state["custom_order"], active_ids)
    st.session_state["custom_order"] = custom_order

    if sort_mode == SORT_NATURAL:
        ordered_ids = sorted(
            active_ids,
            key=lambda img_id: natural_sort_key(active_by_id[img_id].name),
        )
    elif sort_mode == SORT_UPLOAD:
        ordered_ids = list(arrival_order)
    else:
        ordered_ids = list(custom_order)

    if reverse_order:
        ordered_ids = list(reversed(ordered_ids))

    st.session_state["last_rendered_order"] = ordered_ids
    ordered_entries = [active_by_id[img_id] for img_id in ordered_ids]

    pasted_active_count = sum(1 for entry in ordered_entries if entry.source == "pasted")

    with st.expander(
        f"Screenshots ({len(ordered_entries)})",
        expanded=len(ordered_entries) <= 12,
    ):
        action_cols = st.columns([1, 1])
        if pasted_active_count > 0:
            if action_cols[0].button(
                f"Clear pasted ({pasted_active_count})",
                width="stretch",
            ):
                st.session_state["pasted_images"] = {}
                st.rerun()
        if sort_mode == SORT_CUSTOM and st.session_state["custom_order_dirty"]:
            if action_cols[1].button("Reset custom order", width="stretch"):
                st.session_state["custom_order"] = list(arrival_order)
                st.session_state["custom_order_dirty"] = False
                st.rerun()

        grid_items = [
            {
                "id": entry.id,
                "name": entry.name,
                "badge": (
                    "Already AVIF"
                    if entry.image_format == "AVIF"
                    else f"{entry.image_format} -> AVIF"
                ),
                "is_avif": entry.image_format == "AVIF",
                "source": entry.source,
                "thumb_data_url": get_cached_thumbnail(entry.id, entry.raw_bytes),
            }
            for entry in ordered_entries
        ]

        reordered, removed = render_sortable_image_grid(
            grid_items,
            is_custom_order=(sort_mode == SORT_CUSTOM),
            key="sortable_image_grid",
        )

        if removed is not None and removed.get("nonce") != st.session_state.get(
            "last_remove_nonce"
        ):
            st.session_state["last_remove_nonce"] = removed.get("nonce")
            removed_id = removed.get("id")
            if isinstance(removed_id, str) and removed_id in pasted_store:
                pasted_store.pop(removed_id, None)
                st.rerun()

        if reordered is not None and reordered.get("nonce") != st.session_state.get(
            "last_reorder_nonce"
        ):
            st.session_state["last_reorder_nonce"] = reordered.get("nonce")
            proposed = reordered.get("order", [])
            if isinstance(proposed, list):
                validated = validate_reordered_ids(proposed, active_ids)
                st.session_state["custom_order"] = validated
                st.session_state["custom_order_dirty"] = True
                if sort_mode != SORT_CUSTOM:
                    st.session_state["pending_sort_mode"] = SORT_CUSTOM
                if reverse_order:
                    st.session_state["pending_reverse_order"] = False
                st.rerun()

    fingerprint = compute_request_fingerprint(
        ordered_entries,
        avif_quality=avif_quality,
        resolution=float(resolution),
    )

    if st.session_state.get("pdf_fingerprint") != fingerprint:
        st.session_state.pop("pdf_result", None)
        st.session_state.pop("pdf_fingerprint", None)

    if st.button("Generate PDF", type="primary", width="stretch"):
        progress_bar = st.progress(0.0, text="Starting conversion...")

        def update_progress(completed: int, total: int, message: str) -> None:
            ratio = min(max(completed / total, 0.0), 1.0) if total else 1.0
            progress_bar.progress(ratio, text=message)

        converter = AvifToPdfConverter(
            resolution=float(resolution),
            avif_quality=avif_quality,
        )

        ordered_payloads = [(entry.name, entry.raw_bytes) for entry in ordered_entries]

        try:
            result = converter.convert_images_to_pdf(
                ordered_payloads,
                sort_naturally=False,
                on_progress=update_progress,
            )
        except UnidentifiedImageError as exc:
            progress_bar.empty()
            st.error(f"One of the screenshots is not a valid image: {exc}")
            return
        except Exception as exc:
            progress_bar.empty()
            st.error(f"Failed to generate PDF: {exc}")
            return

        progress_bar.empty()
        st.session_state["pdf_result"] = result
        st.session_state["pdf_fingerprint"] = fingerprint

    result: PdfGenerationResult | None = st.session_state.get("pdf_result")
    if result is not None:
        st.success(
            f"PDF generated ({result.page_count} "
            f"{'page' if result.page_count == 1 else 'pages'}, "
            f"{format_bytes(len(result.pdf_bytes))})."
        )

        metric_cols = st.columns(3)
        metric_cols[0].metric("Pages", result.page_count)
        metric_cols[1].metric("Converted to AVIF", result.converted_count)
        metric_cols[2].metric("Already AVIF", result.already_avif_count)

        st.download_button(
            label=f"Download {output_filename}",
            data=result.pdf_bytes,
            file_name=output_filename,
            mime="application/pdf",
            type="primary",
            width="stretch",
            on_click="ignore",
        )

        with st.expander("Conversion details"):
            rows = [
                {
                    "Page": idx,
                    "Original File": img.name,
                    "Original Format": img.original_format,
                    "AVIF Step": "Converted" if img.was_converted else "Kept as AVIF",
                    "AVIF Size": format_bytes(len(img.avif_bytes)),
                }
                for idx, img in enumerate(result.images, start=1)
            ]
            st.dataframe(rows, hide_index=True, width="stretch")


if __name__ == "__main__":
    main()
