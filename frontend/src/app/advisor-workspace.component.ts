import { Component } from '@angular/core';
import { AccountOpeningAgentComponent } from './account-opening-agent.component';

@Component({
  selector: 'app-advisor-workspace',
  standalone: true,
  imports: [AccountOpeningAgentComponent],
  templateUrl: './advisor-workspace.component.html'
})
export class AdvisorWorkspaceComponent {}
