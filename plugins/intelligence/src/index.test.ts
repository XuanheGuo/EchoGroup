import { Database } from "bun:sqlite";
import type { LlmProvider, PluginDatabase } from "@echogroup/core";
import { describe, expect, it } from "vitest";
import { DecisionService } from "./index.ts";

describe("DecisionService", () => {
  it("adds, lists and searches decisions", () => {
    const database = new Database(":memory:");
    const store: PluginDatabase = {
      exec: (sql) => database.exec(sql),
      run: (sql, ...params) => {
        const result = database.query(sql).run(...params);
        return { changes: result.changes, lastInsertRowid: result.lastInsertRowid };
      },
      get: (sql, ...params) => (database.query(sql).get(...params) as never) ?? undefined,
      all: (sql, ...params) => database.query(sql).all(...params) as never[],
    };
    const llm: LlmProvider = {
      id: "fake",
      async complete() {
        return "";
      },
    };
    const service = new DecisionService(store, llm);
    service.initialize();
    const item = service.add("架构", "采用插件化重写");

    expect(item?.id).toBe(1);
    expect(service.list()).toHaveLength(1);
    expect(service.search("插件化")[0]?.topic).toBe("架构");
  });
});
