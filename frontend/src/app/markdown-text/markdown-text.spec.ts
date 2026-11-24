import { TestBed } from '@angular/core/testing';

import { MarkdownText } from './markdown-text';

function render(text: string): HTMLElement {
  const fixture = TestBed.createComponent(MarkdownText);
  fixture.componentRef.setInput('text', text);
  fixture.detectChanges();
  return fixture.nativeElement;
}

describe('MarkdownText', () => {
  it('renders headings, bold, code and lists', () => {
    const el = render('## Part 1\n\nIt is **admissible** with `h*`.\n\n- a\n- b\n\n1. one');

    expect(el.querySelector('h2')?.textContent).toBe('Part 1');
    expect(el.querySelector('p strong')?.textContent).toBe('admissible');
    expect(el.querySelector('p code')?.textContent).toBe('h*');
    expect(el.querySelectorAll('ul li').length).toBe(2);
    expect(el.querySelectorAll('ol li').length).toBe(1);
  });

  it('keeps spaces around bold text', () => {
    expect(render('a **b** c').querySelector('p')?.textContent).toBe('a b c');
  });

  it('shows HTML in the text as plain text, never as elements', () => {
    const el = render('<script>alert(1)</script> and <b>x</b>');

    expect(el.querySelector('script')).toBeNull();
    expect(el.querySelector('b')).toBeNull();
    expect(el.textContent).toContain('<script>alert(1)</script>');
  });
});
