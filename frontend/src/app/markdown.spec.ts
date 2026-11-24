import { parseInline, parseMarkdown } from './markdown';

describe('parseMarkdown', () => {
  it('reads headings, paragraphs and lists', () => {
    const blocks = parseMarkdown(
      '## Part 1\n\nFirst line\nsecond line\n- a\n- b\n\n1. one\n2. two',
    );

    expect(blocks.map((b) => b.kind)).toEqual(['heading', 'paragraph', 'list', 'list']);
    expect(blocks[0]).toEqual({
      kind: 'heading',
      level: 2,
      spans: [{ kind: 'text', text: 'Part 1' }],
    });
    expect(blocks[1]).toEqual({
      kind: 'paragraph',
      spans: [{ kind: 'text', text: 'First line\nsecond line' }], // line breaks stay
    });
    expect(blocks[2]).toMatchObject({ ordered: false, items: [[{ text: 'a' }], [{ text: 'b' }]] });
    expect(blocks[3]).toMatchObject({
      ordered: true,
      items: [[{ text: 'one' }], [{ text: 'two' }]],
    });
  });

  it('a blank line between list items keeps one list', () => {
    expect(parseMarkdown('- a\n\n- b')).toHaveLength(1);
  });

  it('empty text gives no blocks', () => {
    expect(parseMarkdown('')).toEqual([]);
  });
});

describe('parseInline', () => {
  it('finds bold and code', () => {
    expect(parseInline('h is **admissible** if `h <= h*`.')).toEqual([
      { kind: 'text', text: 'h is ' },
      { kind: 'bold', text: 'admissible' },
      { kind: 'text', text: ' if ' },
      { kind: 'code', text: 'h <= h*' },
      { kind: 'text', text: '.' },
    ]);
  });

  it('finds slide mentions; a range opens its first slide', () => {
    expect(parseInline('see slide 4 and (slides 1–2)')).toEqual([
      { kind: 'text', text: 'see ' },
      { kind: 'slide', text: 'slide 4', slide: 4 },
      { kind: 'text', text: ' and (' },
      { kind: 'slide', text: 'slides 1–2', slide: 1 },
      { kind: 'text', text: ')' },
    ]);
  });

  it('finds Hebrew slide mentions', () => {
    expect(parseInline('כמו בשקופית 4 ו(שקופיות 1–2)')).toEqual([
      { kind: 'text', text: 'כמו ב' },
      { kind: 'slide', text: 'שקופית 4', slide: 4 },
      { kind: 'text', text: ' ו(' },
      { kind: 'slide', text: 'שקופיות 1–2', slide: 1 },
      { kind: 'text', text: ')' },
    ]);
  });

  it('a lone star stays text', () => {
    expect(parseInline('A* and h*')).toEqual([{ kind: 'text', text: 'A* and h*' }]);
  });
});
