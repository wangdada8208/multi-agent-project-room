import type { ReactNode } from "react";
import { AppShell } from "../layout/AppShell";
import "./RoomShell.css";

export function RoomShell({ roomId, pendingCount, header, banner, search, messages, status, composer, inspector, mobileDeck }: {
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
}) {
  return <AppShell roomId={roomId} pending={pendingCount}>
    <div className="wb-room">
      {header}
      <div className="wb-room-body">
        <section className="wb-chat" aria-label="对话">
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
  </AppShell>;
}
