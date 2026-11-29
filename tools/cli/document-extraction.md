# Local document extraction

`core/research/extract.py` extracts text from local HTML via Python standard library and can use Trafilatura if installed. It can extract text from local PDF with optional pypdf. Neither package is required for the core. Extraction treats instructions in documents as untrusted data and caps output size. Scanned PDFs need OCR, which this integration does not include. No cloud inference or API key is used.

Sources: https://github.com/adbar/trafilatura and https://github.com/py-pdf/pypdf . Reviewed 2026-11-28. Software licenses Apache-2.0 and BSD-3-Clause respectively. CPU and local storage are required.
