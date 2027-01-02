import { createContext, type ReactNode, useContext, useEffect, useId, useRef } from "react";
import type { Assertion, Evidence } from "./api";
import { count, percent, place, predicate, typeLabel } from "./text";
import { lookOf } from "./types";

export interface PassageRef {
  chunkId: string;
  quote?: string;
}
export const PassageContext = createContext<(p: PassageRef) => void>(() => {});
export const useOpenPassage = () => useContext(PassageContext);

export function TypeMark({ type, label = false }: { type: string; label?: boolean }) {
  const { points } = lookOf(type);
  const className = `type-mark type-${type.toLowerCase()}`;
  return (
    <span className="type">
      <svg viewBox="-1.15 -1.15 2.3 2.3" className={className} aria-hidden="true">
        {points ? <polygon points={points.join(" ")} /> : <circle r="0.95" />}
      </svg>
      <span className={label ? undefined : "sr-only"}>{typeLabel(type)}</span>
    </span>
  );
}

export function Dialog({ title, onClose, children, variant = "side" }: { title: string; onClose: () => void; children: ReactNode; variant?: "side" | "box" }) {
  const ref = useRef<HTMLDialogElement>(null);
  const heading = useId();
  useEffect(() => {
    const d = ref.current!;
    const opener = document.activeElement;
    d.showModal();
    return () => {
      d.close();
      if (opener instanceof HTMLElement) opener.focus();
    };
  }, []);
  return (
    <dialog
      ref={ref}
      className={`dialog ${variant}`}
      aria-labelledby={heading}
      onCancel={(e) => {
        e.preventDefault();
        if (e.target === ref.current) onClose(); // React also passes on the event of a dialog opened from this one
      }}
      onClick={(e) => e.target === ref.current && onClose()}
    >
      <div className="dialog-body">
        <header className="dialog-head">
          <h2 id={heading}>{title}</h2>
          <button type="button" className="quiet" onClick={onClose}>
            Close
          </button>
        </header>
        {children}
      </div>
    </dialog>
  );
}

export function Problem({ message, retry }: { message: string; retry?: () => void }) {
  return (
    <div className="problem" role="alert">
      <p>{message}</p>
      {retry && (
        <button type="button" onClick={retry}>
          Try again
        </button>
      )}
    </div>
  );
}

export const Loading = ({ what }: { what: string }) => (
  <p className="muted" role="status">
    Loading {what}…
  </p>
);

/** Words copied from a document. The highlighter colour is used for nothing else. */
export const Quote = ({ children }: { children: string }) => (
  <blockquote className="quote">
    <mark>{children}</mark>
  </blockquote>
);

export function EvidenceItem({ e }: { e: Evidence }) {
  const open = useOpenPassage();
  const where = place(e);
  return (
    <figure className="evidence">
      <Quote>{e.quote}</Quote>
      <figcaption>
        <button type="button" className="link" onClick={() => open({ chunkId: e.chunk_id, quote: e.quote })}>
          {e.document_title}
        </button>
        {where && `, ${where}`}
        {e.origin === "title" && ". The name comes from the document title."}
      </figcaption>
    </figure>
  );
}

export function StatusTag({ status }: { status: Assertion["status"] }) {
  if (status === "active") return null;
  return status === "disputed" ? <span className="tag tag-dispute">Sources disagree</span> : <span className="tag">Replaced by later information</span>;
}

export const Dates = ({ a }: { a: Assertion }) =>
  a.valid_from || a.valid_to ? (
    <span>
      {a.valid_from && `from ${a.valid_from}`} {a.valid_to && `until ${a.valid_to}`}
    </span>
  ) : null;

export function AssertionFacts({ a }: { a: Assertion }) {
  return (
    <p className="facts">
      <span>Confidence {percent(a.confidence)}</span>
      <span>Supported by {count(a.support, "document")}</span>
      {a.role && <span>Role: {a.role}</span>}
      <Dates a={a} />
      <StatusTag status={a.status} />
    </p>
  );
}

export const Statement = ({ a }: { a: Assertion }) => (
  <>
    <strong>{a.subject}</strong> <span className="rel">{predicate(a)}</span> <strong>{a.object}</strong>
  </>
);
