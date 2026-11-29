import { describe, expect, it } from "vitest";
import { localizeSystemMessageText } from "./systemMessageText";

describe("localizeSystemMessageText", () => {
  it("translates legacy room join and leave events into plain Chinese", () => {
    expect(localizeSystemMessageText("A participant joined the room.")).toBe("有新成员加入了房间");
    expect(localizeSystemMessageText("A participant left the room.")).toBe("有成员离开了房间");
    expect(localizeSystemMessageText("  A participant joined the room.  ")).toBe("有新成员加入了房间");
    expect(localizeSystemMessageText("Connection error")).toBe("连接出现异常，请稍后重试");
  });

  it("leaves unrelated external content unchanged", () => {
    expect(localizeSystemMessageText("房间已创建")).toBe("房间已创建");
    expect(localizeSystemMessageText("A participant joined the room. Please say hi.")).toBe("A participant joined the room. Please say hi.");
  });
});
