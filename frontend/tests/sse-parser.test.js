import { describe, expect, it, vi } from "vitest";
import { createSSEParser, SSEParseError } from "@/lib/sse/parser";

describe("SSE parser", () => {
  it("buffers split network chunks and preserves Vietnamese", () => {
    const received = [];
    const parser = createSSEParser((event) => received.push(event));
    parser.feed('event: token\ndata: {"te');
    parser.feed('xt":"Xin chào xe điện"}\n\n');
    expect(received).toEqual([{event:"token",data:{text:"Xin chào xe điện"}}]);
  });

  it("parses multiple events in one chunk", () => {
    const handler = vi.fn();
    const parser = createSSEParser(handler);
    parser.feed('event: token\ndata: {"text":"A"}\n\nevent: message_end\ndata: {"status":"completed"}\n\n');
    expect(handler).toHaveBeenCalledTimes(2);
    expect(handler.mock.calls[1][0].event).toBe("message_end");
  });

  it("supports approval and error contracts", () => {
    const received=[]; const parser=createSSEParser((event)=>received.push(event));
    parser.feed('event: approval_required\ndata: {"action":"pause_charging"}\n\nevent: error\ndata: {"message":"Thử lại"}\n\n');
    expect(received.map((item)=>item.event)).toEqual(["approval_required","error"]);
  });

  it("rejects invalid JSON safely", () => {
    const parser=createSSEParser(()=>{});
    expect(()=>parser.feed("event: token\ndata: nope\n\n")).toThrow(SSEParseError);
  });
});
