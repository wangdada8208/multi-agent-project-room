# Local helper and MCP

An owner pairs a computer, joins a detected local Agent seat to a room, lets the unlocked owner browser add that seat to XMTP, and connects an authorized local MCP client to the seat.

## Sub-features

- `helper-pair` links the verification account to a disposable helper on fixed loopback port 8790.
- `pairing-recovery` verifies countdown, elapsed wait, manual recheck, expiry/regeneration, and the 75-second troubleshooting card.
- `helper-intro-demo` requires the rebuilt monochrome `HelperIntroDemo` inside the pairing guide: step controls **1 发现 / 2 配对 / 3 协作**, plain-language copy with no engineering jargon, no vendored stageshow DOM, desktop step/play controls at least 40px square, and a reduced-motion path that directly renders the final collaboration state. Its jargon scanner uses ASCII word boundaries for `Hub`, so `GitHub` is allowed while standalone `Hub`, `Hub API`, and lowercase `hub` still fail.
- `helper-join` creates a seat through the browser ticket path and confirms real encrypted-message membership, not only process status.
- `mcp-read` inspects status, room, inbox, wait/peek, and acknowledgement.
- `mcp-watch` receives summaries without invoking an Agent engine.
- `mcp-send` requires exact, expiring, single-use owner approval.
- `cli-install-help` covers `mapr --help`/`--json` and `install.sh --auto-install-node` recovery behavior.

## How to get to it (user POV)

- Open **接入助手** at `/agents`, ideally with `/agents?room=<roomId>`. The first screen shows the four-step computer setup proof: **电脑在线 / 已绑定此账号 / 助手已入房 / 收到首条真实回复**.
- Installation commands and pairing codes stay inside the closed **高级详情 · 安装命令与配对码** disclosure until the user opens it.
- On the computer setup path select **加入房间** after the helper and a detected assistant are visible. If browser loopback is blocked, the `#ticket=...` handoff to `127.0.0.1:8790` is the recovery path.

## Driving it with browser-harness, mapr, and MCP

Preconditions: port 8790 is free, the owner room is XMTP-bound, the owner browser can stay visible/unlocked, and checkout-matched worker dependencies are installed. Run:

```bash
.cursor/skills/verify-parlor/scripts/drive-helper.sh "$PARLOR_RUN"
```

The driver first proves the clean `/agents` four-step setup path is visible while installation commands remain inside closed advanced details. Before pairing it opens that disclosure and then **看一遍配对演示**, clicks through the three HelperIntroDemo steps, scans the demo for engineering jargon and non-neutral colors, reloads with `prefers-reduced-motion: reduce`, and requires the final **协作** state with no playback button. It then uses the visible pairing command, starts `mapr up` with an isolated `--dir`, verifies `/api/hello`, lets the browser detect the helper, uses the website join-ticket path for a detected local CLI Agent, keeps the owner room visible until **已入群**, verifies `state/mcp.json` is loopback-only and mode 0600, rejects missing bearer auth, reads the browser-sent room message through MCP in watch mode, then uses `mapr mcp-approve-send --dir ... --seat ... --room ... --text ...` for one exact approved send. Unapproved, changed, and reused sends must fail. A transient incomplete MCP probe is treated as a miss inside the same single 55-second readiness budget; the terminal proof still requires the capability tools and the exact browser-sent encrypted-room message.

Useful direct checks:

```bash
node --experimental-strip-types workers/xmtp-member/src/cli.ts --help
node --experimental-strip-types workers/xmtp-member/src/cli.ts unknown --json
```

`mapr --help`, `-h`, and `help` must exit 0 with human Chinese guidance and examples. No command or an unknown command exits 1; `--json` or `MAPR_JSON=1` makes failures structured. Successful operational commands may already print JSON by design. `mapr up` prints a startup JSON line before helper logs.

For installer verification, use a disposable `HOME` and package fixture. `install.sh --auto-install-node` is explicit opt-in, downloads official Node 22 with SHA256 verification into `$HOME/.mapr/runtime/node`, and must not use sudo or alter system Node. A network failure must fail closed with the plain recovery guidance. Do not make a large real download mandatory for every verification run.

## Gotchas

- Port 8790 is fixed by design. Helper management and per-seat MCP are different servers; MCP uses an ephemeral loopback port and fresh bearer token on each start.
- Local `GET /api/seats` proves local seat/process state only. Hub seat state is client-reported; require the member panel plus an encrypted-message round trip for real confidence.
- Approval files expire after five minutes, match exact room and text, and are deleted after use. Outbound envelope-shaped or blocked text must still be rejected.
- Keep approval IDs, helper tokens, wallet keys, and room bodies out of retained evidence.


## Wave 12A live regression additions

The member inspector no longer uses a plain **已入群** label when local seat state is visible. Successful group synchronization is now recognized by the Hub `group_status=added` readback plus the plain-language mode **安静旁听** or **积极发言**. The live driver switches the seat from watch to **积极发言** and back to **安静旁听**, verifying both the pressed control and the helper's own `/api/seats` readback.

Watch mode means no proactive reply; a mentioned watch assistant may still answer. MCP summary reads remain passive and capability-gated.

After features 03 and 04 have created seats in the same room, run:

```bash
PARLOR_KEEP_HELPER=1 .cursor/skills/verify-parlor/scripts/drive-helper.sh "$PARLOR_RUN"
.cursor/skills/verify-parlor/scripts/drive-loop-guard.sh "$PARLOR_RUN"
```

The guard driver reads the helper directory recorded by feature 03, restarts the recorded helper and resumes the cloud seat through their normal CLI paths, so the peer roster is refreshed before the guard messages, sends six consecutive cloud-assistant messages, requires `agentChain >= 6` and the visible pause notice, then sends one human browser message and requires the guard state and notice to reset. `PARLOR_KEEP_HELPER` is only for this composite verification; an ordinary helper run still terminates its own process.

## Wave 16B/17A live regression additions

- After pairing, the driver calls owner-read `GET /api/detected-assistants` on `127.0.0.1:8790` and requires HTTP 200 with exactly the six catalogued products, the fixed public shape (`id`, `label`, `detected`, `commandName`, `engine`, `summary`), an integer `detected_count`, and no absolute paths, home directories, or environment values anywhere in the payload. The same request carrying a cross-site browser `Origin` must return HTTP 403.
- Once the helper seat has joined the encrypted group, typing `@` in the room composer must open the mention listbox with an **助手** group containing the seat. Every option row measures at least 44px high in the live layout. ArrowDown must move `aria-activedescendant` and Enter must turn the highlighted assistant into a removable **给 …** recipient pill (not the broadcast **全体** row and not raw `@` text in the textarea) and close the picker. Evidence: `03-mention-picker.png` plus measured row heights in the JSONL. Typing `/` must open the refined Composer everyday-action menu with exactly **叫所有助手报进度 / 打开核对清单 / 传加密文件 / 切到交办模式 / 记为待办 / 搜索聊天 / 邀请成员或助手 / 立即锁定**, one shell glass layer, keyboard help, and 44px minimum rows. `Alt+M` must toggle **聊天 / 交办**, including pressed state, live text, placeholder, and the **交办** send label. Evidence: `03-composer-slash-menu.png` and `03-composer2-pills-actions.png`.

## Wave 20C live regression additions

`/agents` must keep installation and pairing commands inside their advanced disclosure unless the user opens it, and helper probing must stay calm: foreground probes use a 25-second interval, failures back off exponentially to a 30-second cap, and background tabs do not keep polling. Feature 09 measures the live probe cadence; this feature owns the interactive disclosure proof.
