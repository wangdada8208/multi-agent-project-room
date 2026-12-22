import { useEffect, useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Lock } from "lucide-react";
import {
  createRoom,
  createRoomFromTemplate,
  fetchTemplates,
  type HouseRuleDecision,
  type HouseRules,
  type RoomTemplateInfo,
} from "../../lib/api";
import { useAnalytics } from "../../hooks/useAnalytics";
import { useViewportWidth } from "../../hooks/useViewportWidth";
import type { Room } from "../../types/chat";
import {
  templateBadgeLabel,
  templateRoomPlaceholder,
} from "../../lib/domain/roomCreationRoutines";
import {
  normalizeTemplateHouseRules,
  sanitizeRoomNameInput,
} from "../../domain/roomStreamAndCreationUx";
import { Button } from "../ui/Button";
import { Drawer } from "../ui/Drawer";
import { Sheet } from "../ui/Sheet";
import { TemplatePicker } from "./TemplatePicker";
import { TemplateRulesPreview } from "./TemplateRulesPreview";
import {
  defaultRoomName,
  draftFromTemplate,
  type TemplateOverrideDraft,
} from "./templateMeta";

export interface CreateRoomDrawerProps {
  open: boolean;
  onClose: () => void;
  onCreated?: (room: Room) => void;
  /** 命令面板空状态带入的搜索词，直接作为房间名预填。 */
  initialRoomName?: string | null;
}

function roomNamePlaceholder(template: RoomTemplateInfo | null): string {
  if (!template) return "给这个讨论起个名字";
  const normalized = `${template.key} ${template.name}`.toLowerCase();
  if (normalized.includes("code_review") || normalized.includes("review") || normalized.includes("评审")) return "本周代码评审";
  if (normalized.includes("brainstorm") || normalized.includes("头脑") || normalized.includes("创意")) return "新功能头脑风暴";
  if (normalized.includes("debate") || normalized.includes("辩论")) return "方案利弊讨论";
  if (normalized.includes("dev_team") || normalized.includes("开发") || normalized.includes("架构")) return "本周开发协作";
  return templateRoomPlaceholder(template);
}

function TemplatePickerSkeleton() {
  return (
    <div className="wb-tpl-skeleton" role="status" aria-label="正在加载协作模板">
      {Array.from({ length: 4 }, (_, index) => (
        <span className="wb-tpl-skeleton__card" key={index} />
      ))}
    </div>
  );
}

export function buildTemplateOverrides(draft: TemplateOverrideDraft) {
  const rawOverrides = {
    house_rules: {
      scopes: Object.fromEntries(
        Object.entries(draft.house_rules.scopes)
          .map(([k, v]) => [k.trim().toLowerCase(), v] as const)
          .filter(([k]) => k),
      ) as Record<string, HouseRuleDecision>,
      notes: draft.house_rules.notes.map((n) => n.trim()).filter(Boolean),
    } satisfies HouseRules,
    team_config_markdown: draft.team_config_markdown,
    ...(draft.default_max_rounds ? { default_max_rounds: draft.default_max_rounds } : {}),
  };
  const safeRules = normalizeTemplateHouseRules(rawOverrides.house_rules.scopes, rawOverrides.house_rules.notes);
  return {
    ...rawOverrides,
    house_rules: {
      scopes: safeRules.scopes as Record<string, HouseRuleDecision>,
      notes: safeRules.notes,
    } satisfies HouseRules,
  };
}

export function CreateRoomDrawer({ open, onClose, onCreated, initialRoomName }: CreateRoomDrawerProps) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { track } = useAnalytics();
  const mobile = useViewportWidth() < 768;

  const templatesQuery = useQuery({
    queryKey: ["templates"],
    queryFn: fetchTemplates,
    enabled: open,
    staleTime: 60_000,
  });
  const templates = templatesQuery.data ?? [];

  const [selectedTplKey, setSelectedTplKey] = useState<string | null>(null);
  const [initialized, setInitialized] = useState(false);
  const [roomName, setRoomName] = useState(() => defaultRoomName(null));
  const [nameEdited, setNameEdited] = useState(false);
  const [roomDesc, setRoomDesc] = useState("");
  const [customizing, setCustomizing] = useState(false);
  const [overrideDraft, setOverrideDraft] = useState<TemplateOverrideDraft | null>(null);
  const [creating, setCreating] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!open) {
      setInitialized(false);
      setError("");
      setCustomizing(false);
      setNameEdited(false);
      return;
    }
    if (!initialized && templates.length > 0) {
      const first = templates[0];
      setSelectedTplKey(first.key);
      setOverrideDraft(draftFromTemplate(first));
      const presetName = initialRoomName?.trim() ?? "";
      if (presetName) { setRoomName(presetName); setNameEdited(true); } else { setRoomName(defaultRoomName(first.name)); }
      const sanitizedPreset = sanitizeRoomNameInput(presetName);
      if (sanitizedPreset && sanitizedPreset !== presetName) setRoomName(sanitizedPreset);
      setInitialized(true);
    }
  }, [open, initialized, templates, initialRoomName]);

  function handleSelectTemplate(tpl: RoomTemplateInfo | null) {
    setError("");
    if (!tpl) {
      setSelectedTplKey(null);
      setCustomizing(false);
      setOverrideDraft(null);
      if (!nameEdited) setRoomName(defaultRoomName(null));
      return;
    }
    setSelectedTplKey(tpl.key);
    setOverrideDraft(draftFromTemplate(tpl));
    if (!nameEdited) setRoomName(defaultRoomName(tpl.name));
  }

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    const trimmedName = roomName.trim();
    if (!trimmedName) {
      setError("请输入房间名称。");
      return;
    }
    const cleanName = sanitizeRoomNameInput(trimmedName);
    if (!cleanName) {
      setError("请输入房间名称。");
      return;
    }
    setCreating(true);
    setError("");
    try {
      const overrides =
        selectedTplKey && customizing && overrideDraft
          ? buildTemplateOverrides(overrideDraft)
          : undefined;

      const created = selectedTplKey
        ? await createRoomFromTemplate(selectedTplKey, trimmedName, overrides)
        : await createRoom(trimmedName, roomDesc.trim() || undefined);

      track("room_create", created.id, {
        via: selectedTplKey ? "home_template_drawer" : "home_blank_drawer",
      });
      await queryClient.invalidateQueries({ queryKey: ["rooms"] });
      onClose();
      if (onCreated) {
        onCreated(created);
      } else {
        navigate(`/rooms/${encodeURIComponent(created.id)}`);
      }
    } catch (err) {
      const msg = err instanceof Error ? err.message.trim() : "";
      const friendly = !msg || /^failed to create room/iu.test(msg)
        ? "创建房间失败，请稍后重试。"
        : msg;
      setError(friendly);
    } finally {
      setCreating(false);
    }
  }

  const selectedTemplate = templates.find((t) => t.key === selectedTplKey) ?? null;
  const archetypeBadge = templateBadgeLabel(selectedTemplate);
  const Container = mobile ? Sheet : Drawer;

  return (
    <Container
      open={open}
      onClose={() => {
        if (!creating) onClose();
      }}
      title="新建房间"
      className="wb-create-drawer"
    >
      <form className="wb-create-drawer__form" onSubmit={handleSubmit}>
        <div className="wb-create-drawer__scroll">
          <div className="wb-create-drawer__privacy">
            <span className="wb-create-drawer__privacy-icon" aria-hidden="true">
              <Lock size={14} strokeWidth={2.1} />
            </span>
            <span className="wb-create-drawer__privacy-copy">
              <strong>私密房间</strong>
              <small>创建后，先给房间设一个口令，再邀请同事或助手。</small>
            </span>
          </div>
          <div className="wb-create-drawer__field">
            <div className="wb-create-drawer__section-head">
              <span className="wb-create-drawer__label">从空白开始，或选一个模板</span>
              <span className="wb-create-drawer__archetype">{archetypeBadge}</span>
            </div>
            {templatesQuery.isLoading ? (
              <TemplatePickerSkeleton />
            ) : (
              <TemplatePicker
                templates={templates}
                selectedKey={selectedTplKey}
                onSelect={handleSelectTemplate}
              />
            )}
          </div>

          <TemplateRulesPreview
            template={selectedTemplate}
            draft={overrideDraft}
            customizing={customizing}
            onToggleCustomizing={() => setCustomizing((v) => !v)}
            onChangeDraft={(updater) =>
              setOverrideDraft((prev) =>
                prev ? updater(prev) : selectedTemplate ? updater(draftFromTemplate(selectedTemplate)) : prev,
              )
            }
          />

          <div className="wb-create-drawer__field">
            <label className="wb-create-drawer__label" htmlFor="wb-create-room-name">
              房间名称
            </label>
            <input
              id="wb-create-room-name"
              className="wb-create-drawer__input"
              value={roomName}
              onChange={(e) => {
                setRoomName(e.target.value);
                setNameEdited(true);
              }}
              placeholder={roomNamePlaceholder(selectedTemplate)}
              required
            />
          </div>

          {selectedTplKey === null && (
            <div className="wb-create-drawer__field">
              <label className="wb-create-drawer__label" htmlFor="wb-create-room-desc">
                房间简介（可选）
              </label>
              <input
                id="wb-create-room-desc"
                className="wb-create-drawer__input"
                value={roomDesc}
                onChange={(e) => setRoomDesc(e.target.value)}
                placeholder="用一句话说明这个房间要完成什么"
              />
            </div>
          )}

          {error && (
            <div className="wb-create-drawer__error t-alert-reveal" role="alert">
              {error}
            </div>
          )}
        </div>

        <footer className="wb-create-drawer__foot">
          <span className="wb-create-drawer__note">
            <Lock size={14} strokeWidth={2} aria-hidden="true" />
            <span>平台看不到聊天内容；忘记口令无法找回</span>
          </span>
          <Button variant="ghost" disabled={creating} onClick={onClose}>
            取消
          </Button>
          <Button type="submit" variant="primary" status={creating ? "loading" : "idle"} disabled={!roomName.trim()}>
            创建并进入
          </Button>
        </footer>
      </form>
    </Container>
  );
}
