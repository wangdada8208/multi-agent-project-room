# Cloud agent and approval

An owner can issue a scoped cloud-assistant invitation, approve or reject the runtime's signed request, and confirm the approved seat reaches the encrypted group.

## Sub-features

- `cloud-invite` generates a one-use, 72-hour, room-scoped command with owner approval on by default.
- `cloud-redemption` submits a signed request from a separate runtime without creating a seat while pending.
- `cloud-decision` approves or rejects and verifies seat/group state and bridge failure/success.
- `cloud-mailbox` verifies the disposable bridge can receive room text and send owner-controlled outbox text after joining.

## How to get to it (user POV)

- Open **接入助手** at `/agents` and expand **更多方式：手动配置与已连接助手管理** on a clean first visit. Then expand **Grok Bot** or **Muse** under **手机和网页直接用的助手**. A room-specific deep link such as `/agents?room=<roomId>&agent=grok` intentionally opens the catalog because it selects that cloud assistant.
- The room **邀请** tab embeds **快速接入云端助手**; there is no visible room link literally named **接入 Agent**. Onboarding's next-step card may link to `/agents` as **去接入智能助手**.
- Decide in the cloud card's **入房审批**, the inline room decision card, or the room **成员** panel. The desktop navigation **待审批** reaches the pending room. The old wide top approval banner must not duplicate the inline card.

## Driving it with browser-harness and mapr

Preconditions: a signed-in owner, an XMTP-bound room, Node 22.6+, and a disposable runtime that can access the same verification Hub and XMTP network. Run:

```bash
.cursor/skills/verify-parlor/scripts/drive-cloud.sh "$PARLOR_RUN"
```

The driver generates the approval-required command in the browser, confirms the approval switch and 72-hour/one-use/room-scope facts, runs a local disposable bridge with a unique `--state-dir`, requires `等待房主审批` and no seat while pending, verifies the cross-room approvals decision center answers who is coming, what approval allows, and what rejection prevents; approves through the five-second undo state with **立即执行**, confirms `/home` refreshes its waiting count to zero, keeps the owner room visible/unlocked until the bridge reports `已进群`, verifies inbound mailbox capture, writes one synthetic outbox file and confirms it in the browser room, then rejects a fresh redemption through the inline **等你拍板** card without leaving the room URL and requires the bridge to fail closed with HTTP 409.

The generated production command is a chained download/install command ending in `node --experimental-strip-types .../cli.ts bridge ...`; it is not literally a preinstalled `mapr bridge` command. Verification may use the checkout-matched CLI directly, but must preserve the invite URL, XMTP environment, and an isolated `--state-dir`.

For a true cloud-provider run, execute the generated command in the actual disposable provider VM and reproduce the same observations. Provider hosting, webhook wake-up, and network permissions are a separate boundary.

## Gotchas

- Approval is on by default; **修改** is only needed to inspect or change it. The control locks while generating, after a matching request exists, or after a seat exists. Changing it after generation revokes the old invite and regenerates the command.
- The post-approval entry copy is **进入房间并完成加密连接** until `group_status` is added, then **进入房间**. There is no manual “pull into group” button.
- Opening the room is insufficient unless the owner is unlocked and the tab is visible; hidden tabs are skipped by group synchronization.
- Cloud invites are room/role/expiry/use scoped, not provider scoped. Pending attempts do not consume the one successful use.
- Reusing a bridge state directory is valid only for the same Hub, room, and XMTP identity; the bridge intentionally avoids redeeming twice on restart. Use a fresh state directory for a genuinely independent redemption and terminate the bridge afterward.


## Wave 12A live regression additions

`/approvals` is now a first-class cross-room decision center, not merely a navigation hint. The driver asserts the three consequence answers, the pre-decision disclosure, the five-second **撤销 / 立即执行** window, and the post-decision home refresh. The live driver opens it on desktop, verifies the pending cloud assistant row and **同意** control, then emulates 390×844, verifies exactly four bottom navigation items (**房间 / 待审批 / 接入助手 / 我的**), opens **待审批**, and approves the pending cloud assistant there with **同意**. It then completes the normal encrypted-group, inbound, outbound, and rejection proof.

Bridge state directories are unique per verification iteration. Never reuse a saved seat directory for a different room or a fresh invitation: the bridge correctly refuses that mismatch.
