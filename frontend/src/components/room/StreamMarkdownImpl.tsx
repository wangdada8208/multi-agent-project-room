import { isValidElement, type ComponentProps, type ReactNode } from "react";
import { Streamdown, type Components } from "streamdown";
import { cjk } from "@streamdown/cjk";
import {
  cleanCodeCopyPayload,
  normalizeFenceLanguage,
  stabilizeStreamingMarkdown,
} from "../../domain/streamingMarkdownAndComposerUx";
import { describeEnvelope } from "../../lib/envelopeView";
import { isSafeMarkdownHref, sanitizeCodeCopyText } from "../../lib/domain/messageReadingFlow";
import { CodeBlock, MarkdownLite, safeLinkUrl } from "./MarkdownLite";
import "./StreamMarkdown.css";

function codeText(children: ReactNode): string {
  if (typeof children === "string") return children;
  if (Array.isArray(children)) return children.map(codeText).join("");
  if (isValidElement<{ children?: ReactNode }>(children)) return codeText(children.props.children);
  return "";
}

function heading(level: number, Tag: "h2" | "h3" | "h4" | "h5" | "h6") {
  return function MarkdownHeading({ children }: { children?: ReactNode; node?: unknown }) {
    return <Tag className={`wb-markdown__heading wb-markdown__heading--${level}`}>{children}</Tag>;
  };
}

function tableAlignment(align: unknown) {
  return align === "right" || align === "center" ? `wb-table-align-${align}` : undefined;
}

const components: Components = {
  h1: heading(1, "h2"),
  h2: heading(2, "h3"),
  h3: heading(3, "h4"),
  h4: heading(4, "h5"),
  h5: heading(5, "h6"),
  h6: heading(6, "h6"),
  a: ({ href, children }) => {
    const safe = href && isSafeMarkdownHref(href) ? safeLinkUrl(href) : null;
    return safe
      ? <a href={safe.href} target={safe.external ? "_blank" : undefined} rel={safe.external ? "noopener noreferrer" : undefined}>{children}</a>
      : <span className="wb-markdown__bad-link">{children}</span>;
  },
  table: ({ children }) => <div className="wb-table-scroll"><table>{children}</table></div>,
  thead: ({ children }) => <thead>{children}</thead>,
  tbody: ({ children }) => <tbody>{children}</tbody>,
  tr: ({ children }) => <tr>{children}</tr>,
  th: ({ children, node, style }) => <th scope="col" className={tableAlignment(node?.properties.align ?? style?.textAlign)}>{children}</th>,
  td: ({ children, node, style }) => <td className={tableAlignment(node?.properties.align ?? style?.textAlign)}>{children}</td>,
  blockquote: ({ children }) => <blockquote>{children}</blockquote>,
  pre: ({ children, node }) => {
    const code = sanitizeCodeCopyText(codeText(children)).replace(/\n$/u, "");
    const cleanedCode = cleanCodeCopyPayload(code);
    const element = node?.children?.[0];
    const classNames = element?.type === "element" ? element.properties.className : undefined;
    const rawLanguage = Array.isArray(classNames)
      ? String(classNames.find((className) => String(className).startsWith("language-")) ?? "").slice(9)
      : "";
    const language = normalizeFenceLanguage(rawLanguage);
    return <CodeBlock language={language} code={cleanedCode} lineCount={cleanedCode.split("\n").length} />;
  },
  code: ({ children }) => <code>{children}</code>,
  inlineCode: ({ children }) => <code>{children}</code>,
};

const allowedElements = [
  "p", "a", "strong", "em", "del", "blockquote", "ul", "ol", "li", "hr", "br",
  "h1", "h2", "h3", "h4", "h5", "h6", "pre", "code", "table", "thead", "tbody", "tr", "th", "td",
];

const rehypePlugins: [] = [];

export function StreamMarkdownImpl(props: ComponentProps<typeof MarkdownLite>) {
  const safeText = sanitizeCodeCopyText(props.text);
  const stabilized = stabilizeStreamingMarkdown(safeText);
  if (describeEnvelope(safeText) || /@[\p{L}\p{N}_.-]/u.test(safeText)) return <MarkdownLite {...props} text={stabilized.text} />;
  return <Streamdown className="wb-markdown wb-markdown--stream" mode="streaming" components={components}
    allowedElements={allowedElements} rehypePlugins={rehypePlugins} skipHtml controls={false}
    parseIncompleteMarkdown={false} plugins={{ cjk }}
    urlTransform={(url) => (isSafeMarkdownHref(url) ? safeLinkUrl(url)?.href ?? "" : "")}>
    {stabilized.text}
  </Streamdown>;
}
