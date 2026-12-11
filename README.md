# avif-to-pdf

Convert screenshots and AVIF images into a single PDF — via a Streamlit web UI or the CLI.

## Streamlit UI

Launch the interactive web interface:

```bash
uv run streamlit run app.py
```

Then:
1. Drag and drop screenshots (PNG, JPG, WebP, AVIF, BMP, TIFF, or GIF) into the upload area, or press **Ctrl+V** / **Cmd+V** anywhere on the page to paste screenshots directly from your clipboard (duplicate images are automatically skipped via content hashing).
2. Arrange pages using **Natural filename order**, **Upload order**, or **Custom order (drag & drop)** — dragging any screenshot card rearranges the page order directly.
3. Adjust output filename, AVIF quality, or PDF DPI in the sidebar if desired.
4. Click **Generate PDF** to convert any non-AVIF screenshots to AVIF and compile all AVIFs into a single PDF.
5. Click **Download** to save the generated PDF.

## CLI

Convert a directory of `.avif` files directly to a PDF:

```bash
uv run avif_to_pdf.py <input-directory> <output.pdf>
```

Or via the helper script:

```bash
./avif-to-pdf.sh <input-directory> <output.pdf>
```
