import { ArrowRight, Laptop, RefreshCw } from "lucide-react";
import type { DetectedAssistant } from "../../lib/detectedAssistants";
import { NamedBrandIcon } from "../ui/BrandIcon";
import { Button } from "../ui/Button";
import { AgentGlassBackdrop } from "./GlassBackdrop";
import { Tag } from "../ui/Tag";

export type DirectJoinHelperState = "checking" | "offline" | "unpaired" | "paired";
export type DirectJoinRoomState = "loading" | "empty" | "needs-selection" | "selected";

/**
 * `/agents` 的一键入房引导卡。它必须一直留在桌面上：
 * 自动发现成功时列出“加入房间”；发现为空、扫描慢、未配对或没选房间时，
 * 原位显示下一步，绝不能只剩一片空白。
 */
export function DetectedAssistantsCard({
  items,
  roomSelected,
  joiningKey,
  seatedKeys,
  helperPaired = true,
  helperState,
  roomState,
  detectionLoading = false,
  pendingUnlock = false,
  scanning = false,
  onOpenLocalSetup,
  onRescan,
  onJoin,
}: {
  items: readonly DetectedAssistant[];
  roomSelected: boolean;
  joiningKey?: string | null;
  seatedKeys?: ReadonlySet<string>;
  helperPaired?: boolean;
  helperState?: DirectJoinHelperState;
  roomState?: DirectJoinRoomState;
  detectionLoading?: boolean;
  pendingUnlock?: boolean;
  scanning?: boolean;
  onOpenLocalSetup?: () => void;
  onRescan?: () => void;
  onJoin: (key: string) => void;
}) {
  const effectiveHelperState: DirectJoinHelperState = helperState ?? (helperPaired ? "paired" : "unpaired");
  const joining = Boolean(joiningKey);
  const effectiveRoomState: DirectJoinRoomState = roomState ?? (roomSelected ? "selected" : "needs-selection");

  let title = "已在这台电脑发现以下助手";
  let detail = roomSelected
    ? effectiveHelperState === "paired" ? "选一个加入当前房间，不用手填命令。" : "先完成电脑配对，之后就能一键加入。"
    : "先选择房间，就能一键加入。";
  let emptyAction: "setup" | "rescan" | null = null;

  if (pendingUnlock) {
    title = "还差一步：设置房间锁密码";
    detail = "设置完成后，助手会继续加入房间。";
    emptyAction = "setup";
  } else if (joining) {
    title = "正在把助手送进房间…";
    detail = "请稍等，完成后这里会告诉你下一步。";
  } else if (effectiveRoomState === "loading") {
    title = "正在读取你的房间…";
    detail = "房间出来后，这里会显示能一键加入的助手。";
  } else if (effectiveRoomState === "empty") {
    title = "先创建一个房间";
    detail = "房间创建好后，就能把这电脑上的助手加进去。";
  } else if (effectiveRoomState === "needs-selection") {
    title = "先选择要接入的房间";
    detail = "选好房间后，这台电脑上能加入的助手会显示在这里。";
  } else if (effectiveHelperState === "checking") {
    title = "正在看看这台电脑能不能一键加入";
    detail = "不会打断你；也可以先复制下面的提示词。";
  } else if (effectiveHelperState === "offline") {
    title = "想让电脑助手一键进房，先打开电脑连接程序";
    detail = "打开后回到这里配对；也可以先复制下面的提示词给助手。";
    emptyAction = "setup";
  } else if (effectiveHelperState === "unpaired") {
    title = "先完成电脑配对，就能一键加入";
    detail = "配对只需一次。完成后，这里会出现清晰的“加入房间”按钮。";
    emptyAction = "setup";
  } else if (scanning || detectionLoading) {
    title = "正在整理这台电脑上的助手…";
    detail = "第一次扫描可能要多等几秒。";
    emptyAction = items.length === 0 ? "rescan" : null;
  } else if (items.length === 0) {
    title = "还没有看到可一键加入的助手";
    detail = "如果你刚装好一个助手，用下面的「重新扫描本电脑」再看一次；也可以展开更多方式。";
    emptyAction = "rescan";
  }

  return (
    <section className="wb-discovered" aria-labelledby="wb-discovered-title">
      <AgentGlassBackdrop />
      <div className="wb-discovered__head">
        <span className="wb-discovered__icon" aria-hidden="true"><Laptop size={18} strokeWidth={1.9} /></span>
        <div>
          <h2 id="wb-discovered-title">{title}</h2>
          <p>{detail}</p>
        </div>
        {emptyAction === "setup" && onOpenLocalSetup && (
          <Button variant="secondary" size="sm" onClick={onOpenLocalSetup}>
            {pendingUnlock ? "去设置房间锁" : "查看配对方法"}
          </Button>
        )}
        {emptyAction === "rescan" && onRescan && (
          <Button variant="secondary" size="sm" disabled={scanning} onClick={onRescan} icon={<RefreshCw aria-hidden="true" />}>
            {scanning ? "正在扫描…" : "重新扫描本电脑"}
          </Button>
        )}
      </div>
      {items.length > 0 && <div className="wb-discovered__list">
        {items.map((item) => {
          const seated = seatedKeys?.has(item.key) ?? false;
          const rowJoining = joiningKey === item.key;
          return (
            <article className="wb-discovered__row" key={item.key}>
              <span className="wb-discovered__product-icon" aria-hidden="true">
                <NamedBrandIcon name={item.displayName} fallback="terminal" size={19} />
              </span>
              <div className="wb-discovered__copy">
                <strong>{item.displayName}</strong>
                <small>{item.description}</small>
              </div>
              {seated ? <Tag tone="ok">已在当前房间</Tag> : (
                <Button
                  variant="secondary"
                  size="sm"
                  disabled={!roomSelected || Boolean(joiningKey)}
                  onClick={() => onJoin(item.key)}
                >
                  {rowJoining ? "正在加入…" : effectiveHelperState === "paired"
                    ? <>加入房间 <ArrowRight size={14} strokeWidth={2} aria-hidden="true" /></>
                    : "先完成配对"}
                </Button>
              )}
            </article>
          );
        })}
      </div>}
    </section>
  );
}
