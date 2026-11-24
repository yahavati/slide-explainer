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

  it('with links on, "slide 4" is a link that emits 4', () => {
    const fixture = TestBed.createComponent(MarkdownText);
    fixture.componentRef.setInput('text', 'As on slide 4.');
    fixture.componentRef.setInput('links', true);
    fixture.detectChanges();
    let clicked: number | undefined;
    fixture.componentInstance.slide.subscribe((n) => (clicked = n));

    (fixture.nativeElement.querySelector('a.slide-link') as HTMLAnchorElement).click();

    expect(clicked).toBe(4);
  });

  it('without links, "slide 4" is plain text', () => {
    const el = render('As on slide 4.');

    expect(el.querySelector('a')).toBeNull();
    expect(el.textContent).toBe('As on slide 4.');
  });

  it('shows HTML in the text as plain text, never as elements', () => {
    const el = render('<script>alert(1)</script> and <b>x</b>');

    expect(el.querySelector('script')).toBeNull();
    expect(el.querySelector('b')).toBeNull();
    expect(el.textContent).toContain('<script>alert(1)</script>');
  });
});
