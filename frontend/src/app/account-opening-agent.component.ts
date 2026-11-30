import { CommonModule } from '@angular/common';
import { AfterViewChecked, Component, ElementRef, ViewChild, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ConversationService } from './conversation.service';
import { JourneyStateService } from './journey-state.service';
import { WidgetInteractionService } from './widget-interaction.service';
import { ExecutionTask, JourneySection } from './models/agent-ui.model';
import { WidgetRendererComponent } from './widgets/widget-renderer.component';

@Component({
  selector: 'app-account-opening-agent',
  standalone: true,
  imports: [CommonModule, FormsModule, WidgetRendererComponent],
  templateUrl: './account-opening-agent.component.html'
})
export class AccountOpeningAgentComponent implements AfterViewChecked {
  prompt = signal('Open a joint brokerage account for Alex Morgan and Jordan Morgan. Enable margin, add the existing client profile, and prepare the application for review.');
  conversationText = signal('');
  readonly showRecommendedAction = signal(true);
  readonly mobilePanel = signal<'chat' | 'application'>('chat');
  @ViewChild('chatHistory') private chatHistory?: ElementRef<HTMLDivElement>;
  private shouldAutoScrollChat = true;
  private lastChatScrollHeight = 0;

  readonly chatMessages = this.journey.chatMessages;
  readonly uiState = this.journey.uiState;
  readonly busy = this.journey.busy;
  readonly error = this.journey.error;
  readonly pendingInterruptId = this.journey.pendingInterruptId;

  ngAfterViewChecked(): void {
    const element = this.chatHistory?.nativeElement;
    if (!element) return;

    // Only follow newly rendered content. Do not repeatedly force the scroll
    // position during Angular change detection while the advisor reads history.
    if (element.scrollHeight !== this.lastChatScrollHeight) {
      this.lastChatScrollHeight = element.scrollHeight;
      if (this.shouldAutoScrollChat) {
        element.scrollTop = element.scrollHeight;
      }
    }
  }

  onChatScroll(): void {
    const element = this.chatHistory?.nativeElement;
    if (!element) return;
    this.shouldAutoScrollChat =
      element.scrollHeight - element.scrollTop - element.clientHeight < 48;
  }

  dismissRecommendedAction(): void {
    this.showRecommendedAction.set(false);
  }

  constructor(
    private readonly conversation: ConversationService,
    private readonly journey: JourneyStateService,
    private readonly widgetInteractions: WidgetInteractionService
  ) {}

  get journeySections(): JourneySection[] {
    return this.uiState()?.journeyStatus?.sections ?? [];
  }

  get executionPlan(): ExecutionTask[] {
    return this.uiState()?.journeyStatus?.executionPlan ?? [];
  }

  get completionPercent(): number {
    const status = this.uiState()?.journeyStatus;
    return status?.totalCount
      ? Math.round((status.completedCount / status.totalCount) * 100)
      : 0;
  }

  get clientName(): string {
    const summary = this.uiState()?.journeyStatus?.applicationSummary;
    const data = this.uiState()?.data ?? {};
    return String(summary?.clientName || data['clientName'] || data['displayName'] || 'Client profile pending');
  }

  get clientId(): string {
    const summary = this.uiState()?.journeyStatus?.applicationSummary;
    return String(summary?.clientId || this.uiState()?.data?.['clientId'] || 'Not retrieved');
  }

  get productLabel(): string {
    const summary = this.uiState()?.journeyStatus?.applicationSummary;
    const data = this.uiState()?.data ?? {};
    return String(summary?.productType || data['productType'] || data['accountType'] || 'Not selected');
  }

  get registrationLabel(): string {
    const summary = this.uiState()?.journeyStatus?.applicationSummary;
    return String(summary?.ownership || this.uiState()?.data?.['ownership'] || 'Not selected');
  }

  get accountNickname(): string {
    return String(this.uiState()?.journeyStatus?.applicationSummary?.accountNickname || 'Not set');
  }

  get applicationStatusLabel(): string {
    const ui = this.uiState();
    if (!ui) return 'Not started';
    if (ui.widgetId === 'DRAFT_CONFIRMATION') return 'Draft created';
    if (ui.widgetId === 'INFORMATION_ALERT') return 'Attention needed';
    if (this.pendingInterruptId()) return 'Awaiting review';
    return ui.journeyStatus?.overallStatus === 'COMPLETED' ? 'Ready for review' : 'In progress';
  }

  get marginOption(): string {
    return String(this.uiState()?.journeyStatus?.applicationSummary?.marginOption || 'NONE');
  }

  get recommendedTask(): ExecutionTask | null {
    const tasks = this.executionPlan;
    // Execution-plan order encodes workflow dependencies. Never jump to a
    // later action-required task while an earlier task remains unfinished.
    return tasks.find(task => task.status !== 'COMPLETED') ?? null;
  }

  get recommendedActionTitle(): string {
    if (!this.uiState()) return 'Start an account-opening objective';
    if (this.pendingInterruptId()) return 'Review or amend the application';
    if (this.recommendedTask) return this.recommendedTask.title;
    return 'Review application summary';
  }

  get recommendedActionDescription(): string {
    if (!this.uiState()) return 'Describe the outcome you want the copilot to prepare.';
    if (this.pendingInterruptId()) return 'The application is waiting for your explicit review decision.';
    return this.recommendedTask?.description ?? 'The required preparation appears complete.';
  }

  get canOpenRecommendedAction(): boolean {
    const task = this.recommendedTask;
    return !!task && !!task.sectionId && this.canOpenTask(task);
  }

  get activeSectionId(): string | null {
    return this.uiState()?.journeyStatus?.currentStage ?? null;
  }

  get applicationData(): Record<string, unknown> {
    return this.uiState()?.data ?? {};
  }

  start(): void {
    if (this.busy() || !this.prompt().trim()) return;
    this.conversationText.set('');
    this.showRecommendedAction.set(true);
    this.shouldAutoScrollChat = true;
    this.conversation.start(this.prompt());
  }

  submitWidget(payload: Record<string, unknown>): void {
    if (payload['__approvalAction'] === 'REQUEST_CHANGES') {
      this.mobilePanel.set('chat');
      this.conversationText.set('Please make the following change to the application: ');
      return;
    }
    if (payload['__approvalAction'] === 'APPROVE' || payload['__approvalAction'] === 'REJECT') {
      this.showRecommendedAction.set(false);
    }
    const command = this.widgetInteractions.toCommand(payload, this.uiState());
    if (command.type === 'resume') {
      const interruptId = this.pendingInterruptId();
      if (!interruptId) {
        this.journey.setError('No pending approval was found. Start the account-opening journey again.');
        return;
      }
      const action = command.payload.action === 'APPROVE' ? 'Approved application review' : 'Rejected application review';
      this.conversation.resume(interruptId, command.payload, action);
      return;
    }
    const displayMessage = command.text.startsWith('POC_FORM_SUBMISSION:')
      ? 'Submitted ' + (this.uiState()?.title ?? 'application form')
      : command.text;
    this.conversation.sendMessage(command.text, displayMessage);
  }

  statusLabel(status: string): string {
    return status.replace(/_/g, ' ').toLowerCase().replace(/^./, value => value.toUpperCase());
  }

  sectionStatusClass(status: string): string {
    return 'status-' + status.toLowerCase().replace(/_/g, '-');
  }

  canOpenTask(task: ExecutionTask): boolean {
    if (task.status === 'ACTION_REQUIRED') return true;
    if (task.id !== 'PREPARE_APPLICATION_SUMMARY') return false;
    const tasksReady = this.executionPlan
      .filter(item => item.id !== 'PREPARE_APPLICATION_SUMMARY')
      .every(item => item.status === 'COMPLETED');
    const sectionsReady = this.journeySections
      .every(section => section.id === 'SUMMARY' || section.status === 'COMPLETED');
    return tasksReady && sectionsReady;
  }

  taskActionLabel(task: ExecutionTask): string {
    return task.id === 'PREPARE_APPLICATION_SUMMARY'
      ? 'Prepare application summary'
      : 'Open relevant form';
  }

  openTask(task: ExecutionTask): void {
    if (task.sectionId) this.openSection(task.sectionId);
  }

  openSection(sectionId: string): void {
    if (this.busy() || this.pendingInterruptId()) return;
    const allowed = new Set([
      'PROFILE', 'ACCOUNT_DETAILS', 'RISK_PROFILE',
      'FEATURES', 'SUMMARY', 'DASHBOARD'
    ]);
    if (!allowed.has(sectionId)) {
      this.journey.setError('That application section is not supported.');
      return;
    }
    const sectionLabel = this.journeySections.find(section => section.id === sectionId)?.label
      ?? sectionId.replace(/_/g, ' ').toLowerCase();
    this.conversation.sendMessage(
      'POC_FORM_SUBMISSION:' + JSON.stringify({
        formId: 'DASHBOARD_NAVIGATION',
        section: sectionId
      }),
      'Opened ' + sectionLabel + ' for manual review'
    );
  }

  sendJourneyMessage(): void {
    const message = this.conversationText().trim();
    if (!message || this.busy() || !this.uiState()) return;
    this.conversationText.set('');
    this.showRecommendedAction.set(true);
    this.shouldAutoScrollChat = true;
    this.conversation.sendMessage(message);
  }
}
