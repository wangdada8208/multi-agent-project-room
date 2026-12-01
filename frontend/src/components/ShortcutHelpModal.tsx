import { X } from "lucide-react";
import { Modal } from "glisse";
import { useEffect, useRef, type CSSProperties } from "react";
import "./ui/glisseCompat";

const SHORTCUT_GROUPS = [
  {
    title: "全局跳转",
    items: [
      { keys: "G 然后 H", description: "回到房间列表" },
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
      { keys: "J 或 ]", description: "去下一个房间" },
      { keys: "K 或 [", description: "去上一个房间" },
      { keys: "Alt + ↓", description: "去下一个房间" },
      { keys: "Alt + ↑", description: "去上一个房间" },
      { keys: "左栏里 ↑ / ↓", description: "顺着房间列表巡房" },
    ],
  },
  {
    title: "房内指挥",
    items: [
      { keys: "⌘ / Ctrl + K", description: "打开命令面板" },
      { keys: "@", description: "在房间输入框里呼叫助手" },
      { keys: "/", description: "输入框外找房间；输入框内打开房间动作" },
      { keys: "Shift + Tab", description: "在聊天和交接之间切换" },
      { keys: "Esc", description: "关掉当前弹窗" },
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

const panelStyle: CSSProperties = {
  width: "min(100%, 760px)",
  maxHeight: "calc(100dvh - 96px)",
  overflowY: "auto",
};

const groupsStyle: CSSProperties = {
  display: "grid",
  gridTemplateColumns: "repeat(auto-fit, minmax(210px, 1fr))",
  gap: "var(--s-3)",
};

const groupTitleStyle: CSSProperties = {
  margin: "0 0 var(--s-2)",
  color: "var(--text-2)",
  fontSize: "var(--fs-sm)",
  fontWeight: "var(--fw-medium)",
};

const listStyle: CSSProperties = {
  gap: "6px",
};

const itemStyle: CSSProperties = {
  alignItems: "flex-start",
  gap: "var(--s-3)",
  padding: "8px 10px",
};

const keyStyle: CSSProperties = {
  flex: "none",
  whiteSpace: "nowrap",
};

const descriptionStyle: CSSProperties = {
  minWidth: 0,
  textAlign: "right",
};

export function ShortcutHelpModal({ open, onClose }: { open: boolean; onClose: () => void }) {
  const closeButtonRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (open) closeButtonRef.current?.focus();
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
        <div>
          <Modal.Title id="shortcut-help-title">快捷键</Modal.Title>
          <p>手不离键盘，就能巡房、跳转和指挥助手。</p>
        </div>
        <button ref={closeButtonRef} type="button" aria-label="关闭快捷键帮助" onClick={onClose}>
          <X size={16} strokeWidth={1.9} />
        </button>
      </Modal.Header>
      <Modal.Body className="shortcut-help__body">
        <div style={groupsStyle}>
          {SHORTCUT_GROUPS.map((group) => (
            <section key={group.title} aria-label={group.title}>
              <h3 style={groupTitleStyle}>{group.title}</h3>
              <ul style={listStyle}>
                {group.items.map((shortcut) => (
                  <li key={`${group.title}:${shortcut.keys}`} style={itemStyle}>
                    <kbd style={keyStyle}>{shortcut.keys}</kbd>
                    <span style={descriptionStyle}>{shortcut.description}</span>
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
