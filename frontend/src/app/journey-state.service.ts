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
  private snapshotState: Record<string, unknown> = {};

  reset(): void {
    this.events.set([]);
    this.assistantText.set([]);
    this.chatMessages.set([]);
    this.uiState.set(null);
    this.pendingInterruptId.set(null);
    this.snapshotState = {};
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
    if (!snapshot) return;
    this.snapshotState = snapshot;
    const ui = snapshot['ui'];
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

  applyStateDelta(delta: unknown): void {
    if (!Array.isArray(delta) || !delta.length) return;
    const next = JSON.parse(JSON.stringify(this.snapshotState)) as Record<string, unknown>;

    for (const patch of delta) {
      if (!patch || typeof patch !== 'object') continue;
      const operation = patch as { op?: string; path?: string; value?: unknown };
      if (!operation.path || !['add', 'replace', 'remove'].includes(operation.op ?? '')) continue;
      const segments = operation.path.split('/').slice(1).map(part =>
        part.replace(/~1/g, '/').replace(/~0/g, '~')
      );
      if (!segments.length) continue;

      let parent: any = next;
      for (let index = 0; index < segments.length - 1; index += 1) {
        const segment = segments[index];
        const key: string | number = Array.isArray(parent) ? Number(segment) : segment;
        if (parent[key] === undefined || parent[key] === null) {
          parent[key] = /^\d+$/.test(segments[index + 1]) ? [] : {};
        }
        parent = parent[key];
      }

      const leaf = segments[segments.length - 1];
      const key: string | number = Array.isArray(parent) ? (leaf === '-' ? parent.length : Number(leaf)) : leaf;
      if (operation.op === 'remove') {
        if (Array.isArray(parent) && typeof key === 'number') parent.splice(key, 1);
        else delete parent[key];
      } else if (Array.isArray(parent) && typeof key === 'number' && operation.op === 'add') {
        parent.splice(key, 0, operation.value);
      } else {
        parent[key] = operation.value;
      }
    }

    this.applySnapshot(next);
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
    const streamed = this.assistantText().at(-1) ?? '';
    const trimmed = streamed.trimStart();
    const isInternalExtraction = trimmed.startsWith('{')
      || trimmed.startsWith('Account Opening Copilot');

    this.chatMessages.update(items => {
      const copy = [...items];
      const last = copy[copy.length - 1];
      if (last?.role === 'agent') {
        copy[copy.length - 1] = {
          ...last,
          // Buffer structured extractor output; never flash it in the chat UI.
          content: isInternalExtraction ? '' : last.content + delta
        };
      }
      return copy;
    });
  }

  finalizeAssistantMessage(): void {
    const messages = this.chatMessages();
    const rawAssistantMessages = this.assistantText();
    const lastAdvisorIndex = messages.map(item => item.role).lastIndexOf('advisor');
    const visible: ChatMessage[] = [];
    const extracted: Record<string, unknown> = {};
    let suppressedCount = 0;
    let hasNaturalReply = false;
    let assistantIndex = 0;

    messages.forEach((message, index) => {
      if (message.role !== 'agent') {
        visible.push(message);
        return;
      }

      // Keep the raw assistant stream aligned with agent messages across turns.
      const rawContent = rawAssistantMessages[assistantIndex] ?? message.content;
      assistantIndex += 1;
      if (index <= lastAdvisorIndex) {
        visible.push(message);
        return;
      }
      const payload = this.readStructuredExtraction(rawContent)
        ?? this.readStructuredExtraction(message.content);
      if (payload) {
        Object.assign(extracted, payload);
        suppressedCount += 1;
        return;
      }

      const content = message.content.trim();
      // Drop empty placeholders and extractor headers that had no payload.
      if (content && content !== 'Account Opening Copilot') {
        visible.push({ ...message, content });
        hasNaturalReply = true;
      }
    });

    if (suppressedCount > 0) {
      if (!hasNaturalReply) {
        visible.push({
          id: crypto.randomUUID(),
          role: 'agent',
          content: this.buildAdvisorSummary(extracted)
        });
      }
    }

    this.chatMessages.set(visible);
    this.assistantText.set(
      visible.filter(message => message.role === 'agent').map(message => message.content)
    );
  }

  private readStructuredExtraction(content: string): Record<string, unknown> | null {
    const start = content.indexOf('{');
    const end = content.lastIndexOf('}');
    if (start < 0 || end <= start) return null;

    try {
      const payload = JSON.parse(content.slice(start, end + 1)) as Record<string, unknown>;
      if (!payload || typeof payload !== 'object' || Array.isArray(payload)) return null;
      const keys = Object.keys(payload);
      const knownExtractionKeys = [
        'client_id', 'account_type', 'ownership', 'joint_owner_name',
        'joint_owner_tax_residency', 'account_nickname', 'margin_option',
        'investmentObjectives', 'investmentTimeHorizon', 'liquidityNeeds',
        'riskTolerance'
      ];
      const known = keys.filter(key => knownExtractionKeys.includes(key)).length;
      const stringValues = keys.every(key => typeof payload[key] === 'string');
      // Structured extractor responses use flat string-only objects, including
      // dynamic product-feature schemas whose field names vary by product.
      return (known >= 2 || (keys.length >= 3 && stringValues)) ? payload : null;
    } catch {
      return null;
    }
  }

  private buildAdvisorSummary(extracted: Record<string, unknown>): string {
    const value = (key: string): string => String(extracted[key] ?? '').trim();
    const details: string[] = [];
    const product = value('account_type');
    const ownership = value('ownership');
    const owner = value('joint_owner_name');
    const margin = value('margin_option');

    if (ownership) details.push(ownership.replace(/_/g, ' ').toLowerCase());
    if (product) details.push(product === 'BROKERAGE' ? 'brokerage' : product.replace(/_/g, ' ').toLowerCase());
    const accountDescription = details.length ? details.join(' ') + ' account' : 'account';
    let response = `I’ve captured your request for a ${accountDescription}`;
    if (owner) response += ` with ${owner} as the joint owner`;
    if (margin) response += margin === 'MARGIN' ? ', with margin enabled' : ', without margin';
    response += '.';

    const capturedRisk = [
      ['investmentObjectives', 'investment objectives'],
      ['investmentTimeHorizon', 'investment time horizon'],
      ['liquidityNeeds', 'liquidity needs'],
      ['riskTolerance', 'risk tolerance']
    ].filter(([key]) => value(key));

    if (capturedRisk.length) {
      response += ' I’ve also captured the stated risk-profile details: ' +
        capturedRisk.map(([key, label]) => `${label}: ${value(key)}`).join('; ') + '.';
    }

    const status = this.uiState()?.journeyStatus;
    const executionPlan = status?.executionPlan ?? [];
    // Surface the concrete missing joint-owner requirement instead of the
    // broader account-configuration task when residency is still outstanding.
    const jointOwnerTask = executionPlan.find(
      task => task.id === 'CAPTURE_JOINT_OWNER' && task.status === 'ACTION_REQUIRED'
    );
    const nextTask = jointOwnerTask
      ?? executionPlan.find(task => task.status !== 'COMPLETED');
    if (nextTask) {
      response += ` Next recommended action: ${nextTask.title}. ${nextTask.description}`;
    } else {
      response += ' The application workspace has been refreshed with the latest workflow status.';
    }
    return response;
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
