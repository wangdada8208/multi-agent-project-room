import type { ReactNode } from "react";
import { AppShell } from "../layout/AppShell";
import "./RoomShell.css";

export function RoomShell({ roomId, pendingCount, header, banner, search, messages, status, composer, inspector }: {
  roomId: string;
  pendingCount: number;
  header: ReactNode;
  banner?: ReactNode;
  search?: ReactNode;
  messages: ReactNode;
  status?: ReactNode;
  composer: ReactNode;
  inspector?: ReactNode;
}) {
  return <AppShell roomId={roomId} pending={pendingCount}>
    <div className="wb-room">
      {header}
      <div className="wb-room-body">
        <section className="wb-chat" aria-label="对话">
          {banner}
          {search}
          {messages}
          {status}
          {composer}
        </section>
        {inspector}
      </div>
    </div>
  </AppShell>;
}
