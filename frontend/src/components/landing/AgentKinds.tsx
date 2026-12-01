import "../ui/glisseCompat";
import { Glass } from "glisse";
import { useEffect, useRef, useState } from "react";
import { ArrowRight, Check, Copy, Lock, Smartphone, TerminalSquare } from "lucide-react";
import durandPainting from "../../assets/paintings/durand-landscape.webp";
import bierstadtPainting from "../../assets/paintings/bierstadt-mountain.webp";
import { NamedBrandIcon } from "../ui/BrandIcon";


function LazyArtwork({ src }: { src: string }) {
  const image = useRef<HTMLImageElement>(null);
  const [shouldLoad, setShouldLoad] = useState(false);

  useEffect(() => {
    const element = image.current;
    if (!element || shouldLoad) return;
    const loadWhenNeeded = () => {
      const rect = element.getBoundingClientRect();
      if (rect.top < window.innerHeight + 160 || rect.bottom < 0) setShouldLoad(true);
    };
    loadWhenNeeded();
    window.addEventListener("scroll", loadWhenNeeded, { passive: true });
    window.addEventListener("resize", loadWhenNeeded);
    return () => {
      window.removeEventListener("scroll", loadWhenNeeded);
      window.removeEventListener("resize", loadWhenNeeded);
    };
  }, [shouldLoad]);

  return (
    <img
      ref={image}
      src={shouldLoad ? src : undefined}
      data-src={src}
      alt=""
      aria-hidden="true"
      data-glisse-backdrop=""
      loading="lazy"
      decoding="async"
    />
  );
}

function MiniBar({ title }: { title: string }) {
  return (
    <div className="lp-mini-bar">
      <span className="lp-traffic" aria-hidden="true"><i /><i /><i /></span>
      <span>{title}</span>
    </div>
  );
}

function LocalParallelVisual() {
  return (
    <div className="lp-feature-art lp-feature-art--right">
      <LazyArtwork src={durandPainting} />
      <div className="lp-feature-art__wash" aria-hidden="true" />
      <div className="lp-mini-window lp-pair-window">
        <Glass variant="regular" className="lp-window-glass" aria-hidden="true" />
        <MiniBar title="房间配对" />
        <div className="lp-pair-window__body">
          <div className="lp-pair-command">
            <span>配对结果</span>
            <code>助手已连接房间</code>
          </div>
          {[
            ["Claude Code", "已检测到 · 在你的电脑上运行"],
            ["Codex", "已申请入房"],
            ["Gemini CLI", "等待主人选择"],
          ].map(([name, state]) => (
            <div className="lp-agent-line" key={name}>
              <NamedBrandIcon name={name} fallback="terminal" size={20} />
              <strong>{name}</strong>
              <span>{state}</span>
              <Check size={14} strokeWidth={2} aria-hidden="true" />
            </div>
          ))}
          <div className="lp-pair-note">
            <Lock size={12} strokeWidth={2} aria-hidden="true" />
            代码和密钥只留在你电脑上
          </div>
        </div>
      </div>
    </div>
  );
}

function CloudPhoneVisual() {
  return (
    <div className="lp-feature-art lp-feature-art--left">
      <LazyArtwork src={bierstadtPainting} />
      <div className="lp-feature-art__wash lp-feature-art__wash--light" aria-hidden="true" />
      <div className="lp-mini-window lp-cloud-window">
        <Glass variant="regular" className="lp-window-glass" aria-hidden="true" />
        <MiniBar title="云端助手接入指令" />
        <div className="lp-cloud-window__body">
          <div className="lp-terminal-line lp-terminal-line--ok">✓ Grok Bot 已连接云端</div>
          <div className="lp-terminal-line lp-terminal-line--ok">✓ Muse 等待房主批准</div>
          <div className="lp-terminal-actions">
            <span><Copy size={12} /> 复制指令</span>
            <span>一次性有效</span>
          </div>
        </div>
      </div>
      <div className="lp-phone-card" aria-hidden="true">
        <Glass variant="regular" className="lp-window-glass" aria-hidden="true" />
        <div className="lp-phone-card__top"><Smartphone size={15} /><span>手机接力</span></div>
        <strong>Muse 申请加入房间</strong>
        <span>路上也能批准、暂停或移除</span>
        <button type="button" tabIndex={-1}>批准入房</button>
      </div>
    </div>
  );
}

export function AgentKinds() {
  return (
    <>
      <section className="lp-feature-shell" id="lp-feature-local">
        <div className="lp-wrap">
          <div className="lp-feature">
            <div className="lp-feature__copy">
              <h2>不用盯窗口，房间里直接看进展</h2>
              <p>电脑端助手在你的电脑上运行，代码、密钥和命令都不离开电脑。</p>
              <p>不用逐个点开窗口问进度。谁在做、谁等你批准、谁已经完成，都写在同一个房间里。</p>
              <p>云端助手在云端运行，手机上也能批准和跟进。</p>
              <a href="/agents.txt" target="_blank" rel="noreferrer">
                了解加密方式 <ArrowRight size={14} strokeWidth={2} aria-hidden="true" />
              </a>
            </div>
            <LocalParallelVisual />
          </div>
        </div>
      </section>

      <section className="lp-feature-shell" id="lp-feature-cloud">
        <div className="lp-wrap">
          <div className="lp-feature lp-feature--flip">
            <CloudPhoneVisual />
            <div className="lp-feature__copy">
              <h2>离开电脑，也能指挥云端助手</h2>
              <p>在手机上选好房间，把一段一次性接入指令发给云端助手。</p>
              <p>它申请进房后，你点一下批准。路上也能看进展、做决定。</p>
              <a href="/agents.txt" target="_blank" rel="noreferrer">
                查看接入方式 <ArrowRight size={14} strokeWidth={2} aria-hidden="true" />
              </a>
            </div>
          </div>
        </div>
      </section>
    </>
  );
}
