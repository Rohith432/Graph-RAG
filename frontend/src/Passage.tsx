import { useEffect, useRef } from "react";
import { api } from "./api";
import { useLoad } from "./hooks";
import { findQuote, place } from "./text";
import { reducedMotion } from "./theme";
import { Dialog, Loading, type PassageRef, Problem, Quote } from "./ui";

export function Highlighted({ text, quote }: { text: string; quote?: string }) {
  const mark = useRef<HTMLElement>(null);
  const hit = quote ? findQuote(text, quote) : null;
  // Braces matter: newer browsers return a promise here, which React would try to call as a cleanup.
  useEffect(() => {
    mark.current?.scrollIntoView({ block: "center", behavior: reducedMotion() ? "auto" : "smooth" });
  }, [text, quote]);
  if (!hit) return <>{text}</>;
  return (
    <>
      {text.slice(0, hit[0])}
      <mark ref={mark}>{text.slice(...hit)}</mark>
      {text.slice(hit[1])}
    </>
  );
}

export function Passage({ passage, onClose }: { passage: PassageRef; onClose: () => void }) {
  const { data, error, loading, reload } = useLoad(passage.chunkId, (s) => api.chunk(passage.chunkId, s));
  const where = data && place(data.chunk);
  const missing = data && passage.quote && !findQuote(data.chunk.text, passage.quote);
  return (
    <Dialog title={data?.document_title ?? "Source passage"} onClose={onClose}>
      {loading && <Loading what="the passage" />}
      {error && <Problem message={error} retry={reload} />}
      {data && (
        <>
          <p className="muted">{where ? where.charAt(0).toUpperCase() + where.slice(1) : "This document has no page or section marks."}</p>
          {missing && (
            <div className="problem">
              <p>The quoted words were not found in this passage. The document may have been re-indexed since the answer was written. The quote was:</p>
              <Quote>{passage.quote!}</Quote>
            </div>
          )}
          <p className={`source-text ${data.chunk.kind === "code" || data.chunk.kind === "table" ? "fixed" : ""}`}>
            <Highlighted text={data.chunk.text} quote={passage.quote} />
          </p>
        </>
      )}
    </Dialog>
  );
}
