/** A small Markdown reader for what our agents write: # headings, "- " and "1. " lists,
 *  **bold**, `code`, and paragraphs at blank lines. It returns data, not HTML: the template
 *  builds the elements, and Angular escapes all the text (a model can't inject HTML). */

export interface Inline {
  kind: 'text' | 'bold' | 'code';
  text: string;
}

export type Block =
  | { kind: 'heading'; level: number; spans: Inline[] }
  | { kind: 'paragraph'; spans: Inline[] }
  | { kind: 'list'; ordered: boolean; items: Inline[][] };

const HEADING = /^(#{1,6})\s+(.*)$/;
const BULLET = /^\s*[-*]\s+(.*)$/;
const NUMBERED = /^\s*\d+[.)]\s+(.*)$/;

export function parseMarkdown(text: string): Block[] {
  const blocks: Block[] = [];
  let lines: string[] = []; // the paragraph being collected
  const endParagraph = () => {
    if (lines.length) blocks.push({ kind: 'paragraph', spans: parseInline(lines.join('\n')) });
    lines = [];
  };
  for (const line of text.split(/\r?\n/)) {
    const heading = HEADING.exec(line);
    const item = BULLET.exec(line) ?? NUMBERED.exec(line);
    if (!line.trim()) {
      endParagraph();
    } else if (heading) {
      endParagraph();
      blocks.push({ kind: 'heading', level: heading[1].length, spans: parseInline(heading[2]) });
    } else if (item) {
      endParagraph();
      const ordered = !BULLET.test(line);
      const last = blocks.at(-1);
      if (last?.kind === 'list' && last.ordered === ordered) last.items.push(parseInline(item[1]));
      else blocks.push({ kind: 'list', ordered, items: [parseInline(item[1])] });
    } else {
      lines.push(line);
    }
  }
  endParagraph();
  return blocks;
}

/** "a **b** `c`" -> text "a ", bold "b", text " ", code "c". */
export function parseInline(text: string): Inline[] {
  // A capture group in split() keeps the matches: ["a ", "**b**", " ", "`c`"]
  return text
    .split(/(\*\*[^*]+\*\*|`[^`]+`)/)
    .filter((part) => part)
    .map((part): Inline => {
      if (/^\*\*[^*]+\*\*$/.test(part)) return { kind: 'bold', text: part.slice(2, -2) };
      if (/^`[^`]+`$/.test(part)) return { kind: 'code', text: part.slice(1, -1) };
      return { kind: 'text', text: part };
    });
}
