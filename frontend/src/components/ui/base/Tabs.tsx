import { Tabs as BaseTabs } from "@base-ui/react/tabs";
import type { ComponentProps, ReactNode } from "react";
import "./base.css";

type RootProps = ComponentProps<typeof BaseTabs.Root>;
type ListProps = ComponentProps<typeof BaseTabs.List>;
type TabProps = ComponentProps<typeof BaseTabs.Tab>;
type PanelProps = ComponentProps<typeof BaseTabs.Panel>;

export function PdTabsRoot({ className = "", ...props }: RootProps) {
  return <BaseTabs.Root className={`pd-tabs ${className}`} {...props} />;
}

export function PdTabsList({ className = "", children, ...props }: ListProps) {
  return (
    <BaseTabs.List className={`pd-tabs__list ${className}`} {...props}>
      {children}
      <BaseTabs.Indicator className="pd-tabs__indicator" />
    </BaseTabs.List>
  );
}

export function PdTabsTab({ className = "", children, ...props }: TabProps) {
  return (
    <BaseTabs.Tab className={`pd-tabs__tab ${className}`} {...props}>
      {children as ReactNode}
    </BaseTabs.Tab>
  );
}

export function PdTabsPanel({ className = "", ...props }: PanelProps) {
  return <BaseTabs.Panel className={`pd-tabs__panel ${className}`} {...props} />;
}

export const Tabs = {
  Root: PdTabsRoot,
  List: PdTabsList,
  Tab: PdTabsTab,
  Panel: PdTabsPanel,
};
