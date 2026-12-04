import type { ReactNode } from "react";
import { AppShell } from "../layout/AppShell";
import { WorkspaceMotion } from "../motion";
import "./RoomShell.css";

export function RoomShell({ roomId, pendingCount, header, banner, search, messages, status, composer, inspector, mobileDeck, searchOpen, mobileEditing }: {
  roomId: string;
  pendingCount: number;
  header: ReactNode;
  banner?: ReactNode;
  search?: ReactNode;
  messages: ReactNode;
  status?: ReactNode;
  composer: ReactNode;
  inspector?: ReactNode;
  mobileDeck?: ReactNode;
  searchOpen?: boolean;
  mobileEditing?: boolean;
}) {
  return <AppShell roomId={roomId} pending={pendingCount}>
    <WorkspaceMotion>
    <div className="wb-room">
      {header}
      <div className="wb-room-body">
        <section className={`wb-chat${searchOpen ? " wb-chat--searching" : ""}${mobileEditing ? " wb-chat--editing" : ""}`} aria-label="对话">
          {banner}
          {search}
          {messages}
          <div className="wb-room-dock">
            {status}
            {composer}
          </div>
        </section>
        {inspector}
      </div>
      {mobileDeck}
    </div>
    </WorkspaceMotion>
  </AppShell>;
}
