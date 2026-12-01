# Team invite and roles

An owner can invite a second human into the encrypted room and choose whether they can participate or only observe.

## Sub-features

- `team-invite` issues advanced or simple human invitations and revokes unused invitations.
- `team-redeem` preserves the invite across login, records approval, and completes signed address redemption.
- `team-roles` confirms member and observer permissions from independent browser contexts.
- `team-decision` covers approval, rejection, revocation, and XMTP group synchronization.

## How to get to it (user POV)

- In `/rooms/<roomId>`, select **邀请** in the desktop room header or open the **邀请** tab in the inspector. On a phone, use the icon accessible as **邀请成员或助手**; the inspector becomes a bottom panel.
- The simplified creation surface is **创建邀请链接**. Roles are **可以一起聊并带自己的助手** and **只能看**. The main action is **生成并复制邀请链接**. Approval is initially enabled when the panel is open. After generation the card stays compact: readable host plus link tail, a primary copy action, and **查看完整链接** as an explicit expansion; the full token is not exposed by default.
- Existing invitations, use count, scopes, direct-address pull, and **吊销** are behind **高级选项**.
- In another browser profile, paste the invite link into the address bar. The `/setup` invite paste box is mainly for a zero-room account.
- Use **打开成员**, the inline **等你拍板** decision card in the message stream, or desktop **待审批** as owner. The inline owner decision button is **同意**; the cross-room approvals center also uses **同意**. Member role details are under **成员权限与加密身份**.

## Driving it with browser-harness

Preconditions: a bound XMTP group, a synthetic owner, and independent browser contexts for the second and third humans. Run:

```bash
.cursor/skills/verify-parlor/scripts/drive-team.sh "$PARLOR_RUN"
```

The driver creates isolated Chromium browser contexts with `Target.createBrowserContext`, registers invited users through the login-preserving invite path, verifies the compact generated-invite card and real clipboard copy of the complete link, verifies the branded pre-approval waiting page, confirms the owner `/approvals` row shows the invitee display name plus `@username` rather than the generic **协作者** fallback, proves the Wave 31B home attention queue in **去拍板 / 看看 / 去验收** order with rail and room-card status pills while `/home` keeps exactly one `home-summary` request, proves the Wave 32A collapsed desktop inspector, inline decision card, low-noise assistant strip, **现在** peek drawer, and four-tab focus panel, exercises the visible inline owner approval control without a page jump, lets the invitee unlock/register encryption after approval, alternates back to the visible unlocked owner room for XMTP synchronization, verifies member sending after bounded slow-sync recovery, verifies observer readiness and exercises the visible **重新尝试** recovery at most once when real XMTP synchronization exceeds the product deadline, verifies observer read-only mode and decryption of post-join room traffic, and exercises rejection/revocation boundaries. Before finishing it returns to `/home` after all approvals and work states are resolved and requires the whole attention queue plus every left-rail and room-card status pill to disappear while the request fanout remains exactly one `home-summary`. Contexts are disposed afterward.

Expected correct flow for an approval-required human invite: after accepting the invite, the invitee sees a branded Parlor waiting page headed **已提交加入申请**, room-context guidance, **正在自动检查状态**, **立即检查**, and safe **回到我的房间** paths instead of a no-access dead end. The page softly rechecks about every five seconds. After the owner approves, the invitee is allowed into the room, unlocks/creates the local encryption identity, and the signed-address redemption completes. If the room instead shows only **你没有这个房间的访问权限** or no coherent waiting state, record that as a product gap; do not encode it as desired behavior.

Manual additions: verify advanced use count, suggested scopes, direct-address pull semantics, encrypted draft restore in each identity, session-unlock opt-in/manual lock behavior, and safe Markdown rendering across member and observer sessions.

## Gotchas

- Separate tabs in one browser profile share authentication and browser encryption storage. Use independent browser contexts or profiles.
- Approval itself does not add an XMTP address. The owner browser must be visible, unlocked, and allowed to run its roughly five-second sync loop.
- A member who joins an encrypted group later cannot decrypt traffic sent before their join epoch. Verify observer decryption with a message sent after the observer is in the group; expecting pre-join history would contradict the encryption boundary.
- **只读分享** is a public unauthenticated plaintext-Hub-room feature and is unavailable for XMTP rooms. It is not observer membership. Observer mode is enforced by the product interface; the underlying XMTP group membership itself does not create a protocol-level read-only role.
- Never retain invite tokens, private keys, passphrases, or private room text in evidence.


## Wave 12A live regression note

The observer proof must wait for the encrypted ready state before the member sends the post-join message. The read-only composer can appear before XMTP group synchronization completes; treating it as readiness creates a pre-join message that the observer is deliberately unable to decrypt. The driver now requires **端到端加密对话已就绪** or **已端到端加密** before sending.

## Wave 16A live regression additions

The invite-generation proof now fails if the complete invite URL or token is visible before **查看完整链接** is chosen. It uses a real pointer click on the primary copy control and compares the clipboard API payload with the explicitly expanded complete room invite; retained evidence records only invocation counts and the last four link characters. The waiting-page proof requires the Parlor brand header, automatic checking status, explanation copy, immediate-check action, and `/home` return links. The owner approval proof navigates to `/approvals` and requires the pending human row to contain the registered display name and exact `@username`; a row falling back to **协作者** is a failure even if approval itself still works. Before clicking **同意**, it also requires the inline decision card to show the same real display name and plain consequences rather than the generic collaborator fallback; the old room-top banner must be absent.

## Wave 16C live regression additions

The invalid-invite boundary copy (`邀请链接不存在或已失效`, HTTP 404, no bare English fallback) is asserted against the live API in feature 08's composite driver, because that driver already owns an authenticated browser session and avoids spending this feature's registration rate-limit budget. The pure whitespace/invisible-character name boundaries for rooms and assistant display names are asserted there for the same reason.

## Wave 29A live regression additions

The member and observer encrypted-readiness proofs now record readiness time and fail if the bounded **重试连接** error remains visible at readiness. If the product first reaches its bounded slow-sync deadline while the owner device is being synchronized, the driver clicks the plain-language **重新尝试** recovery exactly once and requires the same bounded unlock path to recover; it never loops repeated retries. `zero_retries=true` still means every ordered browser driver itself ran once, not that the product’s designed recovery affordance is forbidden.

## Wave 31B/32A live regression additions

While the human approval is pending, the driver creates two synthetic helper-owned seats through the production helper API and writes one blocked state plus one needs-review state through the owner API, so live worker state reporting cannot overwrite the fixtures. `/home` must render exactly three attention items in **进房看 / 看看 / 去验收** order, exclude ordinary working states, show the matching room-card and left-rail status pills, and still make exactly one `/api/v1/home-summary` resource request with zero legacy rooms or per-room fanout. At 390px the same queue must keep the desktop `J/K` legend at `display: none` while the triage items remain visible. The driver also uses real `J/K` key events to prove the highlight moves inside the queue without triggering global room touring, uses `S` then `U` to prove later-reminder undo, and rejects a later applicant with `R` through the five-second reversible submission. After the states return to idle and all invitations are decided, the calm-home proof requires zero `.wb-attention`, `.app-rail__status-pill`, and `.wb-room-status-pill` nodes with the same one-request invariant.

In the room, the desktop inspector defaults to level 0: no aside/panel and only the quiet status pill when attention exists. Clicking the pill opens level 1 **现在** with pending decisions, assistant states, online members, and **完整管理** entries; choosing **成员** opens level 2 with exactly **成员 / 邀请 / 规则 / 动态**. The stream itself carries the decision card, and approval or rejection must not change the room URL. The assistant status strip is one low-noise line with at most two visible assistants and no logs, task bodies, URLs, payloads, or engineering field names.
