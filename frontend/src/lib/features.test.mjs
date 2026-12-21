import assert from "node:assert/strict";
import test from "node:test";
import { toAnswerMarkdown, toExcelXml } from "./export.ts";
import { t } from "./i18n.ts";

test("toExcelXml creates Data and Query sheets and escapes formulas", () => {
  const xml = toExcelXml(
    [{ key: "region", label: "Region" }, { key: "amount", label: "Amount" }],
    [{ region: "=HYPERLINK('x')", amount: 420 }, { region: "Mumbai", amount: -15 }],
    { question: "Total by region", sql: "SELECT region, SUM(amount) FROM ds_1" },
  );
  assert.match(xml, /ss:Name="Data"/);
  assert.match(xml, /ss:Name="Query"/);
  assert.match(xml, /&apos;=HYPERLINK/);
  assert.match(xml, /ss:Type="Number">420</);
  assert.match(xml, /ss:Type="Number">-15</);
  assert.match(xml, /SELECT region, SUM\(amount\) FROM ds_1/);
});

test("toAnswerMarkdown appends SQL code fence when present", () => {
  assert.equal(toAnswerMarkdown("Total is **42**.", "SELECT 42"), "Total is **42**.\n\n```sql\nSELECT 42\n```");
  assert.equal(toAnswerMarkdown("Plain answer"), "Plain answer");
});

test("i18n returns translated strings and falls back to English", () => {
  assert.equal(t("en", "new_question"), "New question");
  assert.equal(t("hinglish", "new_question"), "Naya sawal");
  assert.equal(t("hi", "new_question"), "नया सवाल");
  assert.equal(t("hi", "missing_key"), "missing_key");
});

import { toXlsxBytes } from "./export.ts";
import { writeFileSync } from "node:fs";

test("toXlsxBytes builds a zip with the workbook parts", () => {
  const bytes = toXlsxBytes([{ key: "region" }, { key: "total" }], [{ region: "Delhi", total: 12.5 }], { sql: "SELECT 1" });
  assert.equal(bytes[0], 0x50);
  assert.equal(bytes[1], 0x4b);
  const text = Buffer.from(bytes).toString("latin1");
  for (const part of ["xl/workbook.xml", "xl/worksheets/sheet1.xml", "[Content_Types].xml"]) assert.ok(text.includes(part));
  if (process.env.XLSX_OUT) writeFileSync(process.env.XLSX_OUT, bytes);
});

test("pins are kept per account", async () => {
  const store = new Map();
  globalThis.window = globalThis;
  globalThis.localStorage = {
    getItem: (key) => (store.has(key) ? store.get(key) : null),
    setItem: (key, value) => store.set(key, String(value)),
    removeItem: (key) => store.delete(key),
  };
  const { setPinOwner, savePin, readPins } = await import("./pins.ts");
  setPinOwner("first");
  savePin({ id: "a", question: "total sales", fileIds: [] });
  setPinOwner("second");
  assert.deepEqual(readPins(), []);
  setPinOwner("first");
  assert.equal(readPins().length, 1);
  delete globalThis.window;
  delete globalThis.localStorage;
});
