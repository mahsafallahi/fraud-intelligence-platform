# Bundled fonts (Phase 8 dashboard)

Served by Streamlit's static file serving (`server.enableStaticServing`) and declared in
`.streamlit/config.toml` under `[[theme.fontFaces]]`; the dashboard makes no request to
Google Fonts or any other font service at runtime. Both fonts are licensed under the
SIL Open Font License 1.1 (`OFL.txt` in each folder), used unmodified.

| Font | Use | Official source (downloaded 2026-12-06) |
|---|---|---|
| Vazirmatn v33.003 (Regular, Medium, Bold; WOFF2) | Arabic everywhere; Persian on the public site and as the dashboard's fallback | https://github.com/rastikerdar/vazirmatn, tag `v33.003`, `fonts/webfonts/` and `OFL.txt` |
| Lato (Regular, Bold; TTF) | English text and every digit, in all three languages | https://github.com/google/fonts, `ofl/lato/` (branch `main`) |

| File | Bytes | SHA-256 |
|---|---|---|
| `lato/Lato-Bold.ttf` | 656,544 | `8a0aace75d33794eece4b28187bfc1df0bbd2888b5d8a56e01788c8d65d16be1` |
| `lato/Lato-Regular.ttf` | 656,568 | `d636e4683231f931eda222d588e944d082bfd3bdba02f928bee461c0f185b251` |
| `lato/OFL.txt` | 4,407 | `74ba064d03f1f1c4a952da936c3eb71866c34404916734de3cae73b34357e59e` |
| `vazirmatn/OFL.txt` | 4,391 | `17e355067c8284f47743a1ee3b1ef7ff684ff0601eda357f9353b10b3016ab31` |
| `vazirmatn/Vazirmatn-Bold.woff2` | 51,020 | `836fae7d42d83faa249bc00e0099592be98a1fa260d22d82f269b6091e585627` |
| `vazirmatn/Vazirmatn-Medium.woff2` | 51,128 | `3333e31188a2b628db8780ca22fd5aad85bc083ccee9beb8d4d52db18cb98d48` |
| `vazirmatn/Vazirmatn-Regular.woff2` | 50,684 | `e382101336c6eb32cfb31381c027d02d2e0354bad08f6a395d4088beb3db3d91` |

<!-- local-only fonts: not copied to the site -->

## Local-only font (not distributed)

| Font | Licence | Where it is used |
|---|---|---|
| Shazde-NoEn (fontiran.com), installed on the owner's laptop as family "Shazde" | Commercial; the owner's own licence, for local use only | Persian text in the local dashboard, loaded by name with CSS `local()` (dashboard/ui.py), falling back to Vazirmatn; the Power BI theme names the family, falling back to Segoe UI |

No Shazde font file is in this repository, and the public site never references it
(tests/test_fonts.py). It is not distributed in any form. Arabic text uses Vazirmatn, because
Shazde mis-renders some Arabic marks. Persian text in Shazde is never smaller than 15 px.
