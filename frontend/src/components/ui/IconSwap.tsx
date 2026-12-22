import type { ReactNode } from "react";
import "./IconSwap.css";

export function IconSwap({
  swapped,
  first,
  second,
}: {
  swapped: boolean;
  first: ReactNode;
  second: ReactNode;
}) {
  return (
    <span className="ui-icon-swap" data-swapped={swapped ? "true" : "false"} aria-hidden="true">
      <span className="ui-icon-swap__item ui-icon-swap__item--first">{first}</span>
      <span className="ui-icon-swap__item ui-icon-swap__item--second">{second}</span>
    </span>
  );
}
