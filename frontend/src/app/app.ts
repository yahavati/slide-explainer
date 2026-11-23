import { Component } from '@angular/core';
import { RouterOutlet } from '@angular/router';

/** The root component: shows whichever screen the current URL points to (app.routes.ts). */
@Component({
  selector: 'app-root',
  imports: [RouterOutlet],
  template: `<router-outlet />`,
  styleUrl: './app.css',
})
export class App {}
