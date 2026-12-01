import type { ReactNode } from "react";
import { CheckCircle2, Gavel, LockKeyhole, MessageCircle, TriangleAlert } from "lucide-react";
import { Glass } from "glisse";
import "../ui/glisseCompat";
import "./MobileCommandDeck.css";

export type MobileCommandKind = "unlock" | "decide" | "review" | "blocked" | "reply";

export interface MobileCommandDeckAction {
  kind: MobileCommandKind;
  label: string;
  hint?: string;
  onPress: () => void;
}

function actionIcon(kind: MobileCommandKind): ReactNode {
  const props = { size: 18, strokeWidth: 2.1, "aria-hidden": true } as const;
  if (kind === "unlock") return <LockKeyhole {...props} />;
  if (kind === "decide") return <Gavel {...props} />;
  if (kind === "review") return <CheckCircle2 {...props} />;
  if (kind === "blocked") return <TriangleAlert {...props} />;
  return <MessageCircle {...props} />;
}

export function MobileCommandDeck({ action }: { action: MobileCommandDeckAction | null }) {
  if (!action) return null;
  return <div className="wb-mobile-command-deck" data-action={action.kind}>
    <Glass variant="regular" className="wb-mobile-command-deck__glass" aria-hidden />
    <button type="button" className="wb-mobile-command-deck__button" onClick={action.onPress}
      aria-label={action.hint ? `${action.label}，${action.hint}` : action.label}>
      <span className="wb-mobile-command-deck__icon">{actionIcon(action.kind)}</span>
      <span className="wb-mobile-command-deck__copy">
        <strong>{action.label}</strong>
        {action.hint && <small>{action.hint}</small>}
      </span>
    </button>
  </div>;
}
