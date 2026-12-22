import { Popover as BasePopover } from "@base-ui/react/popover";
import type { ComponentProps, ReactElement, ReactNode } from "react";
import "./base.css";

type BasePopoverPopupProps = ComponentProps<typeof BasePopover.Popup>;
type BasePopoverPositionerProps = ComponentProps<typeof BasePopover.Positioner>;
type BasePopoverRootProps = ComponentProps<typeof BasePopover.Root>;

export function isImeComposingEvent(event: Event | undefined): boolean {
  if (!event) return false;
  const candidate = event as { isComposing?: boolean; keyCode?: number };
  return Boolean(candidate.isComposing) || candidate.keyCode === 229;
}

export interface PopoverProps {
  trigger: ReactElement;
  children: ReactNode;
  title?: string;
  open?: boolean;
  defaultOpen?: boolean;
  onOpenChange?: BasePopoverRootProps["onOpenChange"];
  modal?: BasePopoverRootProps["modal"];
  side?: BasePopoverPositionerProps["side"];
  align?: BasePopoverPositionerProps["align"];
  sideOffset?: number;
  collisionPadding?: BasePopoverPositionerProps["collisionPadding"];
  positionerClassName?: string;
  className?: string;
  popupId?: string;
  role?: BasePopoverPopupProps["role"];
  ariaLabel?: string;
  initialFocus?: BasePopoverPopupProps["initialFocus"];
  finalFocus?: BasePopoverPopupProps["finalFocus"];
}

export function Popover({
  trigger,
  children,
  title,
  open,
  defaultOpen,
  onOpenChange,
  modal,
  side = "bottom",
  align = "start",
  sideOffset = 6,
  collisionPadding = 12,
  positionerClassName = "",
  className = "",
  popupId,
  role,
  ariaLabel,
  initialFocus,
  finalFocus,
}: PopoverProps) {
  const handleOpenChange: NonNullable<BasePopoverRootProps["onOpenChange"]> = (nextOpen, details) => {
    if (!nextOpen && details.reason === "escape-key" && isImeComposingEvent(details.event)) {
      details.cancel();
      return;
    }
    onOpenChange?.(nextOpen, details);
  };

  return (
    <BasePopover.Root open={open} defaultOpen={defaultOpen} onOpenChange={handleOpenChange} modal={modal}>
      <BasePopover.Trigger render={trigger} />
      <BasePopover.Portal>
        <BasePopover.Positioner
          side={side}
          align={align}
          sideOffset={sideOffset}
          collisionPadding={collisionPadding}
          className={`pd-popover-positioner ${positionerClassName}`.trim()}
        >
          <BasePopover.Popup
            id={popupId}
            role={role}
            aria-label={ariaLabel}
            initialFocus={initialFocus}
            finalFocus={finalFocus}
            className={`pd-popover-popup ${className}`.trim()}
          >
            {title ? <BasePopover.Title className="pd-popover__title">{title}</BasePopover.Title> : null}
            {children}
          </BasePopover.Popup>
        </BasePopover.Positioner>
      </BasePopover.Portal>
    </BasePopover.Root>
  );
}
