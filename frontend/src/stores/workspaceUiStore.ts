import { create } from "zustand";

interface WorkspaceUiState {
  createRoomOpen: boolean;
  createRoomInitialName: string | null;
  openCreateRoom: (initialName?: string | null) => void;
  closeCreateRoom: () => void;
}

export const useWorkspaceUiStore = create<WorkspaceUiState>((set) => ({
  createRoomOpen: false,
  createRoomInitialName: null,
  openCreateRoom: (initialName) => {
    const trimmed = typeof initialName === "string" ? initialName.trim() : "";
    set({ createRoomOpen: true, createRoomInitialName: trimmed ? trimmed : null });
  },
  closeCreateRoom: () => set({ createRoomOpen: false, createRoomInitialName: null }),
}));
