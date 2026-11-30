export type AgentWidgetId =
  | 'JOINT_OWNER_FORM'
  | 'PROFILE_ASSESSMENT'
  | 'PROFILE_DATA_CAPTURE'
  | 'BENEFICIARY_CAPTURE'
  | 'PRODUCT_FEATURES_FORM'
  | 'APPLICATION_DASHBOARD'
  | 'APPLICATION_SUMMARY'
  | 'DRAFT_CONFIRMATION'
  | 'INFORMATION_ALERT';

export type AgentUiMode = 'FORM' | 'SUMMARY' | 'COMPLETE' | 'ALERT';
export type AgentFieldType = 'text' | 'number' | 'select' | 'date';

export interface AgentUIField {
  name: string;
  label: string;
  type: AgentFieldType;
  required?: boolean;
  placeholder?: string;
  options?: string[];
  defaultValue?: string;
}

export interface AgentUI {
  mode: AgentUiMode;
  widgetId: AgentWidgetId | string;
  title: string;
  description?: string;
  fields?: AgentUIField[];
  data?: Record<string, unknown>;
  approvalRequired?: boolean;
  journeyStatus?: JourneyStatus;
}

export interface AgentWidgetInstance {
  ui: AgentUI;
  submit?: import('@angular/core').EventEmitter<Record<string, unknown>>;
}

export type JourneyStageStatus =
  | 'COMPLETED'
  | 'ACTION_REQUIRED'
  | 'CONFIRMATION_REQUIRED'
  | 'IN_PROGRESS'
  | 'PENDING';

export interface JourneyStage {
  id: string;
  label: string;
  status: JourneyStageStatus;
  description?: string;
}

export interface JourneySection {
  id: string;
  label: string;
  status: JourneyStageStatus;
  description: string;
}

export interface ExecutionTask {
  id: string;
  title: string;
  status: JourneyStageStatus;
  description: string;
  sectionId?: string;
}

export interface ApplicationSummary {
  clientName: string;
  clientId: string;
  productType: string;
  ownership: string;
  accountNickname: string;
  marginOption: string;
}

export interface JourneyStatus {
  stages: JourneyStage[];
  currentStage: string | null;
  completedCount: number;
  totalCount: number;
  overallStatus: 'COMPLETED' | 'IN_PROGRESS';
  sections?: JourneySection[];
  executionPlan?: ExecutionTask[];
  applicationSummary?: ApplicationSummary;
}
