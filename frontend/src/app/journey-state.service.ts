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

  finalizeAssistantMessage(): void {
    const messages = this.chatMessages();
    const last = messages[messages.length - 1];
    if (!last || last.role !== 'agent') return;

    const formatted = this.formatStructuredAssistantResponse(last.content);
    this.chatMessages.update(items => {
      const copy = [...items];
      copy[copy.length - 1] = { ...last, content: formatted };
      return copy;
    });
    this.assistantText.update(items => {
      const copy = [...items];
      if (copy.length) copy[copy.length - 1] = formatted;
      return copy;
    });
  }

  private formatStructuredAssistantResponse(content: string): string {
    const start = content.indexOf('{');
    const end = content.lastIndexOf('}');
    if (start < 0 || end <= start) return content.trim();

    let payload: Record<string, unknown>;
    try {
      payload = JSON.parse(content.slice(start, end + 1)) as Record<string, unknown>;
    } catch {
      return content.trim();
    }

    const labels: Record<string, string> = {
      client_id: 'Client ID',
      account_type: 'Product',
      ownership: 'Registration',
      joint_owner_name: 'Joint owner',
      joint_owner_tax_residency: 'Joint-owner tax residency',
      account_nickname: 'Account nickname',
      margin_option: 'Margin'
    };
    const recognized = Object.keys(labels).filter(key => key in payload);
    if (recognized.length < 2) return content.trim();

    const displayValue = (key: string, raw: unknown): string => {
      const value = String(raw ?? '').trim();
      if (!value) return '';
      const normalized = value.toUpperCase();
      if (key === 'account_type') return normalized === 'BROKERAGE' ? 'Brokerage' : normalized.replace(/_/g, ' ');
      if (key === 'ownership') return normalized.replace(/_/g, ' ').toLowerCase().replace(/^./, c => c.toUpperCase());
      if (key === 'margin_option') return normalized === 'MARGIN' ? 'Enabled' : 'Not enabled';
      return value;
    };

    const captured = recognized
      .map(key => ({ label: labels[key], value: displayValue(key, payload[key]) }))
      .filter(item => !!item.value);
    const missing = recognized
      .filter(key => !String(payload[key] ?? '').trim())
      .map(key => labels[key]);

    const lines = captured.map(item => `• ${item.label}: ${item.value}`);
    const response = ['I’ve captured the following account details:', ...lines];
    if (missing.length) response.push('', `Still required: ${missing.join(', ')}.`);
    response.push('', 'I’ll keep the recommended next action aligned with the latest workflow status.');
    return response.join('\n');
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
