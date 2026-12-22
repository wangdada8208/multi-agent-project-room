// @vitest-environment jsdom
import { describe, expect, it } from "vitest";

async function cssSource(path: string): Promise<string> {
  const nodeFsSpecifier = ["node", "fs"].join(":");
  const fs = await import(nodeFsSpecifier);
  const source: unknown = fs.readFileSync(new URL(path, import.meta.url), "utf8");
  if (typeof source !== "string") throw new Error(`could not read CSS source ${path}`);
  return source;
}

function luminance(hex: string): number {
  const channels = [0, 2, 4].map((offset) => parseInt(hex.slice(offset + 1, offset + 3), 16) / 255);
  const linear = channels.map((channel) => channel <= 0.04045 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4);
  return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2];
}

function contrast(foreground: string, background: string): number {
  const high = Math.max(luminance(foreground), luminance(background));
  const low = Math.min(luminance(foreground), luminance(background));
  return (high + 0.05) / (low + 0.05);
}

describe("Wave 14C visual polish contracts", () => {
  it("keeps room rows readable while long names wrap instead of truncating", async () => {
    const home = await cssSource("../pages/HomePage.css");
    expect(home).toMatch(/\.wb-rooms-grid\s*\{[^}]*grid-template-columns:\s*minmax\(0, 1fr\)/u);
    expect(home).toMatch(/\.wb-room-card__row\s*\{[^}]*grid-template-columns:[^;]*minmax\(0, 1fr\)/u);
    expect(home).toMatch(/\.wb-room-card__title,[^{]+\{[^}]*overflow-wrap:\s*anywhere/u);
    expect(home).not.toMatch(/\.wb-room-card__title,[^{]+\{[^}]*text-overflow:\s*ellipsis/u);
  });

  it("defines soft code and scrollbar tokens for both explicit and system dark mode", async () => {
    const tokens = await cssSource("./tokens.css");
    for (const name of ["--code-bg", "--code-border", "--code-header-bg", "--scroll-thumb", "--scroll-thumb-hover"]) {
      expect(tokens.match(new RegExp(`${name}\\s*:`, "gu"))?.length ?? 0).toBeGreaterThanOrEqual(3);
    }
  });

  it("keeps dark helper text at WCAG AA on every dark surface including pressed areas", async () => {
    const tokens = await cssSource("./tokens.css");
    const text3 = Array.from(tokens.matchAll(/--text-3:\s*(#[0-9a-f]{6})/giu), (match) => match[1]);
    expect(text3.length).toBeGreaterThanOrEqual(2);
    for (const darkText of text3.slice(1)) {
      for (const background of ["#0f0f0e", "#171716", "#1d1d1b", "#1f1f1d", "#2a2a27"]) {
        expect(contrast(darkText, background)).toBeGreaterThanOrEqual(4.5);
      }
    }
  });

  it("uses soft tokenized native scrollbars and completes reduced-motion degradation", async () => {
    const base = await cssSource("./base.css");
    expect(base).toContain("scrollbar-color: var(--scroll-thumb) transparent");
    expect(base).toContain("animation-iteration-count: 1 !important");
    expect(base).toContain("scroll-behavior: auto !important");
  });
});

  it("keeps onboarding scenario choices touch-sized and naturally wrapped", async () => {
    const rooms = await cssSource("../components/rooms/Rooms.css");
    expect(rooms).toMatch(/\.wb-onb-scenario\s*\{[^}]*min-height:\s*40px/u);
    expect(rooms).toMatch(/\.wb-onb-scenario small\s*\{[^}]*overflow-wrap:\s*anywhere/u);
    expect(rooms).toMatch(/\.wb-onb-scenario\s*\{[^}]*min-height:\s*44px/u);
    expect(rooms).not.toMatch(/\.wb-onb-scenario[^{]*\{[^}]*text-overflow/u);
  });

  it("keeps embedded onboarding compact overrides at the base selector specificity", async () => {
    const rooms = await cssSource("../components/rooms/Rooms.css");
    expect(rooms).toMatch(/\.wb-onb\s*\{[^}]*border:\s*1px solid var\(--border-2\)/u);
    expect(rooms).toMatch(/\.wb-onb--embedded\s*\{[^}]*padding:\s*18px/u);
    expect(rooms).toMatch(/\.wb-onb-next\s*\{[^}]*box-shadow:\s*var\(--sh-card\)/u);
    expect(rooms).not.toContain(".wb-onb.pd-card");
    expect(rooms).not.toContain(".wb-onb-next.pd-card");
  });

describe("Wave 30B focus and calm interaction contracts", () => {
  it("keeps focus rings monochrome and crisp in explicit light, explicit dark, and system dark themes", async () => {
    const tokens = await cssSource("./tokens.css");
    expect(tokens).toContain("--focus-ring: 0 0 0 2px var(--bg-surface), 0 0 0 4px rgb(31 30 28 / 0.5);");
    expect(tokens.match(/--focus-ring: 0 0 0 2px var\(--bg-surface\), 0 0 0 4px rgb\(236 233 227 \/ 0\.6\);/gu)?.length).toBe(2);
    expect(tokens).toContain("--focus-field:");
    expect(tokens).toContain("--selection:");
    expect(tokens).not.toContain("outline-color: highlight");
    const errorBoundary = await cssSource("../components/ErrorBoundary.css");
    expect(errorBoundary).toMatch(/\.error-boundary__details summary:focus-visible\s*\{[^}]*box-shadow:\s*var\(--focus-ring\)/u);
  });

  it("keeps approval rows calm, compact on desktop, touch-sized on mobile, and free of long-name overflow", async () => {
    const approvals = await cssSource("../pages/ApprovalsPage.css");
    expect(approvals).toContain(".approval-item:hover");
    expect(approvals).toContain("min-height: 40px;");
    expect(approvals).toContain("min-height: 44px;");
    expect(approvals).toMatch(/\.approval-item__room-name,\s*\.approval-item__username\s*\{[^}]*overflow-wrap:\s*anywhere/u);
    expect(approvals).not.toMatch(/\.approval-item__(?:room-name|username)[^,{]*\{[^}]*text-overflow/u);
  });

  it("keeps checklist controls responsive without motion for reduced-motion users", async () => {
    const checklist = await cssSource("../components/room/RoomChecklistCard.css");
    expect(checklist).toContain(".wb-checklist-card__primary:hover:not(:disabled)");
    expect(checklist).toContain("background: var(--key-bg-hover);");
    expect(checklist).toContain("@media (prefers-reduced-motion: reduce)");
    expect(checklist).toContain("transition: none;");
  });
});

describe("Wave 88C touch and layout contracts", () => {
  it("keeps rail search and theme controls touch-sized with clear separation before room rows", async () => {
    const appShell = await cssSource("../components/layout/AppShell.css");
    const quickJump = appShell.match(/\.app-rail__quick-jump\s*\{([^}]*)\}/u)?.[1] ?? "";
    const theme = appShell.match(/\.app-rail__theme\s*\{([^}]*)\}/u)?.[1] ?? "";
    expect(quickJump).toContain("min-height: 40px;");
    expect(quickJump).not.toContain("height: 32px;");
    expect(theme).toContain("width: 40px;");
    expect(theme).toContain("height: 40px;");
    expect(appShell).toMatch(/\.app-rail__rooms h2\s*\{[^}]*padding:\s*12px 9px 6px/u);
    expect(appShell).toMatch(/\.app-rail__rooms h2 a,\s*\.app-rail__theme\s*\{[^}]*min-width:\s*44px;[^}]*min-height:\s*44px/u);
  });

  it("keeps home room entry and delete controls in separate grid columns", async () => {
    const home = await cssSource("../pages/HomePage.css");
    const component = await cssSource("../components/home/HomeRoomCard.tsx");
    const deleteBlock = home.match(/\.wb-room-card__delete\s*\{([^}]*)\}/u)?.[1] ?? "";
    expect(component).toContain('className="wb-room-card__main"');
    expect(home).toMatch(/\.wb-room-card__main\s*\{[^}]*display:\s*grid[^}]*grid-template-columns:\s*minmax\(0, 1fr\) auto/u);
    expect(deleteBlock).toContain("width: 44px;");
    expect(deleteBlock).toContain("height: 44px;");
    expect(deleteBlock).not.toContain("position: absolute");
    expect(deleteBlock).not.toContain("inset:");
    expect(home).toContain(".wb-room-card-shell--keyboard-active .wb-room-card__delete { opacity: 1; }");
    expect(home).not.toMatch(/wb-room-card[^\n{]*\{[^}]*padding-inline-end:\s*44px/u);
    expect(home).not.toContain("wb-room-card__time { visibility: hidden; }");
  });

  it("keeps landing step descriptions naturally wrapped instead of single-line truncated", async () => {
    const landing = await cssSource("../components/landing/Landing.css");
    const small = landing.match(/\.lp-steps p,\s*\.lp-safety p\s*\{([^}]*)\}/u)?.[1] ?? "";
    expect(small).toContain("display: block;");
    expect(small).toContain("overflow: visible;");
    expect(small).toContain("text-overflow: clip;");
    expect(small).toContain("white-space: normal;");
    expect(small).toContain("overflow-wrap: break-word;");
    expect(small).not.toContain("white-space: nowrap");
    expect(small).not.toContain("text-overflow: ellipsis");
  });

  it("keeps the collapsed home onboarding summary at the mobile touch floor", async () => {
    const roomsCss = await cssSource("../components/rooms/Rooms.css");
    expect(roomsCss).toMatch(/\.wb-rooms-page \.wb-onb-collapsible summary\s*\{[^}]*min-height:\s*44px/u);
  });
});

describe("Wave 96B room action target contracts", () => {
  it("keeps message copy and code controls at the desktop 40px floor before touch widening", async () => {
    const stream = await cssSource("../components/room/MessageStream.css");
    for (const selector of [".wb-message-copy", ".wb-code-copy", ".wb-code-toggle"]) {
      const block = stream.match(new RegExp(`${selector.replace(".", "\\.")}\\s*\\{([^}]*)`, "u"))?.[1] ?? "";
      expect(block).toContain("min-height: 40px;");
    }
  });
});

describe("Wave 90B tablet touch boundary contracts", () => {
  it("keeps room header, composer, attachment, and jump controls at 44px through the 768px tablet boundary", async () => {
    const composerCss = await cssSource("../components/room/Composer.css");
    const mediaStart = "@media (min-width: 768px) and (max-width: 1023px)";
    const start = composerCss.indexOf(mediaStart);
    expect(start).toBeGreaterThanOrEqual(0);
    const rest = composerCss.slice(start);
    const nextMedia = rest.indexOf("\n@media", mediaStart.length);
    const tablet = nextMedia === -1 ? rest : rest.slice(0, nextMedia);

    expect(tablet).toMatch(/\.wb-room-head__actions \.ui-glisse-button\.ui-button--secondary\s*\{[^}]*min-height:\s*44px/u);
    expect(tablet).toMatch(/\.wb-paper-room \.wb-checklist-toggle\s*\{[^}]*min-height:\s*44px/u);
    expect(tablet).toMatch(/\.wb-room \.wb-composer :is\([^)]*\.composer-intent button[^)]*\.wb-send[^)]*\.wb-mention-trigger[^)]*\.composer-attachment-dock__trigger[^)]*\)\s*\{[^}]*min-width:\s*44px;[^}]*min-height:\s*44px/u);
    expect(tablet).toMatch(/\.wb-room \.wb-stream-jump\s*\{[^}]*min-height:\s*44px/u);

    const roomPaper = await cssSource("../components/room/RoomPaper.css");
    expect(roomPaper).toMatch(/@media \(max-width: 1023px\)\s*\{\s*\.wb-paper-room \.wb-composer \.wb-composer__input\s*\{[^}]*min-height:\s*44px/u);
  });

  it("keeps auth and approval touch controls at 44px through the 768px tablet boundary", async () => {
    const login = await cssSource("../pages/LoginPage.css");
    expect(login).toContain("@media (max-width: 1023px), (pointer: coarse)");
    expect(login).toMatch(/\.wb-auth-input,[\s\S]*?min-height:\s*44px/u);

    const approvals = await cssSource("../pages/ApprovalsPage.css");
    const mediaStart = "@media (min-width: 768px) and (max-width: 1023px)";
    const start = approvals.indexOf(mediaStart);
    expect(start).toBeGreaterThanOrEqual(0);
    const rest = approvals.slice(start);
    const tablet = rest.slice(0, rest.indexOf("\n@media", mediaStart.length));
    expect(tablet).toMatch(/\.approvals-filter-row \.lg-segmented,[\s\S]*?min-height:\s*44px/u);
    expect(tablet).toMatch(/\.approval-item__room-link[\s\S]*?min-height:\s*44px/u);

    const shellCss = await cssSource("../components/layout/AppShell.css");
    expect(shellCss).toMatch(/\.page-error \.btn\s*\{[^}]*min-height:\s*40px/u);
    expect(shellCss).toMatch(/@media \(max-width: 1023px\)\s*\{\s*\.page-error \.btn\s*\{[^}]*min-height:\s*44px/u);
  });

  it("keeps Glisse dialog close and button controls at 44px through the tablet boundary", async () => {
    const glisse = await cssSource("../components/ui/glisse-compat.css");
    const mediaStart = "@media (max-width: 1023px)";
    const start = glisse.indexOf(mediaStart);
    expect(start).toBeGreaterThanOrEqual(0);
    const rest = glisse.slice(start);
    const nextMedia = rest.indexOf("\n@media", mediaStart.length);
    const tablet = nextMedia === -1 ? rest : rest.slice(0, nextMedia);

    expect(tablet).toMatch(/\.ui-glisse-button\.ui-button[^\{]*\{[^}]*min-height:\s*44px/u);
    expect(tablet).toMatch(/\.lg-sheet-close[^\{]*\{[^}]*width:\s*44px;[^}]*min-width:\s*44px;[^}]*min-height:\s*44px/u);
  });

  it("keeps filled primary buttons on Direction C foreground tokens in light and dark themes", async () => {
    const glisse = await cssSource("../components/ui/glisse-compat.css");
    expect(glisse).toMatch(/\.ui-glisse-button\.ui-button--primary\[data-variant="filled"\],\s*\.ui-glisse-button\.ui-button--primary\[data-variant="filled"\]:disabled\s*\{[^}]*color:\s*var\(--accent-fg\);[^}]*background-color:\s*var\(--key-bg\);/u);
    expect(glisse).toMatch(/\.ui-glisse-button\.ui-button--primary\[data-variant="filled"\]:active:not\(:disabled\)\s*\{[^}]*background-color:\s*var\(--key-bg-hover\);/u);
    expect(glisse).toMatch(/@media \(hover: hover\)\s*\{\s*\.ui-glisse-button\.ui-button--primary\[data-variant="filled"\]:hover:not\(:disabled\)\s*\{[^}]*background-color:\s*var\(--key-bg-hover\);/u);
  });
});

describe("Wave 90B modal separation contracts", () => {
  it("keeps the shortcut header before the scrollable body in the layout", async () => {
    const css = await cssSource("../components/ShortcutHelpModal.css");
    expect(css).toMatch(/\.lg-modal-bar\.shortcut-help__header\s*\{[^}]*position:\s*static;[^}]*order:\s*-1;/u);
    expect(css).toMatch(/\.lg-modal-body\.shortcut-help__body\s*\{[^}]*padding:\s*var\(--s-4\) var\(--s-5\);[^}]*scroll-padding-top:\s*var\(--s-4\)/u);
  });
});

describe("Wave 110C composer mobile contracts", () => {
  it("keeps the floating dock above the software keyboard and sizes stream clearance from the real dock", async () => {
    const roomShell = await cssSource("../components/room/RoomShell.css");
    expect(roomShell).toMatch(/\.wb-room-dock\s*\{[^}]*bottom:\s*var\(--kb, 0px\)/u);
    expect(roomShell).toContain("padding-bottom: calc(var(--wb-composer-clearance, 136px) + var(--kb, 0px));");
    expect(roomShell).toContain(".wb-room-dock:has(.composer-command-menu-shell) .wb-mobile-command-deck");

    const component = await cssSource("../components/room/RoomShell.tsx");
    expect(component).toContain("ResizeObserver");
    expect(component).toContain("--wb-composer-clearance");
  });

  it("keeps send width stable across chat and handoff while preserving touch floors", async () => {
    const composer = await cssSource("../components/room/Composer.css");
    const sendBlock = composer.match(/\.wb-composer \.wb-send,\s*\.wb-composer \.wb-send--handoff\s*\{([^}]*)\}/u)?.[1] ?? "";
    expect(sendBlock).toContain("width: 64px;");
    expect(sendBlock).toContain("min-width: 64px;");
    expect(sendBlock).toContain("height: 40px;");
    expect(composer).toContain("width: 68px;");
    expect(composer).toContain("min-width: 68px;");
    expect(composer).toContain("height: 44px;");
    expect(composer).toContain(".composer-mode-note");
  });

  it("positions attachment recovery above the measured mobile dock instead of clipping it", async () => {
    const attachment = await cssSource("../components/room/ComposerAttachmentDock.css");
    expect(attachment).toContain("bottom: calc(var(--wb-composer-clearance, 136px) + var(--kb, 0px) + 8px);");
    expect(attachment).toContain(".composer-attachment-dock__error-action");
    expect(attachment).toContain("min-height: 44px;");
  });
});

describe("Wave 117C settings, helper, and login polish contracts", () => {
  it("keeps the retired shared glass card deleted and room overlays on warm paper", async () => {
    const nodeFsSpecifier = ["node", "fs"].join(":");
    const fs = await import(nodeFsSpecifier);
    expect(fs.existsSync(new URL("../components/ui/GlassCard.tsx", import.meta.url))).toBe(false);
    expect(fs.existsSync(new URL("../components/ui/GlassCard.css", import.meta.url))).toBe(false);

    for (const path of [
      "../components/ui/NavDrawer.tsx",
      "../components/room/MobileCommandDeck.tsx",
      "../components/room/RoomInspector.tsx",
      "../components/room/EncryptedAttachmentMessage.tsx",
      "../components/room/Composer.tsx",
      "../components/HelperIntroDemo.tsx",
      "../components/layout/AppShell.tsx",
      "../components/layout/ShellTopbar.tsx",
    ]) {
      expect(await cssSource(path)).not.toContain("<Glass");
    }

    const navDrawer = await cssSource("../components/ui/NavDrawer.css");
    const mobileDeck = await cssSource("../components/room/MobileCommandDeck.css");
    const roomShell = await cssSource("../components/room/RoomShell.css");
    const attachment = await cssSource("../components/room/EncryptedAttachmentMessage.css");
    const roomPaper = await cssSource("../components/room/RoomPaper.css");
    const appShell = await cssSource("../components/layout/AppShell.css");
    expect(navDrawer).toContain("background: var(--bg-surface)");
    expect(navDrawer).toContain("border-right: 1px solid var(--border-2)");
    expect(appShell).toContain(".pd-shell-drawer.pd-navdrawer__surface { display: flex; flex-direction: column; }");
    expect(mobileDeck).toContain("background: var(--bg-surface)");
    expect(mobileDeck).not.toContain("wb-mobile-command-deck__glass");
    expect(roomShell).not.toContain("wb-inspector-status-pill__glass");
    expect(attachment).toContain("border: 1px solid var(--border-2)");
    expect(roomPaper).not.toMatch(/encrypted-attachment-message__card\s*\{[^}]*border:\s*0/u);
    expect(appShell).toMatch(/\.pd-shell-drawer \.app-rail__brand,[^;]*min-height:\s*44px/u);
    expect(appShell).toMatch(/\.pd-shell-drawer \.app-rail__new,[^;]*min-height:\s*44px/u);
    expect(appShell).toMatch(/\.app-rail__rooms h2 \.pd-row__actions\s*\{[^}]*background:\s*transparent/u);
    expect(appShell).toMatch(/\.app-rail__rooms h2 a\s*\{[^}]*background:\s*transparent/u);
    expect(appShell).toContain(".app-rail__rooms h2 a:focus-visible { background: var(--bg-hover); color: var(--text-1); }");
    expect(appShell).toMatch(/@media \(hover: hover\)\s*\{\s*\.app-rail__rooms h2 a:hover \{ background: var\(--bg-hover\); color: var\(--text-1\); \}\s*\}/u);
    expect(appShell).toContain(".app-rail__rooms h2 a:active { background: var(--bg-pressed); color: var(--text-1); }");
    expect(appShell).toMatch(/\.app-rail__rooms h2\s*\{[^}]*margin:\s*8px 0 4px/u);
  });

  it("keeps the login card centered in one column and the page scrollable on small screens", async () => {
    const login = await cssSource("../pages/LoginPage.css");
    expect(login).toMatch(/\.wb-auth__center\s*\{[^}]*overflow:\s*auto/u);
    expect(login).toMatch(/\.wb-auth__stage\s*\{[^}]*grid-template-columns:\s*minmax\(0, 1fr\);[^}]*justify-items:\s*center/u);
    expect(login).toContain("@media (max-width: 940px)");
    expect(login).toMatch(/\.wb-auth-intro__facts\s*\{[^}]*display:\s*none/u);
  });

  it("keeps settings theme choices semantic and password recovery feedback linked to fields", async () => {
    const page = await cssSource("../pages/SettingsPage.tsx");
    const css = await cssSource("../pages/SettingsPage.css");
    expect(page).toContain('role="radiogroup"');
    expect(page).toContain('aria-label="外观颜色"');
    expect(page).toContain("settings-confirm-password");
    expect(page).toContain('fieldErrorProps("settings-reset-confirmation", resetConfirmationError, "settings-reset-confirmation-hint")');
    expect(page).toContain('FormFieldError inputId="settings-reset-confirmation"');
    expect(css).toMatch(/\.settings-form \.input\[aria-invalid="true"\],[\s\S]*?border-color:\s*var\(--danger\)/u);
    expect(css).toContain("box-shadow: var(--focus-field);");
  });

  it("keeps helper pairing plain by default with the exact command folded away", async () => {
    const page = await cssSource("../pages/HelperPage.tsx");
    const guide = await cssSource("../components/agents/PairingGuide.tsx");
    const css = await cssSource("../pages/HelperPage.css");
    expect(page).toContain('presentation="guided"');
    expect(guide).toContain('className="wb-pairing__advanced"');
    expect(guide).toContain("查看完整安装命令");
    expect(guide).toContain('guided ? "复制安装指令"');
    expect(css).toMatch(/@media \(max-width: 700px\)[\s\S]*?grid-template-columns:\s*repeat\(3, minmax\(0, 1fr\)\)/u);
  });
});

describe("Wave 118C composer and unlock polish contracts", () => {
  it("keeps recipient removal, mention chips, and unlock eye at touch floors with negative-margin hit expansion", async () => {
    const composer = await cssSource("../components/room/Composer.css");
    expect(composer).toMatch(/\.composer-pill__remove\s*\{[^}]*width:\s*40px;[^}]*height:\s*40px;[^}]*margin:\s*-6px/u);
    const inspectorCss = await cssSource("../components/room/RoomInspector.css");
    expect(inspectorCss).toMatch(/\.mention-btn\s*\{[^}]*min-height:\s*40px/u);
    expect(inspectorCss).toMatch(/@media \(max-width:\s*767px\)[\s\S]*?\.mention-btn\s*\{[^}]*min-height:\s*44px/u);
    const unlockCss2 = await cssSource("../components/XmtpUnlock.css");
    expect(unlockCss2).toMatch(/@media \(max-width:\s*767px\)[\s\S]*?\.unlock-eye\s*\{[^}]*width:\s*44px;[^}]*height:\s*44px/u);
  });

  it("keeps handoff send rectangular while chat send stays a pill and intent uses checked state", async () => {
    const composer = await cssSource("../components/room/Composer.css");
    expect(composer).toContain(".wb-composer .wb-send--handoff");
    expect(composer).toMatch(/\.wb-composer \.wb-send--handoff\s*\{[^}]*border-radius:\s*var\(--composer-send-radius, 10px\)/u);
    expect(composer).toMatch(/\.composer-intent button\[aria-checked="true"\]/u);
    expect(composer).toMatch(/\.wb-composer--handoff\s*\{[^}]*--composer-send-radius:\s*10px/u);
  });

  it("uses solid paper and only the field ring when the composer has focus", async () => {
    const composer = await cssSource("../components/room/Composer.css");
    expect(composer).toMatch(/\.wb-chat \.wb-composer\s*\{[^}]*border:\s*1px solid var\(--border-2\);[^}]*background:\s*var\(--bg-surface\);[^}]*box-shadow:\s*none;/u);
    expect(composer).toMatch(/\.wb-chat \.wb-composer:focus-within\s*\{[^}]*box-shadow:\s*var\(--focus-field\);/u);
  });

  it("keeps a long unbroken message within its reading column", async () => {
    const stream = await cssSource("../components/room/MessageStream.css");
    expect(stream).toMatch(/\.wb-message--me > \.wb-message__content\s*\{[^}]*min-width:\s*0;[^}]*max-width:\s*min\(100%, 64ch\);/u);
  });

  it("links unlock errors to fields and marks invalid inputs with the danger token", async () => {
    const unlock = await cssSource("../components/XmtpUnlock.tsx");
    const unlockCss = await cssSource("../components/XmtpUnlock.css");
    expect(unlock).toContain("xmtp-unlock-confirm-error");
    expect(unlock).toContain("xmtp-unlock-password-error");
    expect(unlock).toContain("aria-invalid");
    expect(unlockCss).toMatch(/\.unlock-card \.input\[aria-invalid="true"\][^}]*border-color:\s*var\(--danger\)/u);
  });

  it("hides the Enter hint on small screens while long mode notes ellipsize instead of wrapping", async () => {
    const paper = await cssSource("../components/room/RoomPaper.css");
    const composer = await cssSource("../components/room/Composer.css");
    expect(paper).toMatch(/@media \(max-width:\s*767px\)[\s\S]*?\.wb-composer__hint\s*\{[^}]*display:\s*none/u);
    expect(composer).toMatch(/\.composer-mode-note\s*\{[^}]*white-space:\s*nowrap/u);
  });
});

describe("Wave 177C Direction C search, invite, and checklist polish contracts", () => {
  it("keeps search match cycling, tokenized invite feedback, and mobile checklist touch floors in source", async () => {
    const roomShell = await cssSource("../components/room/RoomShell.css");
    const roomSearch = await cssSource("../components/room/RoomSearch.tsx");
    const invite = await cssSource("../components/panels/PermissionsInviteSection.tsx");
    const inviteCss = await cssSource("../components/panels/PermissionsPanel.css");
    const checklistCss = await cssSource("../components/room/RoomChecklistCard.css");
    const glisseCompat = await cssSource("../components/ui/glisse-compat.css");

    expect(roomSearch).toContain('stepResult(event.shiftKey ? -1 : 1)');
    expect(roomSearch).toContain('aria-current={active ? "location" : undefined}');
    expect(roomShell).toContain(".wb-search .search-result--active");
    expect(roomShell).toContain(".wb-search-mark");
    expect(roomShell).toMatch(/@media \(max-width:\s*767px\)[\s\S]*?\.wb-search \.search-bar \.input\s*\{[^}]*min-height:\s*44px/u);

    expect(invite).not.toContain("style={{");
    expect(invite).toContain("permissions-invite__generated--copied");
    expect(inviteCss).toContain("border-color: var(--ok-border);");
    expect(inviteCss).toMatch(/\.permissions-invite__reveal\s*\{[^}]*min-height:\s*40px/u);
    expect(inviteCss).toMatch(/@media \(max-width:\s*1023px\)[\s\S]*?\.permissions-invite__role,[\s\S]*?min-height:\s*44px/u);
    expect(glisseCompat).toMatch(/\.lg-sheet-panel\.lg-glass,\s*\.lg-modal-card\.lg-glass,\s*\.lg-dialog-card\.lg-glass\s*\{[^}]*background-image:\s*none[^}]*backdrop-filter:\s*none/u);

    expect(checklistCss).toContain("min-width: 44px;");
    expect(checklistCss).toMatch(/\.wb-checklist-item__actions\s*\{[^}]*overflow:\s*hidden/u);
    expect(checklistCss).toContain("box-shadow: var(--focus-ring);");
  });
});

describe("Wave 188C Direction C composer capsules and attachment strip contracts", () => {
  it("styles the warm-white attachment strip, quick capsules, and popovers purely with design tokens", async () => {
    const composerCss = await cssSource("../components/room/Composer.css");
    const composerTsx = await cssSource("../components/room/Composer.tsx");
    const roomPaper = await cssSource("../components/room/RoomPaper.css");

    expect(composerTsx).not.toContain("style={{");
    expect(composerCss).not.toMatch(/#[0-9a-f]{3,8}/iu);
    expect(composerCss).toMatch(/\.composer-attachment-strip\s*\{[^}]*border:\s*1px solid var\(--border-2\);[^}]*background:\s*var\(--bg-surface\);/u);
    expect(composerCss).toMatch(/\.composer-attachment-strip__lock\s*\{[^}]*color:\s*var\(--jade\);/u);
    expect(composerCss).toMatch(/\.composer-command-menu-shell\s*\{[^}]*box-shadow:\s*var\(--sh-pop\);/u);
    expect(composerCss).toMatch(/\.wb-mentions__busy\s*\{[^}]*background:\s*var\(--warn-bg\);[^}]*color:\s*var\(--warn\);/u);
    expect(composerCss).toMatch(/\.wb-composer \.wb-composer-capsule\s*\{[^}]*height:\s*40px;/u);
    expect(roomPaper).toContain(".wb-paper-room .wb-composer__bar > .wb-action-trigger { display: inline-flex; }");
  });

  it("keeps mobile and tablet composer quick capsules and busy switch buttons at 44px touch floors", async () => {
    const composerCss = await cssSource("../components/room/Composer.css");
    const roomPaper = await cssSource("../components/room/RoomPaper.css");

    expect(composerCss).toMatch(/\.wb-composer \.wb-action-trigger\s*\{[^}]*height:\s*44px;/u);
    expect(composerCss).toMatch(/\.wb-mentions__busy-switch\s*\{[^}]*min-height:\s*44px;/u);
    expect(composerCss).toMatch(/\.wb-room \.wb-composer :is\([^)]*\.wb-action-trigger[^)]*\)\s*\{[^}]*min-width:\s*44px;[^}]*min-height:\s*44px;/u);
    expect(roomPaper).toMatch(/@media \(max-width:\s*767px\)[\s\S]*?\.wb-paper-room \.wb-composer__bar\s*\{[^}]*flex-wrap:\s*wrap;/u);
    expect(roomPaper).toMatch(/@media \(max-width:\s*767px\)[\s\S]*?\.wb-paper-room \.composer-intent\s*\{\s*order:\s*4;/u);
  });

  it("preserves plain-language attachment privacy copy and Shift+Enter hint in Composer source", async () => {
    const capsules = await cssSource("../lib/domain/composerCapsules.ts");
    expect(capsules).toContain("文件会先在这台电脑上加锁，再发给房间里的人");
    expect(capsules).toContain("Shift+Enter 换行");
    expect(capsules).toContain("选助手");
    expect(capsules).toContain("常用动作");
  });
});
