from __future__ import annotations

import hashlib
import io

from PIL import Image, UnidentifiedImageError
import pillow_avif  # noqa: F401
import streamlit as st

from avif_to_pdf import (
    AvifToPdfConverter,
    PdfGenerationResult,
    natural_sort_key,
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
            return (img.format or "UNKNOWN").upper()
    except UnidentifiedImageError:
        return "INVALID"


def build_thumbnail(raw_bytes: bytes, max_width: int = 400) -> Image.Image | None:
    try:
        with Image.open(io.BytesIO(raw_bytes)) as img:
            thumb = img.copy()
            thumb.thumbnail((max_width, max_width))
            if thumb.mode not in ("RGB", "RGBA"):
                thumb = thumb.convert("RGB")
            return thumb
    except UnidentifiedImageError:
        return None


def compute_request_fingerprint(
    ordered_payloads: list[tuple[str, bytes]],
    *,
    avif_quality: int,
    resolution: float,
) -> str:
    hasher = hashlib.sha256()
    hasher.update(f"q={avif_quality}|dpi={resolution}".encode("utf-8"))
    for name, data in ordered_payloads:
        hasher.update(name.encode("utf-8"))
        hasher.update(str(len(data)).encode("utf-8"))
        hasher.update(hashlib.sha256(data).digest())
    return hasher.hexdigest()


def main() -> None:
    st.set_page_config(
        page_title="AVIF to PDF",
        page_icon="📄",
        layout="centered",
    )

    st.title("Screenshots to PDF")
    st.caption(
        "Drag and drop your screenshots below. Non-AVIF images are automatically "
        "converted to AVIF, then combined into a single downloadable PDF."
    )

    with st.sidebar:
        st.header("PDF Settings")
        raw_filename = st.text_input(
            "Output PDF filename",
            value="screenshots.pdf",
        )
        sort_mode = st.selectbox(
            "Page order",
            options=[
                "Natural filename order (1, 2, 10...)",
                "Upload order",
            ],
            index=0,
        )
        reverse_order = st.checkbox("Reverse page order", value=False)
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

    if not uploaded_files:
        st.session_state.pop("pdf_result", None)
        st.session_state.pop("pdf_fingerprint", None)
        st.info("Upload one or more screenshots to get started.")
        return

    ordered_files = list(uploaded_files)
    if sort_mode.startswith("Natural"):
        ordered_files.sort(key=lambda f: natural_sort_key(f.name))
    if reverse_order:
        ordered_files.reverse()

    ordered_payloads: list[tuple[str, bytes]] = [
        (uploaded.name, uploaded.getvalue()) for uploaded in ordered_files
    ]

    with st.expander(
        f"Uploaded screenshots ({len(ordered_payloads)})",
        expanded=len(ordered_payloads) <= 12,
    ):
        cols = st.columns(3)
        for idx, (name, raw_bytes) in enumerate(ordered_payloads):
            col = cols[idx % 3]
            fmt = detect_image_format(raw_bytes)
            badge = "Already AVIF" if fmt == "AVIF" else f"{fmt} -> AVIF"
            with col:
                thumb = build_thumbnail(raw_bytes)
                if thumb is not None:
                    st.image(thumb, width="stretch")
                else:
                    st.warning("Preview unavailable")
                st.caption(f"**{idx + 1}.** {name} (`{badge}`)")

    fingerprint = compute_request_fingerprint(
        ordered_payloads,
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

        try:
            result = converter.convert_images_to_pdf(
                ordered_payloads,
                sort_naturally=False,
                on_progress=update_progress,
            )
        except UnidentifiedImageError as exc:
            progress_bar.empty()
            st.error(f"One of the uploaded files is not a valid image: {exc}")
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
