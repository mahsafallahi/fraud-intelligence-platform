# Showcase site (Phase 8, step D)

A static site in `site/`, generated from committed results by `scripts/build_site.py`
(`src/showcase/`). Persian by default, English and Arabic via `?lang=fa|en|ar`; light/dark
follows the system with a toggle; the same palette, fonts and glossary as the dashboard.
No live scoring, no public extract, no downloadable data, no card or transaction ids, no
request to any other site (the only external links go to this repository).

Hosting choice: GitHub Pages. Streamlit Community Cloud and Hugging Face Spaces are not
used because of their sanctions terms for users in Iran; GitHub's terms cover free public
repositories and their Pages.

## Build and preview locally

```powershell
.venv\Scripts\python.exe scripts\build_site.py
```

```powershell
.venv\Scripts\python.exe -m http.server 8000 --bind 127.0.0.1 --directory site
```

Then open http://127.0.0.1:8000/ (Persian), http://127.0.0.1:8000/?lang=en or
http://127.0.0.1:8000/?lang=ar. `tests/test_site.py` fails when `site/` is older than a fresh
build, so rebuild and commit `site/` after changing a results document or the generator.

## Enabling GitHub Pages (owner's step; not done by this project)

GitHub Pages can publish a branch only from the repository root or from `docs/`, so `site/`
is published with a small workflow:

1. Add `.github/workflows/pages.yml` with the content below and push it. It runs only when
   started by hand (no automatic runs).
2. On GitHub: Settings → Pages → Build and deployment → Source: **GitHub Actions**.
3. Actions → "Publish site" → Run workflow (branch `main`). The address appears in
   Settings → Pages (`https://<user>.github.io/fraud-intelligence-platform/`).

```yaml
name: Publish site
on:
  workflow_dispatch:
permissions:
  contents: read
  pages: write
  id-token: write
concurrency:
  group: pages
  cancel-in-progress: false
jobs:
  deploy:
    runs-on: ubuntu-latest
    environment:
      name: github-pages
      url: ${{ steps.deployment.outputs.page_url }}
    steps:
      - uses: actions/checkout@v4
      - uses: actions/configure-pages@v5
      - uses: actions/upload-pages-artifact@v3
        with:
          path: site
      - id: deployment
        uses: actions/deploy-pages@v4
```

To take the site down: Settings → Pages → Unpublish (or delete the workflow and disable Pages).

## What the tests check

`tests/test_site.py`: the same keys and placeholders in all three languages; no English
inside Persian or Arabic strings or text nodes; Latin digits; the glossary (fraud alert /
warning / alarm); every number on the site appears verbatim in its source document
(`src/showcase/content.py`); every page builds in every language; the committed `site/`
equals a fresh build; no external URL except this repository (the font licence texts in
`site/fonts/` are exempt: they are not loaded by any page); no script or asset from
elsewhere and no data download; no card_key, card_hash, 32-hex string, card id or alert id
in any file; text contrast at least 4.5:1; fonts bundled with their OFL licences.
