# Visual accessibility and responsive shell

A signed-in human can use the shell in dark mode without white surface islands, and can keep readable Chinese navigation with touch-sized controls on a tablet-width viewport.

## Sub-features

- `dark-theme-surfaces` verifies the semantic dark canvas, rail, room-card, room-header, chat, and inspector surfaces in real Chromium.
- `dark-landing` verifies the public `/` canvas and primary CTA contrast at 1440px and 390px in real Chromium dark mode.
- `light-landing-wave26c` verifies the light landing contains zero whole-word engineering copy `diff` and every visible room-sidebar caption measures at least WCAG AA 4.5:1 contrast.
- `landing-role-cards-wave37b` verifies the landing shows **先分工，再进房** with four visible job cards and zero visible engineering jargon.
- `landing-weak-text-contrast` verifies visible Landing footer and template weak text at least 4.5:1 in light mode and in dark mode at 1440px and 390px.
- `tablet-navigation` verifies the 768–1023px rail width, visible Chinese labels, and at least 44px navigation rows.
- `desktop-hit-floor-wave36c` verifies the desktop rail create-room control and visible room topbar icons measure at least 40px square.
- `responsive-evidence` captures screenshots for the tablet and dark surfaces without storing private room text beyond synthetic fixture names.

## How to get to it (user POV)

- Open the account menu and choose **深色**, or set the same `mapr-theme=dark` preference before reload. The shell applies `data-theme="dark"` and the semantic dark tokens.
- Use a tablet-width browser between 768px and 1023px. The left rail remains visible at about 184px rather than collapsing into the phone bottom bar.

## Driving it with browser-harness

Preconditions: features 01 and 02 have created an authenticated account and at least one room. Run:

```bash
.cursor/skills/verify-parlor/scripts/drive-visual-accessibility.sh "$PARLOR_RUN"
```

The driver first emulates real Chromium light mode at 1440×900 on `/`, scans for the whole word `diff`, requires the **先分工，再进房** section to show four visible job cards with zero visible engineering jargon, measures every visible `.lp-product-rooms .lp-room-row span` caption against its effective inherited background at 4.5:1 or better, and saves `07-light-landing.png` plus `07-light-landing.json`. It also measures visible footer and template weak text in light mode. It then emulates dark mode at 1440×900 and 390×844 on `/`. It requires the landing canvas to be `rgb(9, 9, 11)`, the hero primary CTA and other visible primary entry buttons to reach at least WCAG AA 4.5:1 contrast, and `scrollWidth` not to exceed the layout viewport. It then measures the desktop rail create-room control at 1280px, emulates 768×1024, and requires an approximately 184px `.app-rail`, visible **房间 / 待审批 / 接入助手** labels, and navigation rows at least 44px high. It then sets `mapr-theme=dark`, reloads `/home`, and requires the shell canvas, rail, and surfaces to match the current dark tokens (canvas `rgb(9, 9, 11)`, rail `rgb(11, 11, 13)`, surface `rgb(17, 17, 19)`) or otherwise measure as visibly dark Glisse surfaces. It repeats those surface checks in `/rooms/<roomId>`, requires visible room topbar icons to measure at least 40px square, saves `07-desktop-hit-floor.json`, and saves `07-dark-landing-1440.png`, `07-dark-landing-390.png`, `07-tablet-home.png`, `07-dark-home.png`, and `07-dark-room.png`.

## Gotchas

- The journey checks computed browser colors, not source strings. Pure white `rgb(255, 255, 255)` on those critical backgrounds is a failure.
- The standard Vite verification stack does not exercise production nginx gzip/static compression. That packaging contract is covered by the repository's frontend contract tests and CI, not by this browser journey.
- Reset the emulation and remove the temporary theme preference before closing the tab so later journeys start in the default shell state.

## Wave 16A live regression additions

The landing proof is part of the live browser journey rather than the repository's component test: it uses CDP dark-color-scheme emulation, computed colors, and a WCAG contrast calculation in the same disposable Chromium profile as the rest of the verification run. A page is failing if the hero primary CTA is missing, any visible primary entry control falls below 4.5:1, the landing canvas is not the Wave 15B dark color, or horizontal overflow appears at either width, or any visible footer/template weak text falls below 4.5:1 in light or dark mode.

## Wave 16B live regression additions

The dark-landing measurement also collects every `.lp-mention` preview chip (including `@Claude Code`) and requires each to be visible with at least WCAG AA 4.5:1 contrast between its computed foreground and chip background at both 1440px and 390px. The measured chip contrast is recorded in `07-dark-landing.json` alongside the CTA measurements.

## Wave 20B cross-reference

The dark 390px/768px contrast, horizontal-overflow, visible-label, and 44px row measurements in this journey are the executable owners of the Wave 20B mobile/tablet accessibility invariant. Landing footer `hub.*` cleanliness and calm `/agents` polling are network/copy invariants verified in feature 09.
