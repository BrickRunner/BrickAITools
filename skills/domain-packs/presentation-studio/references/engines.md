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

## 4. PptxGenJS (`gitbrent/PptxGenJS`, MIT)

Use PptxGenJS when stakeholders require native, editable `.pptx` slides with programmatic charts, tables, and locked `16:9` coordinates (`LAYOUT_WIDE`, `13.333 x 7.5` in).

```ts
import PptxGenJS from "pptxgenjs";

const pptx = new PptxGenJS();
pptx.layout = "LAYOUT_WIDE";
const slide = pptx.addSlide();
slide.background = { color: "0F172A" };
slide.addText("Quarterly Architecture Review", {
  x: 0.8, y: 0.7, w: 11.7, h: 0.9, fontSize: 32, bold: true, color: "F8FAFC",
});
await pptx.writeFile({ fileName: "deck.pptx" });
```

## 5. Typst (`typst/typst`, Apache-2.0)

Use Typst for deterministic, print-sharp PDF decks and technical handouts compiled locally from `.typ` markup with vendored fonts.

```bash
# Compile a 16:9 presentation or technical PDF locally
typst compile --font-path ./fonts slides.typ deck.pdf
```

## 6. Mermaid & Excalidraw Diagrams (`mermaid-js/mermaid`, `excalidraw/excalidraw`, MIT)

Render architecture flowcharts and hand-drawn system sketches to clean SVG assets before embedding them into slides so diagram text stays crisp at any zoom level.

```bash
# Mermaid CLI SVG export with local theme config
npx @mermaid-js/mermaid-cli -i architecture.mmd -o architecture.svg -b transparent
```

For Excalidraw, keep `.excalidraw` JSON scenes in version control and export SVG/PNG snapshots sized to the target slide column.

## 7. Satori (`vercel/satori`, MPL-2.0)

Use Satori to render JSX flexbox KPI cards, cover tiles, and summary graphics into deterministic SVGs with explicitly loaded local font buffers.

```ts
import satori from "satori";
import { readFileSync } from "node:fs";

const inter = readFileSync("./fonts/Inter-SemiBold.ttf");
const svg = await satori(
  { type: "div", props: { style: { display: "flex", fontSize: 42 }, children: "99.98% Uptime" } },
  { width: 1200, height: 630, fonts: [{ name: "Inter", data: inter, weight: 600, style: "normal" }] }
);
```

