import assert from "node:assert/strict";
import test from "node:test";
import { chartSpec, describeChart, niceTicks } from "./chart.ts";
import { columnDecimals, formatNumber, formatValue, humanizeColumn, isNumericValue, toCsv } from "./format.ts";
import { parseBlocks, parseInline, safeHref } from "./markdown.ts";
import { takeSseEvents } from "./sse.ts";

const plain = (nodes) => nodes.map((n) => n.text ?? plain(n.children)).join("");

test("column names with underscores are left alone", () => {
  for (const text of ["unit_price is high", "total_sales_amount", "sum of a_b_c and 2*3*4"]) {
    assert.deepEqual(parseInline(text), [{ type: "text", text }]);
  }
});

test("emphasis, code and links parse; unsafe links become text", () => {
  const nodes = parseInline("**Total: `a_b`** and _note_ [x](https://e.com) [y](javascript:alert)");
  assert.deepEqual(nodes.map((n) => n.type), ["strong", "text", "em", "text", "link", "text", "text"]);
  assert.equal(nodes[0].children[1].type, "code");
  assert.equal(plain(nodes), "Total: a_b and note x y");
  assert.equal(safeHref("//evil.example"), null);
});

test("lists keep nesting and numbering across blank lines", () => {
  const [list] = parseBlocks("1. One\n\n2. Two\n   - inner\n3. Three");
  assert.deepEqual(list.items.map((i) => [i.text, i.depth, i.number]), [["One", 0, 1], ["Two", 0, 2], ["inner", 1, 0], ["Three", 0, 3]]);
});

test("tables parse, and an open code fence survives streaming", () => {
  const blocks = parseBlocks("| A | B |\n| --- | ---: |\n| x | 1 |\n\n```sql\nSELECT 1");
  assert.deepEqual(blocks[0].rows, [["x", "1"]]);
  assert.deepEqual(blocks[0].align, ["left", "right"]);
  assert.equal(blocks[1].code, "SELECT 1");
});

test("numbers keep their decimals and codes are not numbers", () => {
  assert.equal(formatNumber(1234.56), "1,234.56");
  assert.equal(formatNumber(0.0042), "0.0042");
  assert.equal(isNumericValue("00123"), false);
  assert.equal(formatValue(2026, "year").text, "2026");
  assert.equal(humanizeColumn("avg_fare"), "Average fare");
});

test("csv escapes formulas but not negative numbers", () => {
  assert.equal(toCsv(["a", "b"], [{ a: "=1+1", b: "-5" }, { a: 'x,"y"', b: -2 }]), 'a,b\r\n\'=1+1,-5\r\n"x,""y""",-2');
});

test("charts need one value per label and never invent zeros", () => {
  const cols = [{ key: "region" }, { key: "total" }];
  const spec = chartSpec(cols, [{ region: "N", total: 5 }, { region: "S", total: null }]);
  assert.equal(spec.kind, "bar");
  assert.equal(spec.points[1].values.total, null);
  assert.equal(chartSpec(cols, [{ region: "N", total: 5 }, { region: "N", total: 6 }]), null);
});

test("time results become sorted lines", () => {
  const spec = chartSpec([{ key: "hour" }, { key: "trips" }], [10, 2, 1].map((hour) => ({ hour, trips: hour })));
  assert.equal(spec.kind, "line");
  assert.deepEqual(spec.points.map((p) => p.label), ["1", "2", "10"]);
});

test("axis ticks cover the data and include zero", () => {
  assert.deepEqual(niceTicks(3, 97), [0, 25, 50, 75, 100]);
  const ticks = niceTicks(-40, 60);
  assert.ok(ticks.includes(0) && ticks[0] <= -40 && ticks.at(-1) >= 60);
});

test("server events survive any chunk boundary", () => {
  const wire = 'event: a\r\ndata: {"n": 1}\r\n\r\n: ping\r\n\r\nevent: b\r\ndata: {"n": 2}\r\n\r\n';
  for (let cut = 0; cut <= wire.length; cut += 1) {
    const seen = [];
    const rest = takeSseEvents(wire.slice(0, cut), (type, data) => seen.push([type, data.n]));
    takeSseEvents(rest + wire.slice(cut), (type, data) => seen.push([type, data.n]));
    assert.deepEqual(seen, [["a", 1], ["b", 2]], `cut at ${cut}`);
  }
});

test("the finding names the real extremes with aligned decimals", () => {
  const rows = [{ region: "N", total: 5.5 }, { region: "S", total: 1200 }, { region: "E", total: null }];
  const spec = chartSpec([{ key: "region" }, { key: "total" }], rows);
  assert.equal(describeChart(spec), "Total is highest for **S** at **1,200.00** and lowest for **N** at 5.50.");
  assert.equal(columnDecimals([1, 2]), 0);
  assert.equal(columnDecimals([0.004, 2]), undefined);
});
