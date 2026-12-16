import { Modal } from "glisse";
import { useEffect, useRef } from "react";
import "./ui/glisseCompat";
import "./ShortcutHelpModal.css";

const SHORTCUT_GROUPS = [
  {
    title: "常去的地方",
    items: [
      { keys: "G 然后 H", description: "回到房间首页" },
      { keys: "G 然后 P", description: "去看待审批" },
      { keys: "G 然后 A", description: "去助手页" },
      { keys: "G 然后 U", description: "去第一件等你处理的事" },
      { keys: "N", description: "新建房间" },
      { keys: "?", description: "查看快捷键" },
      { keys: "/", description: "在首页找房间" },
    ],
  },
  {
    title: "换房间",
    items: [
      { keys: "J 或 ]", description: "去下一个房间（助手页只用 ]）" },
      { keys: "K 或 [", description: "去上一个房间（助手页只用 [）" },
      { keys: "Alt + ↓", description: "去下一个房间" },
      { keys: "Alt + ↑", description: "去上一个房间" },
      { keys: "↑ / ↓", description: "在左栏选房间" },
    ],
  },
  {
    title: "在房间里",
    items: [
      { keys: "⌘ / Ctrl + K", description: "搜索房间或找操作" },
      { keys: "/", description: "查看房间里能做的事" },
      { keys: "@", description: "写消息时选一位助手" },
      { keys: "⌘ / Ctrl + .", description: "打开或收起房间详情" },
      { keys: "Alt + M", description: "在聊天和交办之间切换" },
      { keys: "Enter", description: "发送消息" },
      { keys: "Shift + Enter", description: "换一行" },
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
    title: "处理审批",
    items: [
      { keys: "J 或 ↓", description: "选中下一条申请" },
      { keys: "K 或 ↑", description: "选中上一条申请" },
      { keys: "A", description: "同意当前选中的申请" },
      { keys: "R", description: "先看拒绝后果，再确认拒绝" },
      { keys: "Enter / Esc", description: "确认拒绝或返回列表" },
    ],
  },
  {
    title: "在页面里移动",
    items: [
      { keys: "F6 / Shift + F6", description: "在左栏、页面中间和右栏之间移动" },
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
    >
      <Modal.Header className="shortcut-help__header">
        <Modal.Title>快捷键</Modal.Title>
        <Modal.Close ref={closeButtonRef} className="shortcut-help__close" aria-label="关闭快捷键帮助" />
      </Modal.Header>
      <Modal.Body className="shortcut-help__body">
        <div className="shortcut-help__groups">
          {SHORTCUT_GROUPS.map((group, index) => (
            <section key={group.title} aria-labelledby={`shortcut-help-group-${index}`} className="shortcut-help__group">
              <h3 className="shortcut-help__group-title" id={`shortcut-help-group-${index}`}>{group.title}</h3>
              <ul className="shortcut-help__list">
                {group.items.map((shortcut) => (
                  <li key={shortcut.keys} className="shortcut-help__item">
                    <span className="shortcut-help__description">{shortcut.description}</span>
                    <kbd className="shortcut-help__keys">{shortcut.keys}</kbd>
                  </li>
                ))}
              </ul>
            </section>
          ))}
        </div>
        <p className="shortcut-help__note">打字时，换房间和页面跳转的按键会暂停。</p>
      </Modal.Body>
    </Modal>
  );
}
