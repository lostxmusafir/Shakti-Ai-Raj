import { Fragment, memo, type ReactNode } from "react";
import { cn } from "@/lib/cn";
import { parseBlocks, parseInline, type Inline, type ListItem } from "@/lib/markdown";
import { CodeBlock } from "@/components/chat/CodeBlock";

function renderInline(nodes: Inline[]): ReactNode {
  return nodes.map((node, index) => {
    switch (node.type) {
      case "text":
        return <Fragment key={index}>{node.text}</Fragment>;
      case "code":
        return (
          <code key={index} className="rounded bg-band px-1 py-px font-mono text-[0.86em]">
            {node.text}
          </code>
        );
      case "strong":
        return <strong key={index} className="rounded-[3px] bg-brand/10 px-1 font-semibold text-ink [box-decoration-break:clone]">{renderInline(node.children)}</strong>;
      case "em":
        return <em key={index}>{renderInline(node.children)}</em>;
      case "strike":
        return <s key={index}>{renderInline(node.children)}</s>;
      case "link":
        return (
          <a key={index} href={node.href} target="_blank" rel="noopener noreferrer" className="text-brand underline underline-offset-4">
            {renderInline(node.children)}
          </a>
        );
    }
  });
}

const inline = (text: string) => renderInline(parseInline(text));

const lines = (items: string[]) =>
  items.map((line, index) => (
    <Fragment key={index}>
      {index ? <br /> : null}
      {inline(line.trim())}
    </Fragment>
  ));

/** Build nested lists from the flat, depth-tagged items. */
function ListBlock({ items }: { items: ListItem[] }) {
  const base = items[0].depth;
  const groups: { item: ListItem; children: ListItem[] }[] = [];
  for (const item of items) {
    const parent = groups.at(-1);
    if (parent && item.depth > base) parent.children.push(item);
    else groups.push({ item, children: [] });
  }
  const ordered = items[0].ordered;
  const Tag = ordered ? "ol" : "ul";
  return (
    <Tag className={cn("space-y-1 pl-6 marker:text-faint", ordered ? "list-decimal" : "list-disc")}>
      {groups.map(({ item, children }, index) => (
        <li key={index} value={ordered ? item.number : undefined}>
          {inline(item.text)}
          {children.length ? <ListBlock items={children} /> : null}
        </li>
      ))}
    </Tag>
  );
}

export const Markdown = memo(function Markdown({ content, className }: { content: string; className?: string }) {
  return (
    <div className={cn("max-w-[72ch] space-y-3 break-words text-[17px] leading-[1.55]", className)}>
      {parseBlocks(content).map((block, index) => {
        switch (block.type) {
          case "paragraph":
            return <p key={index}>{lines(block.lines)}</p>;
          case "heading":
            return (
              <h3 key={index} className={cn("display pt-2", block.level <= 2 ? "text-xl" : "text-lg")}>
                {inline(block.text)}
              </h3>
            );
          case "list":
            return <ListBlock key={index} items={block.items} />;
          case "code":
            return <CodeBlock key={index} code={block.code} language={block.language} />;
          case "quote":
            return (
              <blockquote key={index} className="rounded-md bg-band px-4 py-2.5">
                {lines(block.lines)}
              </blockquote>
            );
          case "hr":
            return <hr key={index} className="border-rule" />;
          case "table":
            return (
              <div key={index} className="overflow-x-auto rounded-md border border-rule bg-sheet">
                <table className="w-full text-[15px]">
                  <thead>
                    <tr className="border-b border-rule text-left">
                      {block.header.map((cell, column) => (
                        <th key={column} style={{ textAlign: block.align[column] }} className="px-3 py-2 font-medium text-soft">
                          {inline(cell)}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody className="banded">
                    {block.rows.map((row, line) => (
                      <tr key={line}>
                        {block.header.map((_, column) => (
                          <td key={column} style={{ textAlign: block.align[column] }} className="figure px-3 py-1.5 align-top">
                            {inline(row[column] ?? "")}
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            );
        }
      })}
    </div>
  );
});
