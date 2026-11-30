import { Injectable, signal } from '@angular/core';
import { AgUiEvent } from './agui-client.service';
import { AgentUI } from './models/agent-ui.model';

export interface ChatMessage {
  id: string;
  role: 'advisor' | 'agent';
  content: string;
}

@Injectable({ providedIn: 'root' })
export class JourneyStateService {
  readonly events = signal<AgUiEvent[]>([]);
  readonly assistantText = signal<string[]>([]);
  readonly chatMessages = signal<ChatMessage[]>([]);
  readonly uiState = signal<AgentUI | null>(null);
  readonly busy = signal(false);
  readonly error = signal('');
  readonly pendingInterruptId = signal<string | null>(null);

  reset(): void {
    this.events.set([]);
    this.assistantText.set([]);
    this.chatMessages.set([]);
    this.uiState.set(null);
    this.pendingInterruptId.set(null);
    this.error.set('');
    this.busy.set(false);
  }

  addAdvisorMessage(content: string): void {
    if (!content.trim()) return;
    this.chatMessages.update(items => [
      ...items,
      { id: crypto.randomUUID(), role: 'advisor', content: content.trim() }
    ]);
  }

  recordEvent(event: AgUiEvent): void {
    this.events.update(items => [...items, event]);
  }

  applySnapshot(snapshot: Record<string, unknown> | undefined): void {
    const ui = snapshot?.['ui'];
    if (
      ui &&
      typeof ui === 'object' &&
      'widgetId' in ui &&
      'mode' in ui &&
      'title' in ui
    ) {
      this.uiState.set(ui as AgentUI);
    }
  }

  appendAssistantMessage(): void {
    this.assistantText.update(items => [...items, '']);
    this.chatMessages.update(items => [
      ...items,
      { id: crypto.randomUUID(), role: 'agent', content: '' }
    ]);
  }

  appendAssistantText(delta: string): void {
    this.assistantText.update(items => {
      const copy = [...items];
      if (copy.length === 0) copy.push(delta);
      else copy[copy.length - 1] = (copy[copy.length - 1] ?? '') + delta;
      return copy;
    });
    this.chatMessages.update(items => {
      const copy = [...items];
      const last = copy[copy.length - 1];
      if (last?.role === 'agent') {
        copy[copy.length - 1] = { ...last, content: last.content + delta };
      }
      return copy;
    });
  }

  setInterrupt(interruptId: string | null): void {
    this.pendingInterruptId.set(interruptId);
  }

  setError(message: string): void {
    this.error.set(message);
  }

  completionPercent(): number {
    const journey = this.uiState()?.journeyStatus;
    return journey?.totalCount
      ? Math.round((journey.completedCount / journey.totalCount) * 100)
      : 0;
  }
}
