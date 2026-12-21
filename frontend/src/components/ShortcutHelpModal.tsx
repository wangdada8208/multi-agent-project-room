import { Modal } from "glisse";
import { Search, X } from "lucide-react";
import { Fragment, useEffect, useMemo, useRef, useState, type MutableRefObject, type RefObject } from "react";
import {
  buildShortcutFilterEmptyState,
} from "../domain/shellPanelsAndPermissionsUx";
import {
  filterShortcutGroups,
  splitShortcutTokens,
  type ShortcutPlatform,
} from "../lib/domain/roomHeaderTrust";
import "./ui/glisseCompat";
import "./ShortcutHelpModal.css";

const SHORTCUT_GROUPS = [
  { title: "常去的地方", items: [
    { keys: "G 然后 H", description: "回到房间首页" },
    { keys: "G 然后 P", description: "去看待审批" },
    { keys: "G 然后 A", description: "去助手页" },
    { keys: "G 然后 U", description: "去第一件等你处理的事" },
    { keys: "N", description: "新建房间" },
    { keys: "?", description: "查看快捷键" },
    { keys: "/", description: "在首页找房间" },
  ] },
  { title: "换房间", items: [
    { keys: "J 或 ]", description: "去下一个房间（助手页只用 ]）" },
    { keys: "K 或 [", description: "去上一个房间（助手页只用 [）" },
    { keys: "Alt + ↓", description: "去下一个房间" },
    { keys: "Alt + ↑", description: "去上一个房间" },
    { keys: "↑ / ↓", description: "在左栏选房间" },
  ] },
  { title: "在房间里", items: [
    { keys: "⌘ / Ctrl + K", description: "搜索房间或找操作" },
    { keys: "/", description: "查看房间里能做的事" },
    { keys: "@", description: "写消息时选一位助手" },
    { keys: "⌘ / Ctrl + .", description: "打开或收起房间详情" },
    { keys: "Alt + M", description: "在聊天和交办之间切换" },
    { keys: "Enter", description: "发送消息" },
    { keys: "Shift + Enter", description: "换一行" },
    { keys: "Esc", description: "关掉当前弹窗" },
  ] },
  { title: "查找助手", items: [
    { keys: "/", description: "在助手页搜索" },
    { keys: "J / K", description: "选下一位或上一位助手" },
    { keys: "Enter", description: "进入选中助手的房间" },
  ] },
  { title: "处理审批", items: [
    { keys: "J 或 ↓", description: "选中下一条申请" },
    { keys: "K 或 ↑", description: "选中上一条申请" },
    { keys: "A", description: "同意当前选中的申请" },
    { keys: "R", description: "先看拒绝后果，再确认拒绝" },
    { keys: "Enter / Esc", description: "确认拒绝或返回列表" },
  ] },
  { title: "在页面里移动", items: [
    { keys: "F6 / Shift + F6", description: "在左栏、页面中间和右栏之间移动" },
  ] },
] as const;

export function ShortcutHelpModal({ open, onClose }: { open: boolean; onClose: () => void }) {
  const closeButtonRef = useRef<HTMLButtonElement>(null);
  const restoreFocusRef = useRef<HTMLElement | null>(null);
  const [query, setQuery] = useState("");
  const [platform, setPlatform] = useState<ShortcutPlatform>("both");
  useShortcutFocus(open, closeButtonRef, restoreFocusRef, () => setQuery(""));
  const { byTitle, matched } = useShortcutFilter(query, platform);
  const emptyHint = buildShortcutFilterEmptyState(query).hint;
  return <Modal open={open} onOpenChange={(next) => { if (!next) onClose(); }} className="shortcut-help" closeButton={false} size="lg">
    <Modal.Header className="shortcut-help__header">
      <div className="shortcut-help__title-wrap"><Modal.Title>快捷键</Modal.Title><span className="shortcut-help__count" aria-live="polite">{query.trim() ? `${matched} / ${TOTAL}` : `共 ${TOTAL} 项`}</span></div>
      <Modal.Close ref={closeButtonRef} className="shortcut-help__close" aria-label="关闭快捷键帮助" />
    </Modal.Header>
    <Modal.Body className="shortcut-help__body">
      <ShortcutToolbar query={query} platform={platform} onQueryChange={setQuery} onPlatformChange={setPlatform} />
      {matched > 0 ? <div className="shortcut-help__groups">
        {SHORTCUT_GROUPS.map((group, index) => (
          byTitle.get(group.title)?.length ? <section key={group.title} aria-labelledby={`shortcut-help-group-${index}`} className="shortcut-help__group">
            <h3 className="shortcut-help__group-title" id={`shortcut-help-group-${index}`}>{group.title}</h3>
            <ul className="shortcut-help__list">
              {byTitle.get(group.title)!.map((shortcut) => <li key={`${group.title}-${shortcut.description}-${shortcut.keys}`} className="shortcut-help__item"><span className="shortcut-help__description">{shortcut.description}</span><kbd className="shortcut-help__keys" data-keys={shortcut.keys}>{renderKeycaps(shortcut.keys)}</kbd></li>)}
            </ul>
          </section> : null
        ))}
      </div> : <ShortcutEmpty onReset={() => setQuery("")} />}
      <p className="shortcut-help__note" data-empty-hint={emptyHint}>打字时，换房间和页面跳转的按键会暂停。</p>
    </Modal.Body>
  </Modal>;
}

function useShortcutFocus(
  open: boolean,
  closeButtonRef: RefObject<HTMLButtonElement | null>,
  restoreFocusRef: MutableRefObject<HTMLElement | null>,
  resetQuery: () => void,
) {
  useEffect(() => {
    if (open) {
      if (!restoreFocusRef.current && document.activeElement instanceof HTMLElement) restoreFocusRef.current = document.activeElement;
      closeButtonRef.current?.focus();
      return;
    }
    resetQuery();
    const target = restoreFocusRef.current;
    restoreFocusRef.current = null;
    if (target?.isConnected) target.focus({ preventScroll: true });
  }, [open]);
}

function useShortcutFilter(query: string, platform: ShortcutPlatform) {
  return useMemo(() => {
    const groups = filterShortcutGroups(SHORTCUT_GROUPS, query, platform);
    return {
      byTitle: new Map(groups.map((g) => [g.title, g.items])),
      matched: groups.reduce((sum, g) => sum + g.items.length, 0),
    };
  }, [query, platform]);
}

const TOTAL = SHORTCUT_GROUPS.reduce((sum, group) => sum + group.items.length, 0);

const PLATFORM_OPTIONS: readonly { value: ShortcutPlatform; label: string }[] = [
  { value: "both", label: "通用" },
  { value: "mac", label: "Mac ⌘" },
  { value: "other", label: "Windows / Linux" },
];

function renderKeycaps(keys: string) {
  return splitShortcutTokens(keys).map((token, idx) => (
    token.kind === "key"
      ? <span key={idx} className="shortcut-help__cap">{token.text}</span>
      : <Fragment key={idx}><span className="shortcut-help__sep">{token.text}</span></Fragment>
  ));
}

function ShortcutToolbar({ query, platform, onQueryChange, onPlatformChange }: {
  query: string;
  platform: ShortcutPlatform;
  onQueryChange: (value: string) => void;
  onPlatformChange: (value: ShortcutPlatform) => void;
}) {
  return (
    <div className="shortcut-help__toolbar">
      <div className="shortcut-help__search-wrap">
        <Search size={15} strokeWidth={1.9} className="shortcut-help__search-icon" aria-hidden="true" />
        <input
          type="search"
          className="shortcut-help__search"
          value={query}
          aria-label="搜索快捷键"
          placeholder="按操作或按键筛选…"
          onChange={(event) => onQueryChange(event.target.value)}
        />
        {query && (
          <button type="button" className="shortcut-help__clear" aria-label="清空搜索" onClick={() => onQueryChange("")}>
            <X size={14} aria-hidden="true" />
          </button>
        )}
      </div>
      <div className="shortcut-help__platforms" role="group" aria-label="按键显示方式">
        {PLATFORM_OPTIONS.map((option) => (
          <button
            key={option.value}
            type="button"
            className={`shortcut-help__platform-btn${platform === option.value ? " shortcut-help__platform-btn--active" : ""}`}
            aria-pressed={platform === option.value}
            onClick={() => onPlatformChange(option.value)}
          >
            {option.label}
          </button>
        ))}
      </div>
    </div>
  );
}

function ShortcutEmpty({ onReset }: { onReset: () => void }) {
  const empty = buildShortcutFilterEmptyState("");
  return (
    <div className="shortcut-help__empty" role="status">
      <p>{empty.title}</p>
      <button type="button" className="shortcut-help__reset" onClick={onReset}>{empty.actionLabel}</button>
    </div>
  );
}
