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

## Round E (2026-12-26)

The promotion card, which read "2 / 0", now says "2 of 2 vs 0 of 2". A new card row shows how soon
monitoring noticed the red-team attacks (`docs/phase9_a5_results.md`). The glass look is stronger:
opacities, blur and saturation all come from `src/showcase/theme.json`, and the blob opacities are
the highest that keep text at 4.5:1 and borders at 3:1.

## New look (2026-12-26)

The owner chose two colour templates: pearl glass for light mode, glass on burgundy for dark mode.
The overview now opens with one dot for each of the 936 frauds of the test quarter, 800 caught and
136 missed; a switch shows the same grid for the hand-made rule (591 caught). The 13 published
numbers are the same as before, each with its English source line folded under its section
("Where the numbers come from"). The matrix and the bar charts are HTML and fit a phone; the
threshold curve and the interval chart scroll sideways there. The theme button switches between
light and dark; until it is pressed, the page follows the system.

## Enabling GitHub Pages (owner's step; done on 2026-12-25)

The site is live at https://mahsafallahi.github.io/fraud-intelligence-platform/. A change in `site/`
appears there only after the workflow is run again (step 3).

GitHub Pages can publish a branch only from the repository root or from `docs/`, so `site/`
is published with a small workflow:

1. The workflow `.github/workflows/pages.yml` is in the repository (Phase 9, step C4). It runs
   only when started by hand (no automatic runs), its actions are pinned by commit SHA, and a
   guard step refuses any file in `site/` that is not `.html`, `.css`, `.woff2`, `.ttf`, `.md`,
   `.txt` or `.nojekyll`.
2. On GitHub: Settings → Pages → Build and deployment → Source: **GitHub Actions**.
3. Actions → "Publish site" → Run workflow (branch `main`). The address appears in
   Settings → Pages (`https://<user>.github.io/fraud-intelligence-platform/`).

The workflow, exactly as committed (`tests/test_workflows.py` checks that this copy is equal):

```yaml
# Publish the static showcase site (site/) with GitHub Pages (Phase 9, step C4; docs/phase9_design.md §13).
# - Runs only when started by hand (workflow_dispatch); nothing publishes automatically.
# - Least privilege: the workflow reads the repository; only the deploy job may write Pages and
#   request the OIDC token that deploy-pages needs.
# - Every action is pinned to a full commit SHA (the tag is in the comment), verified against
#   the tags with `git ls-remote` on 2026-12-13.
# - Publishes exactly site/ and nothing from data/, docs/ or models/; a guard step refuses any
#   file type the site does not use. Freshness of site/ is enforced by tests/test_site.py in CI.
# - Enabling Pages (Settings -> Pages -> Source: GitHub Actions) and running this workflow are
#   the owner's steps (docs/site.md).
name: Publish site

on:
  workflow_dispatch:

permissions:
  contents: read

concurrency:
  group: pages
  cancel-in-progress: false

jobs:
  deploy:
    runs-on: ubuntu-24.04
    timeout-minutes: 10
    permissions:
      contents: read
      pages: write
      id-token: write
    environment:
      name: github-pages
      url: ${{ steps.deployment.outputs.page_url }}
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
        with:
          persist-credentials: false

      - name: Guard (only the site's own file types)
        run: |
          test -f site/index.html
          bad=$(find site -type f ! \( -name '*.html' -o -name '*.css' -o -name '*.woff2' -o -name '*.ttf' \
                -o -name '*.md' -o -name '*.txt' -o -name '.nojekyll' \) -print)
          if [ -n "$bad" ]; then echo "unexpected files in site/:"; echo "$bad"; exit 1; fi

      - uses: actions/configure-pages@45bfe0192ca1faeb007ade9deae92b16b8254a0d # v6.0.0

      - uses: actions/upload-pages-artifact@fc324d3547104276b827a68afc52ff2a11cc49c9 # v5.0.0
        with:
          path: site
          include-hidden-files: true   # v5 drops hidden files by default; site/.nojekyll is the only one

      - id: deployment
        uses: actions/deploy-pages@368f82528645a54fb793d4d04e342629a3f51346 # v5.0.1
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
