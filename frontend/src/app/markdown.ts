/** A small Markdown reader for what our agents write: # headings, "- " and "1. " lists,
 *  **bold**, `code`, "slide N" mentions, and paragraphs at blank lines. It returns data,
 *  not HTML: the template builds the elements, and Angular escapes all the text
 *  (a model can't inject HTML). */

export interface Inline {
  kind: 'text' | 'bold' | 'code' | 'slide';
  text: string;
  slide?: number; // for kind 'slide': the slide to open
}

export type Block =
  | { kind: 'heading'; level: number; spans: Inline[] }
  | { kind: 'paragraph'; spans: Inline[] }
  | { kind: 'list'; ordered: boolean; items: Inline[][] };

const HEADING = /^(#{1,6})\s+(.*)$/;
const BULLET = /^\s*[-*]\s+(.*)$/;
const NUMBERED = /^\s*\d+[.)]\s+(.*)$/;
// "slide 4", "Slides 1–2", Hebrew "שקופית 4", "שקופיות 1–2" (a range opens its first slide)
const SLIDE_REF = /^(?:[Ss]lides?|שקופי(?:ת|ות)) (\d+)/;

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

/** "a **b** `c` (slide 4)" -> text "a ", bold "b", text " ", code "c", text " (", slide 4, ")". */
export function parseInline(text: string): Inline[] {
  // A capture group in split() keeps the matches: ["a ", "**b**", " ", "`c`"]
  // (\b means "word edge", but JavaScript counts only English letters as word letters,
  // so the Hebrew word has no \b; "שקופית" can't appear inside another word anyway.)
  return text
    .split(/(\*\*[^*]+\*\*|`[^`]+`|(?:\b[Ss]lides?|שקופי(?:ת|ות)) \d+(?:\s*[–-]\s*\d+)?)/)
    .filter((part) => part)
    .map((part): Inline => {
      if (/^\*\*[^*]+\*\*$/.test(part)) return { kind: 'bold', text: part.slice(2, -2) };
      if (/^`[^`]+`$/.test(part)) return { kind: 'code', text: part.slice(1, -1) };
      const ref = SLIDE_REF.exec(part);
      if (ref) return { kind: 'slide', text: part, slide: Number(ref[1]) };
      return { kind: 'text', text: part };
    });
}
