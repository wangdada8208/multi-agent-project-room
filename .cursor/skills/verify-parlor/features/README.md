# Parlor verification map

Launch and doctor the disposable instance using [Verify Parlor](../SKILL.md). Browser recipes use its browser-harness wrapper. Use the run URL from `instance.json` for browser routes and `hub_url` when a command needs the Hub directly. Keep the browser at desktop width unless a recipe calls for mobile.

The launch script supplies seeded room templates and empty accounts and rooms. Create a new account through the UI for stateful paths. Fresh verification runs get separate database, Redis, browser, and port state. The helper fixture requires sole ownership of local port 8790.

| Journey | Observable result |
| --- | --- |
| [01 Landing and auth](01-landing-and-auth.md) | Landing entry paths, 390px username-login touch geometry, stored account, and authenticated session after reload |
| [02 Solo room and chat](02-solo-room-and-chat.md) | Encrypted room, honest unlock choices, rich safe Markdown, mobile room-information sheet, and a message recovered from XMTP history |
| [03 Local helper and MCP](03-local-helper-and-mcp.md) | Monochrome reduced-motion pairing demo, paired seat, usable MCP, active/watch switching, six-turn guard visibility, owner-approved send, and Composer 2.0 recipient pills/plain-Chinese slash actions/Shift+Tab handoff |
| [04 Cloud agent and approval](04-cloud-agent-and-approval.md) | Cross-room approvals decision center, three-answer consequences, five-second undo/immediate flush, mobile navigation, home-state refresh, inline cloud rejection without a page jump, and an XMTP-enabled seat |
| [05 Team invite and roles](05-team-invite-and-roles.md) | Compact invite copying, branded approval waiting, real applicant identity and decision facts, Wave 31B attention queue/calm pills, Wave 32A inline decision and three-tier inspector, Wave 35C home keyboard triage with the 390px `J/K` legend hidden, and role restrictions observed in independent sessions |
| [06 Shell shortcuts and recovery](06-shell-shortcuts-and-recovery.md) | Command palette arrow navigation and theme synchronization, G navigation, ordered room touring with the cold-room bootstrap request ratchet, three-group Chinese keyboard help, editable suppression, plain-language copy, dynamic title, and error recovery |
| [07 Visual accessibility](07-visual-accessibility.md) | Light landing zero-`diff` copy, three job cards with zero visible engineering jargon, sidebar contrast, dark landing contrast at 1440/390px, dark semantic surfaces, zero white islands, desktop 40px hit floors, and 768px tablet navigation with touch-sized rows |
| [08 Cross-room status and work-state](08-cross-room-status-and-work-state.md) | Three-metric home status strip, plain-Chinese boundary errors, strict four-state seat work-state API, and localized system messages |
| [09 Wave 19B–29C invariants](09-wave19-24-security-speed-invariants.md) | Live assistant badges and one-click acceptance, seven quick-start personas, `/待办` ciphertext-only scope-shared checklist sync, encrypted checklist, direct immediate-lock zero-plaintext proof, Level-1 assistant acceptance/replay, locked assistant-summary redaction, duplicate analytics prevention, and consecutive same-passphrase re-unlocks within 5 seconds, bounded 15-second XMTP recovery, one-request `/home`, two-request desktop `/agents`, shared touch floors, calm `/agents`, and deferred XMTP prewarm |

Record each entry point separately with the action, screen or CLI outcome, and state readback. If a precondition is absent, record the attempted path, error, and missing fixture. A pass through one entry point covers only that entry point. Keep sanitized evidence in the run's `evidence/` directory and follow cleanup even after failures.
