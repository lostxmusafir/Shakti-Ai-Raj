/** Small markdown parser for analyst answers. Pure, so it can be unit tested. */

export type Align = "left" | "right" | "center";

export interface ListItem {
  text: string;
  depth: number;
  ordered: boolean;
  number: number;
}

export type Block =
  | { type: "paragraph"; lines: string[] }
  | { type: "heading"; level: number; text: string }
  | { type: "list"; items: ListItem[] }
  | { type: "code"; language: string; code: string }
  | { type: "quote"; lines: string[] }
  | { type: "table"; header: string[]; rows: string[][]; align: Align[] }
  | { type: "hr" };

export type Inline =
  | { type: "text" | "code"; text: string }
  | { type: "strong" | "em" | "strike"; children: Inline[] }
  | { type: "link"; href: string; children: Inline[] };

const LIST_ITEM = /^(\s*)(?:([-*+])|(\d+)[.)])\s+(.+)$/;

function cells(line: string): string[] {
  return line
    .trim()
    .replace(/^\|/, "")
    .replace(/\|$/, "")
    .split(/(?<!\\)\|/)
    .map((cell) => cell.trim().replace(/\\\|/g, "|"));
}

function isTableSeparator(line: string | undefined): boolean {
  return line !== undefined && line.includes("-") && cells(line).every((value) => /^:?-{3,}:?$/.test(value));
}

export function parseBlocks(content: string): Block[] {
  const lines = content.replace(/\r\n/g, "\n").split("\n");
  const blocks: Block[] = [];
  let paragraph: string[] = [];
  const flush = () => {
    if (paragraph.length) blocks.push({ type: "paragraph", lines: paragraph });
    paragraph = [];
  };

  let index = 0;
  while (index < lines.length) {
    const line = lines[index];

    const fence = line.match(/^\s*```([\w+-]*)\s*$/);
    if (fence) {
      flush();
      const body: string[] = [];
      index += 1;
      while (index < lines.length && !/^\s*```\s*$/.test(lines[index])) body.push(lines[index++]);
      index += 1; // closing fence, or past the end while still streaming
      blocks.push({ type: "code", language: fence[1], code: body.join("\n") });
      continue;
    }

    const heading = line.match(/^(#{1,6})\s+(.+?)\s*#*\s*$/);
    if (heading) {
      flush();
      blocks.push({ type: "heading", level: heading[1].length, text: heading[2] });
      index += 1;
      continue;
    }

    if (/^\s*(-{3,}|\*{3,}|_{3,})\s*$/.test(line)) {
      flush();
      blocks.push({ type: "hr" });
      index += 1;
      continue;
    }

    if (/^\s*>/.test(line)) {
      flush();
      const quote: string[] = [];
      while (index < lines.length && /^\s*>/.test(lines[index])) quote.push(lines[index++].replace(/^\s*>\s?/, ""));
      blocks.push({ type: "quote", lines: quote });
      continue;
    }

    if (line.includes("|") && isTableSeparator(lines[index + 1])) {
      flush();
      const align = cells(lines[index + 1]).map<Align>((mark) =>
        mark.endsWith(":") ? (mark.startsWith(":") ? "center" : "right") : "left",
      );
      const rows: string[][] = [];
      const header = cells(line);
      index += 2;
      while (index < lines.length && lines[index].includes("|") && lines[index].trim()) rows.push(cells(lines[index++]));
      blocks.push({ type: "table", header, rows, align });
      continue;
    }

    if (LIST_ITEM.test(line)) {
      flush();
      const items: ListItem[] = [];
      while (index < lines.length) {
        const match = lines[index].match(LIST_ITEM);
        if (match) {
          items.push({
            text: match[4],
            depth: Math.min(3, Math.floor(match[1].replace(/\t/g, "  ").length / 2)),
            ordered: match[3] !== undefined,
            number: Number(match[3] ?? 0),
          });
          index += 1;
        } else if (!lines[index].trim() && LIST_ITEM.test(lines[index + 1] ?? "")) {
          index += 1; // blank line between items of one list
        } else if (/^\s{2,}\S/.test(lines[index]) && items.length) {
          items[items.length - 1].text += ` ${lines[index].trim()}`;
          index += 1;
        } else break;
      }
      blocks.push({ type: "list", items });
      continue;
    }

    if (line.trim()) paragraph.push(line);
    else flush();
    index += 1;
  }
  flush();
  return blocks;
}

// Underscore emphasis only at word edges, so column names such as unit_price survive intact.
const INLINE =
  /(`[^`\n]+`)|(\*\*(?=\S)(?:.+?)(?<=\S)\*\*)|((?<!\w)__(?=\S)(?:.+?)(?<=\S)__(?!\w))|(~~[^~\n]+~~)|((?<![\w*])\*(?=[^\s*])(?:[^*\n]*?[^\s*])\*(?!\w))|((?<!\w)_(?=[^\s_])(?:[^\n]*?[^\s_])_(?!\w))|(\[[^\]\n]+\]\([^)\s]+\))/g;

export function safeHref(raw: string): string | null {
  const value = raw.trim();
  return /^https?:\/\//i.test(value) || /^\/(?!\/)/.test(value) || value.startsWith("#") ? value : null;
}

export function parseInline(text: string, depth = 0): Inline[] {
  if (depth > 3) return [{ type: "text", text }];
  const out: Inline[] = [];
  let last = 0;
  for (const match of text.matchAll(INLINE)) {
    if (match.index > last) out.push({ type: "text", text: text.slice(last, match.index) });
    last = match.index + match[0].length;
    const token = match[0];
    const inner = (size: number) => parseInline(token.slice(size, -size), depth + 1);
    if (match[1]) out.push({ type: "code", text: token.slice(1, -1) });
    else if (match[2] || match[3]) out.push({ type: "strong", children: inner(2) });
    else if (match[4]) out.push({ type: "strike", children: inner(2) });
    else if (match[5] || match[6]) out.push({ type: "em", children: inner(1) });
    else {
      const split = token.indexOf("](");
      const children = parseInline(token.slice(1, split), depth + 1);
      const href = safeHref(token.slice(split + 2, -1));
      if (href) out.push({ type: "link", href, children });
      else out.push(...children);
    }
  }
  if (last < text.length) out.push({ type: "text", text: text.slice(last) });
  return out;
}
