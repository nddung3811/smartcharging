export class SSEParseError extends Error {
  constructor(message, event) {
    super(message);
    this.name = "SSEParseError";
    this.event = event;
  }
}

export function createSSEParser(onEvent) {
  let buffer = "";
  return {
    feed(chunk) {
      buffer += chunk.replace(/\r\n/g, "\n");
      let boundary;
      while ((boundary = buffer.indexOf("\n\n")) >= 0) {
        const block = buffer.slice(0, boundary);
        buffer = buffer.slice(boundary + 2);
        const parsed = parseBlock(block);
        if (parsed) onEvent(parsed);
      }
    },
    end() {
      if (buffer.trim()) {
        const parsed = parseBlock(buffer);
        if (parsed) onEvent(parsed);
      }
      buffer = "";
    },
  };
}

function parseBlock(block) {
  if (!block || block.startsWith(":")) return null;
  let event = "message";
  const dataLines = [];
  for (const line of block.split("\n")) {
    if (line.startsWith("event:")) event = line.slice(6).trim();
    else if (line.startsWith("data:")) dataLines.push(line.slice(5).trimStart());
  }
  if (!dataLines.length) return null;
  const rawData = dataLines.join("\n");
  try {
    return { event, data: JSON.parse(rawData) };
  } catch (error) {
    throw new SSEParseError(`SSE event ${event} chứa JSON không hợp lệ`, event, { cause: error });
  }
}
