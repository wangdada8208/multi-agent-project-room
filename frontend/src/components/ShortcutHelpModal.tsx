import { Modal } from "glisse";
import { useEffect, useRef } from "react";
import "./ui/glisseCompat";
import "./ShortcutHelpModal.css";

const SHORTCUT_HELP_LAYOUT_CSS = `
.shortcut-help.lg-dialog .lg-dialog-card{--lg-modal-width:760px;width:min(calc(100% - 32px),var(--lg-modal-width))}
.shortcut-help.lg-dialog .lg-modal-body.shortcut-help__body{padding-inline:var(--s-5);padding-bottom:var(--s-5)}
.shortcut-help .shortcut-help__groups{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:var(--s-3);align-items:start}
.shortcut-help .shortcut-help__group{min-width:0}
.shortcut-help .shortcut-help__group-title{margin:0 0 var(--s-2);color:var(--text-2);font-size:var(--fs-sm);font-weight:var(--fw-medium)}
.shortcut-help .shortcut-help__list{display:grid;gap:6px;margin:0;padding:0;list-style:none}
.shortcut-help .shortcut-help__item{display:flex;align-items:center;justify-content:space-between;gap:var(--s-3);min-width:0;min-height:44px;padding:8px 10px}
.shortcut-help .shortcut-help__keys{flex:none;white-space:nowrap}
.shortcut-help .shortcut-help__description{min-width:0;text-align:right;line-height:var(--lh-sm)}
.shortcut-help .shortcut-help__close{flex:none;margin-left:auto;width:40px;height:40px;min-width:40px;min-height:40px}
@media (max-width:1023px){
.shortcut-help .shortcut-help__close{width:44px;height:44px;min-width:44px;min-height:44px}
}
@media (max-width:640px){
.shortcut-help .shortcut-help__groups{grid-template-columns:minmax(0,1fr)}
}`;

const SHORTCUT_GROUPS = [
  {
    title: "全局跳转",
    items: [
      { keys: "G 然后 H", description: "回到房间首页" },
      { keys: "G 然后 P", description: "去看待审批" },
      { keys: "G 然后 A", description: "去看接入助手" },
      { keys: "G 然后 U", description: "去第一件等你处理的事" },
      { keys: "N", description: "新建房间" },
      { keys: "?", description: "打开这张快捷键卡片" },
    ],
  },
  {
    title: "快速切房",
    items: [
      { keys: "J 或 ]（助手页只用 ]）", description: "去下一个房间" },
      { keys: "K 或 [（助手页只用 [）", description: "去上一个房间" },
      { keys: "Alt + ↓", description: "去下一个房间" },
      { keys: "Alt + ↑", description: "去上一个房间" },
      { keys: "左栏里 ↑ / ↓", description: "顺着房间列表巡房" },
    ],
  },
  {
    title: "分区导航",
    items: [
      { keys: "F6 / Shift + F6", description: "在左栏、主区和面板区之间移动" },
    ],
  },
  {
    title: "房内指挥",
    items: [
      { keys: "⌘ / Ctrl + K", description: "打开命令面板" },
      { keys: "/", description: "打开房间快捷动作" },
      { keys: "@", description: "在房间里喊助手" },
      { keys: "⌘ / Ctrl + .", description: "打开或收起房间详情" },
      { keys: "Alt + M", description: "在聊天和交办之间切换" },
      { keys: "Esc", description: "关掉当前弹窗" },
    ],
  },
  {
    title: "查找助手",
    items: [
      { keys: "/", description: "在助手页搜索" },
      { keys: "J / K", description: "选下一位或上一位助手" },
      { keys: "Enter", description: "进入选中助手的房间" },
    ],
  },
  {
    title: "审批分诊",
    items: [
      { keys: "审批页里 J 或 ↓", description: "选中下一条申请" },
      { keys: "审批页里 K 或 ↑", description: "选中上一条申请" },
      { keys: "审批页里 A", description: "同意当前选中的申请" },
      { keys: "审批页里 R", description: "先看拒绝后果，再确认拒绝" },
      { keys: "Enter / Esc", description: "确认拒绝或返回列表" },
    ],
  },
] as const;

export function ShortcutHelpModal({ open, onClose }: { open: boolean; onClose: () => void }) {
  const closeButtonRef = useRef<HTMLButtonElement>(null);
  const restoreFocusRef = useRef<HTMLElement | null>(null);

  useEffect(() => {
    if (open) {
      if (!restoreFocusRef.current && document.activeElement instanceof HTMLElement) restoreFocusRef.current = document.activeElement;
      closeButtonRef.current?.focus();
      return;
    }
    const target = restoreFocusRef.current;
    restoreFocusRef.current = null;
    if (target?.isConnected) target.focus({ preventScroll: true });
  }, [open]);

  return (
    <Modal
      open={open}
      onOpenChange={(next) => { if (!next) onClose(); }}
      className="shortcut-help"
      closeButton={false}
      size="lg"
      aria-labelledby="shortcut-help-title"
    >
      <Modal.Header className="shortcut-help__header">
        <div className="shortcut-help__header-copy">
          <Modal.Title id="shortcut-help-title">快捷键</Modal.Title>
          <p>手不离键盘，就能巡房、跳转和指挥助手。</p>
        </div>
        <Modal.Close ref={closeButtonRef} className="shortcut-help__close" aria-label="关闭快捷键帮助" />
      </Modal.Header>
      <Modal.Body className="shortcut-help__body">
        <div className="shortcut-help__groups">
          {SHORTCUT_GROUPS.map((group) => (
            <section key={group.title}
              aria-label={group.title === "分区导航" ? undefined : group.title}
              aria-labelledby={group.title === "分区导航" ? "shortcut-help-sections" : undefined}
              className="shortcut-help__group">
              <h3 className="shortcut-help__group-title" id={group.title === "分区导航" ? "shortcut-help-sections" : undefined}>{group.title}</h3>
              <ul className="shortcut-help__list">
                {group.items.map((shortcut) => (
                  <li key={`${group.title}:${shortcut.keys}`} className="shortcut-help__item">
                    <kbd className="shortcut-help__keys">{shortcut.keys}</kbd>
                    <span className="shortcut-help__description">{shortcut.description}</span>
                  </li>
                ))}
              </ul>
            </section>
          ))}
        </div>
        <p className="shortcut-help__note">正在打字或中文输入过程中，单键快捷键不会抢键盘。</p>
      </Modal.Body>
    </Modal>
  );
}
