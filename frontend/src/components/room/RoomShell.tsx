import { useLayoutEffect, useRef, type ReactNode } from "react";
import { AppShell } from "../layout/AppShell";
import { clampComposerClearancePx } from "../../domain/roomStreamAndCreationUx";
import "./RoomShell.css";
import "./RoomPaper.css";

export function RoomShell({ roomId, pendingCount, shellReady, header, checklist, search, messages, status, composer, inspector, mobileDeck, searchOpen }: {
  roomId: string;
  pendingCount: number;
  /** 房间可用（可发送）后为 true：外壳房间列表延后到此之后的首次操作再请求。 */
  shellReady?: boolean;
  header: ReactNode;
  checklist?: { id: string; open: boolean; drawer: boolean; content: ReactNode; close: () => void };
  search?: ReactNode;
  messages: ReactNode;
  status?: ReactNode;
  composer?: ReactNode;
  inspector?: ReactNode;
  mobileDeck?: ReactNode;
  searchOpen?: boolean;
}) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const chatRef = useRef<HTMLElement>(null);
  const dockRef = useRef<HTMLDivElement>(null);
  const drawerOpen = checklist?.drawer && checklist.open;
  useLayoutEffect(() => {
    const chat = chatRef.current;
    const dock = dockRef.current;
    if (!chat || !dock) return;
    const measure = () => {
      const height = Math.ceil(dock.getBoundingClientRect().height);
      if (height > 0) chat.style.setProperty("--wb-composer-clearance", `${height + 8}px`);
      chat.dataset.composerClearance = String(clampComposerClearancePx(height));
    };
    measure();
    if (typeof ResizeObserver === "undefined") {
      window.addEventListener("resize", measure);
      return () => window.removeEventListener("resize", measure);
    }
    const observer = new ResizeObserver(measure);
    observer.observe(dock);
    window.addEventListener("resize", measure);
    return () => {
      observer.disconnect();
      window.removeEventListener("resize", measure);
    };
  }, []);
  useLayoutEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    let frame = 0;
    if (drawerOpen) {
      if (!dialog.open) dialog.showModal();
      frame = window.requestAnimationFrame(() => {
        dialog.querySelector<HTMLElement>('[aria-label="关闭清单"]')?.focus({ preventScroll: true });
      });
    } else if (dialog.open) {
      dialog.close();
    }
    return () => window.cancelAnimationFrame(frame);
  }, [drawerOpen]);

  return <AppShell roomId={roomId} pending={pendingCount} summaryReady={shellReady ?? false}>
    <div className="wb-room wb-paper-room" data-glisse-backdrop="">
      <div className="wb-room-body">
        <section ref={chatRef} className={`wb-chat${searchOpen ? " wb-chat--searching" : ""}`} aria-label="对话">
          {header}
          {search}
          {messages}
          <div ref={dockRef} className="wb-room-dock">
            {status}
            {mobileDeck}
            {composer}
          </div>
        </section>
        {inspector}
        {checklist && (checklist.drawer
          ? <dialog ref={dialogRef} id={checklist.id} className="wb-checklist-drawer" aria-label="核对清单"
              onCancel={(event) => { event.preventDefault(); checklist.close(); }}>
              {checklist.content}
            </dialog>
          : <aside id={checklist.id} className="wb-checklist-pane" data-open={checklist.open} inert={!checklist.open} aria-label="核对清单">
              {checklist.content}
            </aside>)}
      </div>
    </div>
  </AppShell>;
}
