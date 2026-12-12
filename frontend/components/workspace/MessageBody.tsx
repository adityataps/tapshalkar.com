import { Children, createElement, type ReactNode } from "react";
import ReactMarkdown, { type Components } from "react-markdown";

function softText(children: ReactNode) {
  return Children.map(children, (child, index) => typeof child === "string"
    ? child.split(/(\s+)/u).map((word, wordIndex) => !word || /^\s+$/u.test(word) ? word
      : <span className="stream-fragment" key={`${index}-${wordIndex}`}>{word}</span>)
    : child);
}

function reveal(Tag: "p" | "li" | "strong" | "em" | "h1" | "h2" | "h3" | "h4" | "h5" | "h6" | "td" | "th") {
  return function RevealText({ children }: { children?: ReactNode }) {
    return createElement(Tag, null, softText(children));
  };
}

const baseComponents: Components = {
  a: ({ href, children }) => <a href={href} target="_blank" rel="noopener noreferrer">{children}</a>,
  img: () => null,
};
// Stable component identities preserve earlier words as streamed Markdown grows.
const animatedComponents: Components = {
  ...baseComponents,
  p: reveal("p"), li: reveal("li"), strong: reveal("strong"), em: reveal("em"),
  h1: reveal("h1"), h2: reveal("h2"), h3: reveal("h3"), h4: reveal("h4"), h5: reveal("h5"), h6: reveal("h6"),
  td: reveal("td"), th: reveal("th"),
  a: ({ href, children }) => <a href={href} target="_blank" rel="noopener noreferrer">{softText(children)}</a>,
};

export default function MessageBody({ content, animate = false }: { content: string; animate?: boolean }) {
  return <div className={`message-markdown${animate ? " animated-markdown" : ""}`}><ReactMarkdown
    components={animate ? animatedComponents : baseComponents}>{content}</ReactMarkdown></div>;
}
