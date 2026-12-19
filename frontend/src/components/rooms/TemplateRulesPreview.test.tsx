// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { RoomTemplateInfo } from "../../lib/api";
import { TemplateRulesPreview } from "./TemplateRulesPreview";

const template: RoomTemplateInfo = {
  id: "tpl-1",
  key: "code_review",
  name: "代码评审",
  description: "两个 Agent 互相审查代码",
  icon: "🔍",
  team_config_markdown: "### 审查者 Reviewer\n- 代码审查、安全检查、性能分析\n",
  house_rules: {
    scopes: {
      "calendar.free_busy": "ask",
      "email.receipt": "ask",
      "task.run": "ask",
      "gmail.send": "cannot",
    },
    notes: ["评审房间默认不对外发信。"],
  },
  default_max_rounds: 2,
};

describe("TemplateRulesPreview human summary", () => {
  let host: HTMLDivElement;
  let root: Root;

  beforeEach(() => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    host = document.createElement("div");
    document.body.appendChild(host);
    root = createRoot(host);
    act(() => {
      root.render(
        <TemplateRulesPreview
          template={template}
          draft={null}
          customizing={false}
          onToggleCustomizing={() => {}}
          onChangeDraft={() => {}}
        />,
      );
    });
  });

  afterEach(() => {
    act(() => root.unmount());
    host.remove();
    vi.unstubAllGlobals();
  });

  it("shows only two or three short human-language summaries by default", () => {
    const items = [...host.querySelectorAll(".wb-preview-summary li")];
    expect(items.length).toBeGreaterThanOrEqual(2);
    expect(items.length).toBeLessThanOrEqual(3);
    const text = items.map((item) => item.textContent).join("\n");
    expect(text).toContain("两个助手互相审查代码");
    expect(text).toContain("查看或使用你的其他账号前，都会先问你");
    expect(text).toContain("不会替你对外发邮件");
    expect(text).not.toContain("Agent");
    expect(text).not.toContain("calendar.free_busy");
    expect(text).not.toContain("gmail.send");
    expect(text).not.toContain("查看日程空闲");
  });

  it("keeps advanced details in plain Chinese without machine permission keys", () => {
    const details = host.querySelector("details.wb-preview-advanced");
    expect(details).not.toBeNull();
    expect(details?.hasAttribute("open")).toBe(false);
    expect(details?.textContent).toContain("查看日程空闲");
    expect(details?.textContent).not.toContain("calendar.free_busy");
    expect(details?.textContent).not.toContain("gmail.send");
    expect(details?.textContent).not.toContain("scope");
    expect(details?.textContent).not.toContain("Agent");

    const rule = details?.querySelector(".wb-preview-rule__scope");
    expect(rule?.querySelector(".wb-preview-rule__label")?.textContent).toBe("查看日程空闲");
    expect(rule?.querySelector("code")).toBeNull();
  });

  it("renders scannable plain-language rule chips for archetype, rounds, ask, and cannot counts", () => {
    const chips = [...host.querySelectorAll(".wb-preview-chip")].map((el) => el.textContent);
    expect(chips).toContain("代码把关");
    expect(chips).toContain("最多 2 轮");
    expect(chips).toContain("3 项需先问你");
    expect(chips).toContain("1 项禁止自动执行");
  });

  it("renders a calm blank-room preview when no template is selected", () => {
    act(() => {
      root.render(
        <TemplateRulesPreview
          template={null}
          draft={null}
          customizing={false}
          onToggleCustomizing={() => {}}
          onChangeDraft={() => {}}
        />,
      );
    });
    expect(host.textContent).toContain("空白房间");
    expect(host.textContent).toContain("不预置分工和规则");
    expect(host.querySelector(".wb-preview-chips")).toBeNull();
  });

  it("allows adding and removing a custom rule suggestion when customizing is open", () => {
    const onChangeDraft = vi.fn();
    act(() => {
      root.render(
        <TemplateRulesPreview
          template={template}
          draft={null}
          customizing
          onToggleCustomizing={() => {}}
          onChangeDraft={onChangeDraft}
        />,
      );
    });
    const addBtn = [...host.querySelectorAll("button")].find((b) => b.textContent?.includes("添加权限建议"))!;
    act(() => addBtn.click());
    expect(onChangeDraft).toHaveBeenCalledTimes(1);
    const updater = onChangeDraft.mock.calls[0][0];
    const next = updater({
      house_rules: { scopes: { "calendar.free_busy": "ask" }, notes: [] },
      team_config_markdown: "",
      default_max_rounds: 2,
    });
    expect(next.house_rules.scopes["custom.rule_1"]).toBe("ask");

    const delBtn = host.querySelector<HTMLButtonElement>('button[aria-label="删除规则 gmail.send"]')!;
    act(() => delBtn.click());
    const delUpdater = onChangeDraft.mock.calls[1][0];
    const afterDel = delUpdater({
      house_rules: { scopes: { "gmail.send": "cannot", "task.run": "ask" }, notes: [] },
      team_config_markdown: "",
    });
    expect(afterDel.house_rules.scopes["gmail.send"]).toBeUndefined();
    expect(afterDel.house_rules.scopes["task.run"]).toBe("ask");
  });

  it("clamps edited max rounds through the shared domain helper", () => {
    const onChangeDraft = vi.fn();
    act(() => {
      root.render(
        <TemplateRulesPreview
          template={template}
          draft={null}
          customizing
          onToggleCustomizing={() => {}}
          onChangeDraft={onChangeDraft}
        />,
      );
    });
    const roundsInput = host.querySelector<HTMLInputElement>('input[type="number"]')!;
    act(() => {
      const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")?.set;
      setter?.call(roundsInput, "99");
      roundsInput.dispatchEvent(new Event("input", { bubbles: true }));
    });
    const updater = onChangeDraft.mock.calls[0]?.[0];
    expect(typeof updater).toBe("function");
    expect(
      updater({ house_rules: { scopes: {}, notes: [] }, team_config_markdown: "", default_max_rounds: 2 }).default_max_rounds,
    ).toBe(64);
  });
});
