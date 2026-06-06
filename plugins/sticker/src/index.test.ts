import { describe, expect, it } from "vitest";
import { type StickerItem, selectSticker } from "./index.ts";

const items: StickerItem[] = [
  {
    id: "laugh",
    file: "laugh.webp",
    tags: ["好笑", "哈哈"],
    pairedText: ["笑死"],
    emotion: "好笑",
    intensity: 0.8,
    usageHint: "接梗",
    learnedContext: [],
    usageCount: 2,
  },
  {
    id: "speechless",
    file: "none.webp",
    tags: ["无语"],
    pairedText: [],
    emotion: "无语",
    intensity: 0.6,
    usageHint: "吐槽",
    learnedContext: [],
    usageCount: 1,
  },
];

describe("selectSticker", () => {
  it("does not attach stickers to ordinary long replies", () => {
    expect(selectSticker(items, "这里需要进一步分析架构边界和数据库所有权。")).toBeUndefined();
  });
  it("uses explicit context and avoids immediate repetition", () => {
    expect(selectSticker(items, "哈哈笑死了")?.id).toBe("laugh");
    expect(selectSticker(items, "哈哈笑死了", ["laugh"])?.id).not.toBe("laugh");
  });
});
