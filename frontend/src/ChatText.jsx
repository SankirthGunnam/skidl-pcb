import { chatBlocks } from "./lib.js";

function Inline({ text }) {
  const parts = [];
  const pattern = /(`[^`]+`|\*\*[^*]+\*\*)/g;
  let last = 0;
  let match;
  const source = String(text || "");
  while ((match = pattern.exec(source))) {
    if (match.index > last) parts.push(source.slice(last, match.index));
    parts.push(match[0]);
    last = match.index + match[0].length;
  }
  if (last < source.length) parts.push(source.slice(last));
  return parts.map((part, index) => {
    if (part.startsWith("`") && part.endsWith("`")) return <code key={index}>{part.slice(1, -1)}</code>;
    if (part.startsWith("**") && part.endsWith("**")) return <strong key={index}>{part.slice(2, -2)}</strong>;
    return <span key={index}>{part}</span>;
  });
}

export default function ChatText({ text }) {
  const blocks = chatBlocks(text);
  if (!blocks.length) return <p>{text || "…"}</p>;
  return blocks.map((block, index) => {
    if (block.type === "code") {
      return (
        <pre className="chat-code" key={index}>
          <code>{block.text}</code>
        </pre>
      );
    }
    if (block.type === "list") {
      return (
        <ul key={index}>
          {block.items.map((item, itemIndex) => (
            <li key={itemIndex}>
              <Inline text={item} />
            </li>
          ))}
        </ul>
      );
    }
    return (
      <p key={index}>
        {block.lines.map((line, lineIndex) => (
          <span key={lineIndex}>
            {lineIndex > 0 ? <br /> : null}
            <Inline text={Array.isArray(line) ? line.map((part) => (typeof part === "string" ? part : part.code ? "`" + part.code + "`" : "**" + part.strong + "**")).join("") : line} />
          </span>
        ))}
      </p>
    );
  });
}
