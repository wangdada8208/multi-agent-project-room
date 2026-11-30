import { AlertCircle, ArrowRight, ClipboardCheck, Hand } from "lucide-react";
import { Link } from "react-router-dom";
import type { AttentionItemVm } from "../../lib/domain/attentionQueue";

const itemIcons = {
  approval: Hand,
  blocked: AlertCircle,
  needsReview: ClipboardCheck,
} as const;

export function AttentionStrip({ items }: { items: readonly AttentionItemVm[] }) {
  if (items.length === 0) return null;
  const visible = items.slice(0, 5);
  const hiddenCount = items.length - visible.length;

  return (
    <section className="wb-attention" aria-label="等你处理">
      <div className="wb-attention__head">
        <strong>等你处理</strong>
        <span>{items.length} 件</span>
      </div>
      <ul className="wb-attention__list">
        {visible.map((item) => {
          const Icon = itemIcons[item.kind];
          return (
            <li className={`wb-attention__item wb-attention__item--${item.kind}`} key={item.id}>
              <span className="wb-attention__mark" aria-hidden="true">
                <Icon size={16} strokeWidth={1.9} />
              </span>
              <div className="wb-attention__text">
                <p>{item.title}</p>
                {item.detail && <small>{item.detail}</small>}
              </div>
              <Link className="ui-button ui-button--secondary ui-button--sm wb-attention__action" to={item.href}>
                {item.primaryLabel}
                <ArrowRight size={14} strokeWidth={1.9} aria-hidden="true" />
              </Link>
            </li>
          );
        })}
      </ul>
      {hiddenCount > 0 && <div className="wb-attention__more">还有 {hiddenCount} 件</div>}
    </section>
  );
}
