import { CommonModule } from '@angular/common';
import { Component, EventEmitter, Input, Output } from '@angular/core';
import { AgentUI } from '../models/agent-ui.model';

@Component({
  selector: 'app-account-summary-widget',
  standalone: true,
  imports: [CommonModule],
  template: `
    <section class="widget-card">
      <div class="eyebrow">APPLICATION SUMMARY</div>
      <h2>{{ ui.title }}</h2>
      <p *ngIf="ui.description">{{ ui.description }}</p>
      <div class="review-accordions" *ngIf="reviewSections().length">
        <details class="review-section" *ngFor="let section of reviewSections()">
          <summary>
            <span class="review-section-title">{{ section.label }}</span>
            <span class="review-section-status"
                  [class.review-complete]="section.status === 'COMPLETED'"
                  [class.review-incomplete]="section.status === 'ACTION_REQUIRED'">
              {{ section.status.replace('_', ' ') }}
            </span>
          </summary>
          <div class="review-fields">
            <div class="summary-row" *ngFor="let item of section.fields"
                 [class.missing-field]="item.missing">
              <span>{{ item.label }} <em *ngIf="item.required">Required</em></span>
              <strong>{{ item.value }}</strong>
            </div>
          </div>
        </details>
      </div>
      <div class="approval-actions" *ngIf="ui.approvalRequired">
        <button class="approve" type="button" (click)="approve()">Approve &amp; create draft</button>
        <button class="reject" type="button" (click)="reject()">Deny application</button>
        <button class="request-change" type="button" (click)="requestChanges()">Request changes</button>
        <p class="approval-note">A draft is created only after you confirm. Rejecting creates no draft.</p>
      </div>
    </section>
  `,
  styles: [`
    .widget-card { display: grid; gap: 8px; }
    .eyebrow { font-size: 10px; letter-spacing: .08em; color: #64748b; }
    h2, p { margin: 0; }
    h2 { font-size: 18px; }
    .widget-card > p { font-size: 12px; line-height: 1.4; color: #64748b; }
    .summary-row { display: flex; justify-content: space-between; gap: 12px; padding: 7px 0; border-bottom: 1px solid #e2e8f0; font-size: 12px; }
    .summary-row span { color: #64748b; }
    .summary-row strong { text-align: right; overflow-wrap:anywhere; }
    .review-accordions { display:grid; gap:6px; }
    .review-section { border:1px solid #dce4ec; border-radius:9px; padding:0 11px; }
    .review-section summary { display:flex; align-items:center; justify-content:space-between; gap:10px; padding:9px 0; list-style:none; }
    .review-section summary::-webkit-details-marker { display:none; }
    .review-section summary::after { content:'+'; color:#24598f; font-size:16px; font-weight:700; }
    .review-section[open] summary::after { content:'−'; }
    .review-section-title { font-size:12px; font-weight:700; color:#182230; }
    .review-section-status { margin-left:auto; font-size:9px; font-weight:800; letter-spacing:.04em; color:#64748b; }
    .review-complete { color:#13764f; }
    .review-incomplete { color:#985b0c; }
    .review-fields { padding:0 0 7px; }
    .missing-field { background:#fff8e8; }
    .missing-field strong { color:#985b0c; }
    .summary-row em { display:inline-block; margin-left:5px; color:#985b0c; font-size:8px; font-style:normal; text-transform:uppercase; }
    .approval-actions {
      position:sticky; bottom:-12px; z-index:3;
      display:flex; flex-wrap:wrap; align-items:center; gap:6px;
      margin:0 -5px; padding:8px 5px 3px;
      border-top:1px solid #e2e8f0; background:rgba(255,255,255,.99);
      box-shadow:0 -5px 10px rgba(24,42,64,.035);
    }
    .approval-actions button { padding: 8px 10px; border: 0; border-radius: 7px; cursor: pointer; font: inherit; font-size: 11px; font-weight: 650; white-space:nowrap; }
    .approve { background: #166534; color: white; }
    .reject { background: #e2e8f0; color: #1e293b; }
    .request-change { background:#edf4fa; color:#285b8d; }
    .approval-note { flex-basis: 100%; color: #64748b; font-size: 10px; line-height:1.25; }
  `]
})
export class AccountSummaryComponent {
  @Input({ required: true }) ui!: AgentUI;
  @Output() submit = new EventEmitter<Record<string, unknown>>();

  approve(): void {
    this.submit.emit({ __approvalAction: 'APPROVE' });
  }

  reject(): void {
    this.submit.emit({ __approvalAction: 'REJECT' });
  }

  requestChanges(): void {
    this.submit.emit({ __approvalAction: 'REQUEST_CHANGES' });
  }

  reviewSections(): Array<{
    id: string;
    label: string;
    status: string;
    fields: Array<{ label: string; value: string; required?: boolean; missing?: boolean }>;
  }> {
    const value = this.ui.data?.['reviewSections'];
    return Array.isArray(value) ? value as Array<{
      id: string;
      label: string;
      status: string;
      fields: Array<{ label: string; value: string; required?: boolean; missing?: boolean }>;
    }> : [];
  }

  entries(): Array<{ label: string; value: string }> {
    return Object.entries(this.ui.data ?? {})
      .filter(([key, value]) => key !== 'reviewSections' && (value === null || typeof value !== 'object'))
      .map(([key, value]) => ({
        label: key.replace(/([A-Z])/g, ' $1').replace(/^./, c => c.toUpperCase()),
        value: value === null || value === undefined ? '—' : String(value)
      }));
  }
}
