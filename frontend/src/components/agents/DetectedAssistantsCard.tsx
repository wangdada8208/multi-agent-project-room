import { ArrowRight, Laptop } from "lucide-react";
import type { DetectedAssistant } from "../../lib/detectedAssistants";
import { NamedBrandIcon } from "../ui/BrandIcon";
import { Button } from "../ui/Button";
import { AgentGlassBackdrop } from "./GlassBackdrop";
import { Tag } from "../ui/Tag";

export function DetectedAssistantsCard({
  items,
  roomSelected,
  joiningKey,
  seatedKeys,
  helperPaired = true,
  onJoin,
}: {
  items: readonly DetectedAssistant[];
  roomSelected: boolean;
  joiningKey?: string | null;
  seatedKeys?: ReadonlySet<string>;
  helperPaired?: boolean;
  onJoin: (key: string) => void;
}) {
  if (items.length === 0) return null;

  return (
    <section className="wb-discovered" aria-labelledby="wb-discovered-title">
      <AgentGlassBackdrop />
      <div className="wb-discovered__head">
        <span className="wb-discovered__icon" aria-hidden="true"><Laptop size={18} strokeWidth={1.9} /></span>
        <div>
          <h2 id="wb-discovered-title">已在这台电脑发现以下助手</h2>
          <p>{roomSelected
            ? helperPaired ? "选一个加入当前房间，不用手填命令。" : "先完成电脑配对，之后就能一键加入。"
            : "先选择房间，就能一键加入。"}</p>
        </div>
      </div>
      <div className="wb-discovered__list">
        {items.map((item) => {
          const seated = seatedKeys?.has(item.key) ?? false;
          const joining = joiningKey === item.key;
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
                  {joining ? "正在加入…" : helperPaired
                    ? <>加入房间 <ArrowRight size={14} strokeWidth={2} aria-hidden="true" /></>
                    : "先完成配对"}
                </Button>
              )}
            </article>
          );
        })}
      </div>
    </section>
  );
}
