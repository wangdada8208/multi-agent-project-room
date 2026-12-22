import {
  dedupeComposerActionIds,
  normalizeComposerActionQuery,
} from "../../domain/streamingMarkdownAndComposerUx";
import { COMPOSER_COMMAND_ACTIONS, type ComposerCommandAction, type ComposerIntent } from "../../lib/domain/composerCommands";

export type ComposerMenuActionId =
  | ComposerCommandAction["id"]
  | "progress"
  | "open-checklist"
  | "attachment";

export type ComposerMenuAction = Omit<ComposerCommandAction, "id"> & {
  id: ComposerMenuActionId;
};

export const composerActionGroup: Record<ComposerMenuActionId, string> = {
  progress: "跟进进度",
  "open-checklist": "跟进进度",
  attachment: "发送与交办",
  handoff: "发送与交办",
  checklist: "跟进进度",
  search: "查找聊天",
  invite: "管理房间",
  lock: "管理房间",
};

const PROGRESS_PROMPT = "@全体 请用两句话报进度：做完了什么、卡在哪里、下一步是什么。";

const quickActions: readonly ComposerMenuAction[] = [
  {
    id: "progress",
    label: "叫所有助手报进度",
    hint: "发出一句 @全体 追问，看看做到哪了",
    insertText: PROGRESS_PROMPT,
    keywords: ["进度", "全体", "助手", "报进度", "status"],
  },
  {
    id: "open-checklist",
    label: "打开核对清单",
    hint: "看看哪些事等你验收或补上",
    insertText: "",
    keywords: ["核对", "清单", "验收", "打开", "checklist"],
  },
  {
    id: "attachment",
    label: "传加密文件",
    hint: "先在这台设备加密，再随消息发出",
    insertText: "",
    keywords: ["文件", "附件", "加密", "上传", "传", "file"],
  },
];

function handoffAction(intent: ComposerIntent): ComposerMenuAction {
  const handoff = COMPOSER_COMMAND_ACTIONS.find((action) => action.id === "handoff");
  if (!handoff) throw new Error("missing handoff composer action");
  return intent === "handoff"
    ? {
        ...handoff,
        label: "切回聊天模式",
        hint: "下一条消息按普通聊天发出",
        keywords: [...handoff.keywords, "聊天", "切回"],
      }
    : {
        ...handoff,
        label: "切到交办模式",
        hint: "把下一条消息说成要完成的样子",
        keywords: [...handoff.keywords, "切到"],
      };
}

export function composerMenuActions(intent: ComposerIntent): ComposerMenuAction[] {
  return dedupeComposerActionIds([
    ...quickActions.slice(0, 2),
    ...COMPOSER_COMMAND_ACTIONS.filter((action) => action.id === "checklist"),
    quickActions[2],
    handoffAction(intent),
    ...COMPOSER_COMMAND_ACTIONS.filter((action) => action.id !== "handoff" && action.id !== "checklist"),
  ]);
}

export function filterComposerMenuActions(query: string, intent: ComposerIntent): ComposerMenuAction[] {
  const actions = composerMenuActions(intent);
  const needle = normalizeComposerActionQuery(query);
  if (!needle) return actions;
  return actions.filter((action) => (
    action.label.toLocaleLowerCase().includes(needle)
    || action.hint.toLocaleLowerCase().includes(needle)
    || action.keywords.some((keyword) => keyword.toLocaleLowerCase().includes(needle))
  ));
}
