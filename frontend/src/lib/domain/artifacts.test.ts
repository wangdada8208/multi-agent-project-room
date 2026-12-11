import { describe, expect, it } from "vitest";
import {
  artifactKindLabel,
  artifactSourceLabel,
  conclusionKindLabel,
  isMarkdownArtifact,
  isPreviewableTextFile,
} from "./artifacts";

describe("artifactKindLabel", () => {
  it("labels everyday artifact types in plain words", () => {
    expect(artifactKindLabel("周报.md")).toBe("成果物 · 文字稿");
    expect(artifactKindLabel("说明.txt")).toBe("成果物 · 纯文字");
    expect(artifactKindLabel("名单.csv")).toBe("成果物 · 表格");
    expect(artifactKindLabel("数据.json")).toBe("成果物 · 数据清单");
    expect(artifactKindLabel("截图.png")).toBe("成果物 · 图片");
    expect(artifactKindLabel("脚本.py")).toBe("成果物 · 代码");
    expect(artifactKindLabel("合同.pdf")).toBe("成果物 · 文档");
    expect(artifactKindLabel("备份.zip")).toBe("成果物 · 压缩包");
    expect(artifactKindLabel("无扩展名")).toBe("成果物 · 文件");
    expect(artifactKindLabel("大写.MD")).toBe("成果物 · 文字稿");
  });
});

describe("isPreviewableTextFile", () => {
  it("allows small text-like files only", () => {
    expect(isPreviewableTextFile("a.md", 1024)).toBe(true);
    expect(isPreviewableTextFile("a.txt", 1024)).toBe(true);
    expect(isPreviewableTextFile("a.csv", 1024)).toBe(true);
    expect(isPreviewableTextFile("a.py", 1024)).toBe(true);
    expect(isPreviewableTextFile("a.png", 1024)).toBe(false);
    expect(isPreviewableTextFile("a.pdf", 1024)).toBe(false);
    expect(isPreviewableTextFile("a.md", 256 * 1024 + 1)).toBe(false);
  });

  it("detects markdown artifacts", () => {
    expect(isMarkdownArtifact("报告.markdown")).toBe(true);
    expect(isMarkdownArtifact("报告.txt")).toBe(false);
  });
});

describe("conclusionKindLabel", () => {
  it("distinguishes code and table conclusions", () => {
    expect(conclusionKindLabel("总结\n\n```ts\nconst a = 1;\n```")).toBe("成果物 · 带代码的总结");
    expect(conclusionKindLabel("名单\n\n| 姓名 | 状态 |\n| --- | --- |")).toBe("成果物 · 带表格的总结");
    expect(conclusionKindLabel("普通一段结论。")).toBe("成果物 · 文字总结");
  });
});

describe("artifactSourceLabel", () => {
  it("says who produced it and for which task", () => {
    expect(artifactSourceLabel({ actorName: "小蓝", fromTask: true })).toBe("小蓝 · 这次任务的产出");
  });

  it("falls back gracefully and appends a plain date", () => {
    expect(artifactSourceLabel({ uploadedAt: "2026-12-11T08:00:00Z" })).toMatch(/^一位成员 · 放入本房 · 2026 年 12 月 11 日$/u);
    expect(artifactSourceLabel({})).toBe("一位成员 · 放入本房");
  });
});
