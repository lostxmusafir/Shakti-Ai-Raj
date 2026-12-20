/**
 * Deliver every complete server-sent event in `buffer` and return the unfinished
 * remainder, to be prepended to the next network chunk.
 */
export function takeSseEvents(buffer: string, onEvent: (type: string, data: any) => void): string {
  // A chunk may end between \r and \n; keep the \r back until its partner arrives.
  const held = buffer.endsWith("\r") ? "\r" : "";
  const blocks = (held ? buffer.slice(0, -1) : buffer).replace(/\r\n?/g, "\n").split("\n\n");
  const rest = blocks.pop() ?? "";
  for (const block of blocks) {
    let type = "message";
    const data: string[] = [];
    for (const line of block.split("\n")) {
      if (line.startsWith("event:")) type = line.slice(6).trim();
      else if (line.startsWith("data:")) data.push(line.slice(5).replace(/^ /, ""));
    }
    if (!data.length) continue;
    try {
      onEvent(type, JSON.parse(data.join("\n")));
    } catch {
      /* skip a malformed event; the final status is also available by polling */
    }
  }
  return rest + held;
}
