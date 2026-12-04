# Presentation Engine Export Reference

All three engines compile from the same `deck.manifest.json` via `brickai.studios.deck_builder.build_deck`.

## 1. Marp (`engine: "marp"`)

Outputs `slides.md` (with Marp frontmatter and custom CSS) and `deck.html` (standalone `1280x720` preview).

Export commands using `@marp-team/marp-cli`:

```bash
# Export to standalone HTML
npx @marp-team/marp-cli slides.md -o deck.html

# Export to PDF
npx @marp-team/marp-cli slides.md --pdf -o deck.pdf

# Export to PowerPoint (.pptx)
npx @marp-team/marp-cli slides.md --pptx -o deck.pptx
```

## 2. Slidev (`engine: "slidev"`)

Outputs `slides.md` (with Slidev frontmatter, Shiki code blocks, Mermaid diagrams, and presenter notes) and `package.json`.

Export commands using `@slidev/cli`:

```bash
# Interactive dev server
npm run dev

# Build static SPA bundle
npx slidev build slides.md --out dist

# Export to PDF or PPTX
npx slidev export slides.md --format pdf --output deck.pdf
npx slidev export slides.md --format pptx --output deck.pptx
```

## 3. Reveal.js (`engine: "reveal"`)

Outputs a self-contained `index.html` using `data-auto-animate` sections, clean `16:9` CSS (`>= 40%` whitespace), and `<aside class="notes">`.

```bash
# Preview locally
python3 -m http.server 8080 --directory <out_dir>
```

For PDF export, open `index.html?print-pdf` in Chromium and print to PDF at `1280x720` landscape.
