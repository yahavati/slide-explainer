import { Component } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { RouterTestingHarness } from '@angular/router/testing';

import { DeckTabs } from './deck-tabs';

describe('DeckTabs', () => {
  it('links to summary, quiz and chat', () => {
    TestBed.configureTestingModule({ providers: [provideRouter([])] });
    const fixture = TestBed.createComponent(DeckTabs);
    fixture.componentRef.setInput('id', 'abc');
    fixture.detectChanges();
    const links = [...fixture.nativeElement.querySelectorAll('a')] as HTMLAnchorElement[];

    expect(links.map((a) => a.textContent?.trim())).toEqual(['Summary', 'Quiz', 'Chat']);
    expect(links.map((a) => a.getAttribute('href'))).toEqual([
      '/deck/abc/summary',
      '/deck/abc/quiz',
      '/deck/abc/chat',
    ]);
  });

  it('highlights the link of the page on screen', async () => {
    // A tiny app: the tabs plus a route for the quiz URL, so the router really is on it.
    @Component({ imports: [DeckTabs], template: '<app-deck-tabs id="abc" />' })
    class Host {}
    TestBed.configureTestingModule({
      providers: [provideRouter([{ path: 'deck/:id/:page', component: Host }])],
    });
    const harness = await RouterTestingHarness.create();
    await harness.navigateByUrl('/deck/abc/quiz');
    const active = harness.routeNativeElement?.querySelectorAll('a.active');

    expect(active?.length).toBe(1);
    expect(active?.[0].textContent?.trim()).toBe('Quiz');
    expect(active?.[0].getAttribute('aria-current')).toBe('page');
  });
});
