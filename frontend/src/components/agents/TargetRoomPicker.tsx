import { useState } from "react";
import { ChevronDown, Folder, Plus } from "lucide-react";
import type { useTargetRoom } from "../../hooks/agents/useTargetRoom";
import { buildRoomPickerSummary } from "../../lib/domain/panelShellAndCloudConnect";
import { formatConnectionError } from "../../lib/localHelper";
import { Button } from "../ui/Button";

type Target = ReturnType<typeof useTargetRoom>;

export function TargetRoomPicker({ target }: { target: Target }) {
  const pickerSummary = buildRoomPickerSummary(target.rooms.length, target.roomId, target.roomsLoaded);
  return <label className="wb-target">
    <Folder size={16} aria-hidden="true" />
    <span className="wb-target__label">接入到</span>
    <span className="wb-target__select-wrap">
      <select className="input" aria-label="目标房间" title={pickerSummary.hint} value={target.roomId}
        disabled={!pickerSummary.canSelect} onChange={(event) => target.selectRoom(event.target.value)}>
        {!target.roomId && <option value="" disabled>
          {pickerSummary.placeholder}
        </option>}
        {target.rooms.map((room) => <option value={room.id} key={room.id}>{room.name}</option>)}
      </select>
      <ChevronDown size={14} className="wb-target__chevron" aria-hidden="true" />
    </span>
  </label>;
}

export function CreateTargetRoom({ target }: { target: Target }) {
  const [name, setName] = useState("");
  if (target.error) return <p role="alert" className="wb-error">暂时无法读取房间，请刷新重试。</p>;
  if (target.rooms.length || !target.roomsLoaded) return null;

  return <form id="agent-create-room" className="wb-create-room" onSubmit={(event) => {
    event.preventDefault();
    if (name.trim() && !target.create.isPending) target.create.mutate(name.trim(), { onSuccess: () => setName("") });
  }}>
    <strong>先创建一个房间</strong>
    <p>创建后即可邀请助手加入。</p>
    <div>
      <input className="input" value={name} aria-label="房间名称" placeholder="例如：产品迭代协作间" onChange={(event) => setName(event.target.value)} />
      <Button type="submit" loading={target.create.isPending} disabled={!name.trim()}><Plus size={15} />先创建一个房间</Button>
    </div>
    {target.create.error && <p className="wb-error" role="alert">{formatConnectionError(target.create.error, "server", "创建房间失败，请重试。")}</p>}
  </form>;
}
