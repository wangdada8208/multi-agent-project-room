import { ShieldCheck } from "lucide-react";
const PERMISSION_RECEIPT_DO_TITLE = "会做什么";
const PERMISSION_RECEIPT_DO = "在本机运行，只连你批准的房间。";
const PERMISSION_RECEIPT_NEVER_TITLE = "永远不会做";
const PERMISSION_RECEIPT_NEVER = "不上传本机文件到云端，不读浏览器密码。";
const PERMISSION_RECEIPT_STOP_TITLE = "随时停";
const PERMISSION_RECEIPT_STOP = "随时可以暂停，也可以在设置里撤销这台电脑的接入。";
const ROLE_BADGE_VIEW = "只看";
const ROLE_BADGE_REPLY = "能回复";
const ROLE_BADGE_ACT = "能动手（动手前问我）";
import "./PermissionReceipt.css";

/**
 * 权限收据卡（P0-2 · Tailscale/Granola）：安装前与进房前各展示一次。
 * 三栏文案与 133D 同源（lib/wave121cCopy 常量锁定），每房角色徽章只看/能回复/能动手（动手前问我）。
 */
export function PermissionReceipt({ context = "install" }: { context?: "install" | "room" }) {
  const heading = context === "install" ? "先看清楚，这台电脑会做什么" : "先看清楚，助手在房间里会做什么";
  return (
    <section
      className="wb-permission-receipt pd-card"
      data-receipt-context={context}
      aria-labelledby="permission-receipt-title"
    >
      <header className="wb-permission-receipt__head">
        <ShieldCheck size={18} aria-hidden="true" />
        <h3 id="permission-receipt-title">{heading}</h3>
      </header>
      <div className="wb-permission-receipt__grid">
        <article>
          <h4>{PERMISSION_RECEIPT_DO_TITLE}</h4>
          <p>{PERMISSION_RECEIPT_DO}</p>
        </article>
        <article>
          <h4>{PERMISSION_RECEIPT_NEVER_TITLE}</h4>
          <p>{PERMISSION_RECEIPT_NEVER}</p>
        </article>
        <article>
          <h4>{PERMISSION_RECEIPT_STOP_TITLE}</h4>
          <p>{PERMISSION_RECEIPT_STOP}</p>
        </article>
      </div>
      <p className="wb-permission-receipt__roles" role="group" aria-label="这间房里助手能做到的权限">
        <span>这间房里，助手只能做到：</span>
        <span className="wb-permission-receipt__badge">{ROLE_BADGE_VIEW}</span>
        <span className="wb-permission-receipt__badge">{ROLE_BADGE_REPLY}</span>
        <span className="wb-permission-receipt__badge">{ROLE_BADGE_ACT}</span>
      </p>
    </section>
  );
}
