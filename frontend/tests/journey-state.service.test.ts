import test from 'node:test';
import assert from 'node:assert/strict';
import { JourneyStateService } from '../src/app/journey-state.service';

test('starts with an empty journey state', () => {
  const state = new JourneyStateService();
  assert.deepEqual(state.events(), []);
  assert.deepEqual(state.assistantText(), []);
  assert.deepEqual(state.chatMessages(), []);
  assert.equal(state.uiState(), null);
  assert.equal(state.busy(), false);
  assert.equal(state.error(), '');
  assert.equal(state.pendingInterruptId(), null);
});

test('records events and applies a valid UI snapshot', () => {
  const state = new JourneyStateService();
  const event = { type: 'STATE_SNAPSHOT', snapshot: {} };
  state.recordEvent(event);
  state.applySnapshot({
    ui: { widgetId: 'ACCOUNT_SETUP_FORM', mode: 'FORM', title: 'Account setup' }
  });
  assert.deepEqual(state.events(), [event]);
  assert.equal(state.uiState()?.title, 'Account setup');
});

test('ignores malformed or missing UI snapshots', () => {
  const state = new JourneyStateService();
  state.applySnapshot(undefined);
  state.applySnapshot({ ui: { widgetId: 'ONLY_ID' } });
  assert.equal(state.uiState(), null);
});

test('applies AG-UI state deltas and refreshes the recommended execution task', () => {
  const state = new JourneyStateService();
  state.applySnapshot({
    ui: {
      widgetId: 'APPLICATION_DASHBOARD',
      mode: 'SUMMARY',
      title: 'Workspace',
      journeyStatus: {
        executionPlan: [{
          id: 'CAPTURE_PROFILE',
          title: 'Confirm client profile',
          status: 'ACTION_REQUIRED',
          description: 'Confirm the retrieved profile.'
        }]
      }
    }
  });

  state.applyStateDelta([{
    op: 'replace',
    path: '/ui/journeyStatus/executionPlan/0/title',
    value: 'Complete risk assessment'
  }, {
    op: 'replace',
    path: '/ui/journeyStatus/executionPlan/0/description',
    value: 'Provide the client-stated risk details.'
  }]);

  assert.equal(state.uiState()?.journeyStatus?.executionPlan?.[0]?.title, 'Complete risk assessment');
  assert.equal(state.uiState()?.journeyStatus?.executionPlan?.[0]?.description, 'Provide the client-stated risk details.');
});

test('accumulates streamed assistant text in the current message', () => {
  const state = new JourneyStateService();
  state.appendAssistantMessage();
  state.appendAssistantText('Hello ');
  state.appendAssistantText('world');
  state.appendAssistantMessage();
  state.appendAssistantText('Next');
  assert.deepEqual(state.assistantText(), ['Hello world', 'Next']);
});

test('keeps advisor prompts and streamed agent responses in chat history', () => {
  const state = new JourneyStateService();
  state.addAdvisorMessage('Open a joint brokerage account');
  state.appendAssistantMessage();
  state.appendAssistantText('I will retrieve ');
  state.appendAssistantText('the client profile.');

  assert.deepEqual(
    state.chatMessages().map(message => [message.role, message.content]),
    [
      ['advisor', 'Open a joint brokerage account'],
      ['agent', 'I will retrieve the client profile.']
    ]
  );
});

test('suppresses account, risk and product extraction JSON into one advisor-friendly response', () => {
  const state = new JourneyStateService();
  state.addAdvisorMessage('Open a joint brokerage account for Alex Morgan and Jordan Morgan. Enable margin.');
  state.appendAssistantMessage();
  state.appendAssistantText('Account Opening Copilot\\n{ "client_id": "", "account_type": "BROKERAGE", "ownership": "JOINT", "joint_owner_name": "Alex Morgan", "joint_owner_tax_residency": "", "account_nickname": "", "margin_option": "MARGIN" }');
  state.appendAssistantMessage();
  state.appendAssistantText('{"investmentObjectives":"","investmentTimeHorizon":"","liquidityNeeds":"","riskTolerance":""}');
  state.appendAssistantMessage();
  state.appendAssistantText('{"cashSweepVehicle":"","linkedBankingAccount":"","optionsTradingElection":"","mutualFundsTaxLotMethod":"","otherSecuritiesTaxLotMethod":""}');
  state.applySnapshot({
    ui: {
      widgetId: 'APPLICATION_DASHBOARD',
      mode: 'SUMMARY',
      title: 'Workspace',
      journeyStatus: {
        executionPlan: [{
          id: 'CAPTURE_JOINT_OWNER',
          title: 'Capture joint-owner information',
          status: 'ACTION_REQUIRED',
          description: 'Joint-owner tax residency is required.',
          sectionId: 'ACCOUNT_DETAILS'
        }]
      }
    }
  });
  state.finalizeAssistantMessage();

  const messages = state.chatMessages();
  assert.equal(messages.length, 2);
  const response = messages[1].content;
  assert.match(response, /joint brokerage account/);
  assert.match(response, /Alex Morgan/);
  assert.match(response, /margin enabled/);
  assert.match(response, /Next recommended action: Capture joint-owner information/);
  assert.doesNotMatch(response, /"account_type"|investmentObjectives|cashSweepVehicle/);
});

test('calculates completion percentage and safely handles an empty journey', () => {
  const state = new JourneyStateService();
  assert.equal(state.completionPercent(), 0);
  state.applySnapshot({
    ui: {
      widgetId: 'APPLICATION_DASHBOARD',
      mode: 'SUMMARY',
      title: 'Progress',
      journeyStatus: { completedCount: 2, totalCount: 5 }
    }
  });
  assert.equal(state.completionPercent(), 40);
});

test('reset clears state, errors, interrupts and busy status', () => {
  const state = new JourneyStateService();
  state.recordEvent({ type: 'RUN_ERROR' });
  state.appendAssistantText('partial');
  state.setInterrupt('interrupt-1');
  state.setError('failed');
  state.busy.set(true);
  state.reset();
  assert.deepEqual(state.events(), []);
  assert.deepEqual(state.assistantText(), []);
  assert.deepEqual(state.chatMessages(), []);
  assert.equal(state.pendingInterruptId(), null);
  assert.equal(state.error(), '');
  assert.equal(state.busy(), false);
});
