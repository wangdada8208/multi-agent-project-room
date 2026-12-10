// Wave 121C 文案常量表：锁定诚实标注与权限收据三栏关键句，与 133D 同源文案对齐（规格 §4.5）。
// 本波所有新面文案必须从这里引用，修改此处必须同步双测关键句断言。

export const PRACTICE_DEMO_DISCLAIMER = "这是演示，替身助手不会真的干活，连上真助手后就由它接手。";
export const PRACTICE_CTA = "把真的助手接进来";
export const PRACTICE_HEADING = "先试 30 秒，不用装任何东西";
export const PRACTICE_DONE = "已完成一次对话";

export const LOCAL_ONLY_PIN_LABEL = "钉在房顶（只对我）";
export const LOCAL_ONLY_HINT = "只保存在这台设备上，别人看不到。";
export const UNREAD_LOCAL_RULE = "标为未读只影响这台设备";

export const PERMISSION_RECEIPT_DO_TITLE = "会做什么";
export const PERMISSION_RECEIPT_DO = "在本机运行，只连你批准的房间。";
export const PERMISSION_RECEIPT_NEVER_TITLE = "永远不会做";
export const PERMISSION_RECEIPT_NEVER = "不上传本机文件到云端，不读浏览器密码。";
export const PERMISSION_RECEIPT_STOP_TITLE = "随时停";
export const PERMISSION_RECEIPT_STOP = "随时可以暂停，也可以在设置里撤销这台电脑的接入。";

export const ROLE_BADGE_VIEW = "只看";
export const ROLE_BADGE_REPLY = "能回复";
export const ROLE_BADGE_ACT = "能动手（动手前问我）";

export const RECOVERY_SAVED_LABEL = "我已保存";
export const RECOVERY_TRY_LABEL = "试一次";
export const RECOVERY_FAMILY_LABEL = "告诉家人";
export const RECOVERY_BADGE_PENDING = "就差一步";
export const RECOVERY_BADGE_PASSED_PREFIX = "演练通过 · ";

export const PEER_LOCKED_TEXT = "先解锁这把房间锁";

export const ROUTINES_ENABLED = false;
export const ROUTINE_PRESETS = [
  { id: "morning-brief", name: "每日晨间摘要", desc: "每天早上把昨天的进展汇成一页，先给你看再决定要不要继续。" },
  { id: "stalled-nudge", name: "停滞清单提醒", desc: "助手停下来超过一会儿时，提醒你去看一眼，不替你做决定。" },
  { id: "friday-review", name: "周五复盘", desc: "周五下午把这周的成果和待办整理成一份清单。" },
  { id: "keyword-watch", name: "新消息关键词触发", desc: "房间出现你关心的词时，提醒你去看那条消息。" },
] as const;

export function recoveryPassedBadge(atMs: number): string {
  const date = new Date(atMs);
  const month = date.getMonth() + 1;
  const day = date.getDate();
  return `${RECOVERY_BADGE_PASSED_PREFIX}${month} 月 ${day} 日`;
}
