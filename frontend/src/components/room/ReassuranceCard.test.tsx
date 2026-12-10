import { renderToStaticMarkup } from "react-dom/server";
import { expect, it } from "vitest";
import { identifierPreview, ReassuranceCard } from "./ReassuranceCard";

it("shows the verified member by name and includes only the truncated room identifier", () => {
  const id = "abcdfull-private-identifierwxyz";
  const html = renderToStaticMarkup(<ReassuranceCard ready
    members={[{ id: "member-1", name: "小满", kind: "human" }]}
    checkedAtLabel="今天" groupIdPreview={identifierPreview(id, "已生成")} />);
  expect(html).toContain("已加密核对通过");
  expect(html).toContain("小满");
  expect(html).toContain("abcd…wxyz");
  expect(html).not.toContain(id);
  expect(html).not.toContain("member-1");
  expect(renderToStaticMarkup(<ReassuranceCard ready={false} members={[]} />)).toContain("还没核对完");
});
