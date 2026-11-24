import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';

import { ChatPage } from './chat-page';

describe('ChatPage', () => {
  it('says the chat is coming soon, with the question box disabled', () => {
    TestBed.configureTestingModule({ providers: [provideRouter([])] });
    const fixture = TestBed.createComponent(ChatPage);
    fixture.componentRef.setInput('id', 'abc');
    fixture.detectChanges();
    const el: HTMLElement = fixture.nativeElement;

    expect(el.querySelector('.soon')?.textContent).toContain('Coming soon');
    expect((el.querySelector('.ask input') as HTMLInputElement).disabled).toBe(true);
    expect(el.querySelector('app-deck-tabs')).not.toBeNull();
  });
});
