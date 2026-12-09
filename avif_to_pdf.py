# /// script
# requires-python = ">=3.14"
# dependencies = [
#     "pillow>=12.2.0",
#     "pillow-avif-plugin>=1.5.5",
# ]
# ///

from collections.abc import Callable, Sequence
from dataclasses import dataclass
import io
from pathlib import Path
import re
import sys
from typing import IO

from PIL import Image, ImageOps
import pillow_avif  # noqa: F401


def natural_sort_key(path: Path | str) -> list[int | str]:
    stem = path.stem if isinstance(path, Path) else Path(path).stem
    parts = re.split(r"(\d+)", stem)
    return [int(p) if p.isdigit() else p.lower() for p in parts]


@dataclass(frozen=True)
class ProcessedImage:
    """Represents a single input image after ensuring it is in AVIF format."""

    name: str
    avif_name: str
    original_format: str
    was_converted: bool
    avif_bytes: bytes


@dataclass(frozen=True)
class PdfGenerationResult:
    """Result returned by converting a batch of images to AVIF and compiling a PDF."""

    pdf_bytes: bytes
    images: list[ProcessedImage]

    @property
    def page_count(self) -> int:
        return len(self.images)

    @property
    def converted_count(self) -> int:
        return sum(1 for img in self.images if img.was_converted)

    @property
    def already_avif_count(self) -> int:
        return sum(1 for img in self.images if not img.was_converted)


class AvifToPdfConverter:
    """Converts images to AVIF (when needed) and combines AVIF images into a single PDF."""

    def __init__(
        self,
        *,
        resolution: float = 300.0,
        avif_quality: int = 80,
        background_color: tuple[int, int, int] = (255, 255, 255),
    ) -> None:
        self.resolution = resolution
        self.avif_quality = avif_quality
        self.background_color = background_color

    @staticmethod
    def _read_bytes(source: bytes | Path | IO[bytes]) -> bytes:
        if isinstance(source, bytes):
            return source
        if isinstance(source, Path):
            return source.read_bytes()
        data = source.read()
        if isinstance(data, memoryview):
            return data.tobytes()
        return bytes(data)

    def ensure_avif(
        self,
        source: bytes | Path | IO[bytes],
        name: str = "image",
    ) -> ProcessedImage:
        """Return AVIF bytes for an image, converting it only if it is not already AVIF."""
        raw_bytes = self._read_bytes(source)
        avif_name = f"{Path(name).stem}.avif"

        with Image.open(io.BytesIO(raw_bytes)) as img:
            original_format = (img.format or "UNKNOWN").upper()

            if original_format == "AVIF":
                return ProcessedImage(
                    name=name,
                    avif_name=avif_name,
                    original_format=original_format,
                    was_converted=False,
                    avif_bytes=raw_bytes,
                )

            transposed = ImageOps.exif_transpose(img)
            if transposed.mode == "P" and "transparency" in transposed.info:
                converted_img = transposed.convert("RGBA")
            else:
                converted_img = transposed

            buf = io.BytesIO()
            converted_img.save(buf, format="AVIF", quality=self.avif_quality)
            if converted_img is not img:
                converted_img.close()
            if transposed is not img and transposed is not converted_img:
                transposed.close()

            return ProcessedImage(
                name=name,
                avif_name=avif_name,
                original_format=original_format,
                was_converted=True,
                avif_bytes=buf.getvalue(),
            )

    def prepare_pdf_page(self, image: Image.Image) -> Image.Image:
        """Convert an opened Pillow image into an RGB page suitable for PDF embedding."""
        transposed = ImageOps.exif_transpose(image)
        working = transposed

        if working.mode == "P" and "transparency" in working.info:
            working = working.convert("RGBA")

        # PDFs require RGB/RGBA-compatible formats
        if working.mode in ("RGBA", "LA"):
            background = Image.new("RGB", working.size, self.background_color)
            background.paste(
                working,
                mask=working.getchannel("A"),
            )
            result = background
        else:
            result = working.convert("RGB")

        if working is not image and working is not transposed and working is not result:
            working.close()
        if transposed is not image and transposed is not result:
            transposed.close()

        return result

    def avifs_to_pdf_bytes(
        self,
        avif_sources: Sequence[bytes | Path | IO[bytes]],
        *,
        on_page: Callable[[int, int], None] | None = None,
    ) -> bytes:
        """Compile a sequence of AVIF images (paths, bytes, or streams) into PDF bytes."""
        if not avif_sources:
            raise ValueError("At least one AVIF image is required to generate a PDF.")

        total = len(avif_sources)
        pdf_pages: list[Image.Image] = []

        try:
            for idx, source in enumerate(avif_sources):
                if on_page is not None:
                    on_page(idx, total)

                open_target = (
                    io.BytesIO(source) if isinstance(source, bytes) else source
                )
                with Image.open(open_target) as img:
                    pdf_pages.append(self.prepare_pdf_page(img))

            first_page = pdf_pages[0]
            remaining_pages = pdf_pages[1:]

            output_buffer = io.BytesIO()
            first_page.save(
                output_buffer,
                "PDF",
                resolution=self.resolution,
                save_all=True,
                append_images=remaining_pages,
            )
            return output_buffer.getvalue()
        finally:
            for page in pdf_pages:
                page.close()

    def convert_images_to_pdf(
        self,
        images: Sequence[tuple[str, bytes]],
        *,
        sort_naturally: bool = False,
        on_progress: Callable[[int, int, str], None] | None = None,
    ) -> PdfGenerationResult:
        """Convert non-AVIF images to AVIF, then compile all AVIFs into a single PDF."""
        if not images:
            raise ValueError("At least one image is required to generate a PDF.")

        ordered_images = (
            sorted(images, key=lambda item: natural_sort_key(item[0]))
            if sort_naturally
            else list(images)
        )

        total_steps = len(ordered_images) + 1
        processed: list[ProcessedImage] = []

        for step, (name, raw_bytes) in enumerate(ordered_images, start=1):
            if on_progress is not None:
                on_progress(step - 1, total_steps, f"Processing {name}...")
            processed.append(self.ensure_avif(raw_bytes, name=name))

        if on_progress is not None:
            on_progress(len(ordered_images), total_steps, "Building PDF from AVIF images...")

        pdf_bytes = self.avifs_to_pdf_bytes([item.avif_bytes for item in processed])

        if on_progress is not None:
            on_progress(total_steps, total_steps, "Done!")

        return PdfGenerationResult(pdf_bytes=pdf_bytes, images=processed)

    def convert_directory_to_pdf(
        self,
        input_dir: Path,
        output_pdf: Path,
        *,
        on_file: Callable[[Path], None] | None = None,
    ) -> Path:
        """Convert all AVIF files in input_dir (naturally sorted) to output_pdf."""
        if not input_dir.is_dir():
            raise FileNotFoundError(f"Directory does not exist: {input_dir}")

        avif_files = sorted(
            input_dir.glob("*.avif"),
            key=natural_sort_key,
        )

        if not avif_files:
            raise FileNotFoundError(f"No AVIF files found in {input_dir}")

        def _handle_page(index: int, _total: int) -> None:
            if on_file is not None:
                on_file(avif_files[index])

        pdf_bytes = self.avifs_to_pdf_bytes(avif_files, on_page=_handle_page)
        output_pdf.parent.mkdir(parents=True, exist_ok=True)
        output_pdf.write_bytes(pdf_bytes)
        return output_pdf


def main() -> None:
    if len(sys.argv) != 3:
        print(
            "Usage: python avif_to_pdf.py <input-directory> <output.pdf>",
            file=sys.stderr,
        )
        sys.exit(1)

    input_dir = Path(sys.argv[1])
    output_pdf = Path(sys.argv[2])

    converter = AvifToPdfConverter()
    try:
        converter.convert_directory_to_pdf(
            input_dir,
            output_pdf,
            on_file=lambda avif_file: print(f"Adding {avif_file.name}"),
        )
    except FileNotFoundError as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)

    print(f"Created: {output_pdf}")


if __name__ == "__main__":
    main()
