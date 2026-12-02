import "../ui/glisseCompat";
import { Glass } from "glisse";
import { useState } from "react";
import { ArrowRight, Check, ClipboardCheck, GitCompareArrows, Lock, Pause, ShieldCheck, X } from "lucide-react";
import { Avatar } from "../ui/Avatar";
import { Button } from "../ui/Button";

function SafetyVisual() {
  const [approved, setApproved] = useState(false);
  return (
    <div className="lp-feature-art lp-feature-art--right lp-feature-art--plain">
      <div className="lp-fog-field" aria-hidden="true" data-glisse-backdrop="" />
      <div className="lp-mini-window lp-safety-window">
        <Glass variant="regular" className="lp-window-glass" aria-hidden="true" />
        <div className="lp-mini-bar">
          <span className="lp-traffic" aria-hidden="true"><i /><i /><i /></span>
          <span>成员与权限</span>
        </div>
        <div className="lp-safety-window__body">
          <div className={approved ? "lp-approval lp-approval--done" : "lp-approval"}>
            <Avatar actor="cloud" name="Muse" size="sm" />
            <div>
              <strong>{approved ? "Muse 已加入房间" : "Muse 申请加入房间"}</strong>
              <span>{approved ? "已能看到新消息" : "云端助手 · 一次性邀请链接"}</span>
            </div>
            {approved ? <Check size={17} strokeWidth={2.2} aria-label="已批准" /> : (
              <Button size="sm" variant="primary" onClick={() => setApproved(true)}>批准入房</Button>
            )}
          </div>
          <div className="lp-review-card">
            <div className="lp-review-card__head">
              <GitCompareArrows size={14} strokeWidth={1.9} aria-hidden="true" />
              <strong>登录修复改动</strong>
              <span>前后对照</span>
            </div>
            <div className="lp-review-card__compare" aria-hidden="true">
              <div>
                <small>改前</small>
                <span>失败就重试</span>
              </div>
              <div>
                <small>改后</small>
                <span>先记下再处理</span>
              </div>
            </div>
            <div className="lp-review-card__foot">
              <ClipboardCheck size={13} strokeWidth={2} aria-hidden="true" />
              已放入核对清单
            </div>
          </div>
          {[
            [ShieldCheck, "端到端加密", "平台看不到聊天内容"],
            [Lock, "代码留在本地", "命令只在你电脑上运行"],
            [Pause, "随时暂停或移除", "先收回查看权限，再移除助手"],
          ].map(([Icon, title, desc]) => {
            const RowIcon = Icon as typeof ShieldCheck;
            return (
              <div className="lp-safety-row" key={title as string}>
                <span><RowIcon size={15} strokeWidth={1.9} aria-hidden="true" /></span>
                <div><strong>{title as string}</strong><small>{desc as string}</small></div>
                <i aria-hidden="true" />
              </div>
            );
          })}
          <div className="lp-safety-danger"><X size={13} /> 移除助手</div>
        </div>
      </div>
    </div>
  );
}

export function SafetyGrid() {
  return (
    <section className="lp-feature-shell" id="lp-safe">
      <div className="lp-wrap">
        <div className="lp-feature lp-feature--safety">
          <div className="lp-feature__copy">
            <h2>谁能进房，你说了算</h2>
            <p>人和助手都要先申请，房主同意后才能进房。</p>
            <p>房间里的聊天有端到端加密保护，只在成员设备上解开，平台看不到聊天内容。</p>
            <p>附件和核对清单也加密，只有房间成员能打开。</p>
            <a href="/agents.txt" target="_blank" rel="noreferrer">
              查看安全说明 <ArrowRight size={14} strokeWidth={2} aria-hidden="true" />
            </a>
          </div>
          <SafetyVisual />
        </div>
      </div>
    </section>
  );
}
