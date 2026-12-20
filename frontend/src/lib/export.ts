/** Dependency-free export helpers: multi-sheet Excel XML (SpreadsheetML) and Markdown. */

function escapeXml(value: unknown): string {
  return String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&apos;");
}

function safeCell(value: unknown): { type: "Number" | "String"; text: string } {
  if (typeof value === "number" && Number.isFinite(value)) {
    return { type: "Number", text: String(value) };
  }
  const raw = String(value ?? "");
  // Prefix formula-leading strings so Excel never executes user data.
  const safe = /^[=+\-@\t\r]/.test(raw) && !/^-\d+(\.\d+)?$/.test(raw) ? `'${raw}` : raw;
  return { type: "String", text: escapeXml(safe) };
}

export function toExcelXml(
  columns: { key: string; label?: string }[],
  rows: Record<string, unknown>[],
  meta: { question?: string; sql?: string } = {},
): string {
  const headerXml = columns
    .map((col) => `<Cell><Data ss:Type="String">${escapeXml(col.label || col.key)}</Data></Cell>`)
    .join("");
  const bodyXml = rows
    .map(
      (row) =>
        `<Row>${columns
          .map((col) => {
            const cell = safeCell(row[col.key]);
            return `<Cell><Data ss:Type="${cell.type}">${cell.text}</Data></Cell>`;
          })
          .join("")}</Row>`,
    )
    .join("");
  const queryRows = [
    meta.question ? `<Row><Cell><Data ss:Type="String">Question</Data></Cell><Cell><Data ss:Type="String">${escapeXml(meta.question)}</Data></Cell></Row>` : "",
    meta.sql ? `<Row><Cell><Data ss:Type="String">SQL</Data></Cell><Cell><Data ss:Type="String">${escapeXml(meta.sql)}</Data></Cell></Row>` : "",
  ]
    .filter(Boolean)
    .join("");

  return (
    `<?xml version="1.0" encoding="UTF-8"?>` +
    `<?mso-application progid="Excel.Sheet"?>` +
    `<Workbook xmlns="urn:schemas-microsoft-com:office:spreadsheet" xmlns:ss="urn:schemas-microsoft-com:office:spreadsheet">` +
    `<Worksheet ss:Name="Data"><Table><Row>${headerXml}</Row>${bodyXml}</Table></Worksheet>` +
    `<Worksheet ss:Name="Query"><Table>${queryRows || '<Row><Cell><Data ss:Type="String">No SQL recorded</Data></Cell></Row>'}</Table></Worksheet>` +
    `</Workbook>`
  );
}

export function toAnswerMarkdown(narrative: string, sql?: string): string {
  return [narrative.trim(), sql ? `\`\`\`sql\n${sql.trim()}\n\`\`\`` : ""].filter(Boolean).join("\n\n");
}

// ---- Real .xlsx (zip of XML parts, stored uncompressed, no dependency) ----

const CRC_TABLE = (() => {
  const table = new Uint32Array(256);
  for (let n = 0; n < 256; n += 1) {
    let c = n;
    for (let k = 0; k < 8; k += 1) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
    table[n] = c >>> 0;
  }
  return table;
})();

function crc32(bytes: Uint8Array): number {
  let crc = 0xffffffff;
  for (const byte of bytes) crc = CRC_TABLE[(crc ^ byte) & 0xff] ^ (crc >>> 8);
  return (crc ^ 0xffffffff) >>> 0;
}

function zipStore(files: { name: string; text: string }[]): Uint8Array {
  const enc = new TextEncoder();
  const chunks: Uint8Array[] = [];
  const central: Uint8Array[] = [];
  let offset = 0;
  for (const file of files) {
    const name = enc.encode(file.name);
    const data = enc.encode(file.text);
    const crc = crc32(data);
    const local = new DataView(new ArrayBuffer(30));
    local.setUint32(0, 0x04034b50, true);
    local.setUint16(4, 20, true);
    local.setUint16(6, 0x0800, true); // UTF-8 names
    local.setUint32(14, crc, true);
    local.setUint32(18, data.length, true);
    local.setUint32(22, data.length, true);
    local.setUint16(26, name.length, true);
    chunks.push(new Uint8Array(local.buffer), name, data);
    const entry = new DataView(new ArrayBuffer(46));
    entry.setUint32(0, 0x02014b50, true);
    entry.setUint16(4, 20, true);
    entry.setUint16(6, 20, true);
    entry.setUint16(8, 0x0800, true);
    entry.setUint32(16, crc, true);
    entry.setUint32(20, data.length, true);
    entry.setUint32(24, data.length, true);
    entry.setUint16(28, name.length, true);
    entry.setUint32(42, offset, true);
    central.push(new Uint8Array(entry.buffer), name);
    offset += 30 + name.length + data.length;
  }
  const centralSize = central.reduce((sum, part) => sum + part.length, 0);
  const end = new DataView(new ArrayBuffer(22));
  end.setUint32(0, 0x06054b50, true);
  end.setUint16(8, files.length, true);
  end.setUint16(10, files.length, true);
  end.setUint32(12, centralSize, true);
  end.setUint32(16, offset, true);
  const all = [...chunks, ...central, new Uint8Array(end.buffer)];
  const out = new Uint8Array(all.reduce((sum, part) => sum + part.length, 0));
  let at = 0;
  for (const part of all) {
    out.set(part, at);
    at += part.length;
  }
  return out;
}

function columnName(index: number): string {
  let n = index + 1;
  let name = "";
  while (n > 0) {
    name = String.fromCharCode(65 + ((n - 1) % 26)) + name;
    n = Math.floor((n - 1) / 26);
  }
  return name;
}

function sheetXml(rows: unknown[][]): string {
  const body = rows
    .map((row, r) => {
      const cells = row
        .map((value, c) => {
          const ref = `${columnName(c)}${r + 1}`;
          if (typeof value === "number" && Number.isFinite(value)) return `<c r="${ref}"><v>${value}</v></c>`;
          const cell = safeCell(value);
          return `<c r="${ref}" t="inlineStr"><is><t xml:space="preserve">${cell.type === "Number" ? escapeXml(cell.text) : cell.text}</t></is></c>`;
        })
        .join("");
      return `<row r="${r + 1}">${cells}</row>`;
    })
    .join("");
  return `<?xml version="1.0" encoding="UTF-8" standalone="yes"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>${body}</sheetData></worksheet>`;
}

export function toXlsxBytes(
  columns: { key: string; label?: string }[],
  rows: Record<string, unknown>[],
  meta: { question?: string; sql?: string } = {},
): Uint8Array {
  const data = [columns.map((col) => col.label || col.key), ...rows.map((row) => columns.map((col) => row[col.key]))];
  const query: unknown[][] = [];
  if (meta.question) query.push(["Question", meta.question]);
  if (meta.sql) query.push(["SQL", meta.sql]);
  if (!query.length) query.push(["No SQL recorded"]);
  const ns = 'xmlns="http://schemas.openxmlformats.org/package/2006/relationships"';
  return zipStore([
    { name: "[Content_Types].xml", text: '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/><Override PartName="/xl/worksheets/sheet2.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>' },
    { name: "_rels/.rels", text: `<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships ${ns}><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>` },
    { name: "xl/workbook.xml", text: '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Data" sheetId="1" r:id="rId1"/><sheet name="Query" sheetId="2" r:id="rId2"/></sheets></workbook>' },
    { name: "xl/_rels/workbook.xml.rels", text: `<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships ${ns}><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/><Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet2.xml"/></Relationships>` },
    { name: "xl/worksheets/sheet1.xml", text: sheetXml(data) },
    { name: "xl/worksheets/sheet2.xml", text: sheetXml(query) },
  ]);
}
