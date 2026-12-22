import { Drawer, type DrawerProps } from "./Drawer";

export function Sheet({ dismissible = true, ...props }: Omit<DrawerProps, "side">) {
  return <Drawer {...props} dismissible={dismissible} side="bottom" />;
}
