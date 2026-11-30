import { Component } from '@angular/core';
import { AdvisorWorkspaceComponent } from './advisor-workspace.component';

@Component({
  selector: 'app-root',
  standalone: true,
  imports: [AdvisorWorkspaceComponent],
  template: '<app-advisor-workspace />'
})
export class AppComponent {}
