import { CommonModule } from '@angular/common';
import { Component } from '@angular/core';
import { AccountOpeningAgentComponent } from './account-opening-agent.component';
import { JourneyStateService } from './journey-state.service';

@Component({
  selector: 'app-advisor-workspace',
  standalone: true,
  imports: [CommonModule, AccountOpeningAgentComponent],
  templateUrl: './advisor-workspace.component.html'
})
export class AdvisorWorkspaceComponent {
  readonly uiState = this.journey.uiState;
  readonly busy = this.journey.busy;
  readonly error = this.journey.error;

  constructor(private readonly journey: JourneyStateService) {}

  get applicationData(): Record<string, unknown> {
    return this.uiState()?.data ?? {};
  }

  get journeyStatus() {
    return this.uiState()?.journeyStatus ?? null;
  }

  get sectionCount(): number {
    return this.journeyStatus?.totalCount ?? 0;
  }

  get completedCount(): number {
    return this.journeyStatus?.completedCount ?? 0;
  }
}
