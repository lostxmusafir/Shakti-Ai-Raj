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
