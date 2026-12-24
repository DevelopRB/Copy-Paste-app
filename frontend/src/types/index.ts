export type Role = "admin" | "operator";

export interface User {
  id: string;
  username: string;
  full_name: string;
  role: Role;
  is_active: boolean;
  must_change_password: boolean;
}

export interface EventRow {
  id: string;
  file_id: string | null;
  agent_id: string | null;
  event_type: string;
  file_name: string;
  file_path: string;
  previous_path: string | null;
  previous_name: string | null;
  printer_name: string;
  folder_path: string;
  employee_username: string;
  computer_name: string;
  file_size: number | null;
  file_type: string | null;
  sha256: string | null;
  previous_sha256: string | null;
  detected_at: string;
  copy_completed_at: string | null;
  server_received_at: string;
  timestamp_source: string;
  monitoring_reliable: boolean;
  status_after: string;
  notes: string | null;
  upload_delay_seconds: number | null;
  record_class: string;
}

export interface EventPage {
  items: EventRow[];
  total: number;
  page: number;
  page_size: number;
}

export interface Summary {
  total_files: number;
  files_added: number;
  files_modified: number;
  files_deleted: number;
  active_agents: number;
  monitored_folders: number;
  range_start: string;
  range_end: string;
}

export interface ActivityPoint {
  date: string;
  added: number;
  modified: number;
  deleted: number;
}

export interface PrinterActivity {
  printer_name: string;
  added: number;
  modified: number;
  deleted: number;
  total: number;
}

export interface Agent {
  id: string;
  computer_name: string;
  windows_username: string;
  ip_address: string | null;
  version: string;
  last_heartbeat_at: string | null;
  last_sync_at: string | null;
  last_error: string | null;
  queue_depth: number;
  monitored_folder_count: number;
  connection_status: string;
  folder_count: number;
  created_at: string;
}

export interface DashboardActivity {
  series: ActivityPoint[];
  printers: PrinterActivity[];
  agents: { connected: number; disconnected: number; agents: Agent[] };
}

export interface Facets {
  printers: string[];
  employees: string[];
  computers: string[];
  file_types: string[];
  activities: string[];
  statuses: string[];
}

export interface TimelineEntry {
  event_id: string;
  label: string;
  occurred_at: string;
  event_type: string;
  sha256: string | null;
  file_size: number | null;
  timestamp_source: string;
  monitoring_reliable: boolean;
  record_class: string;
  notes: string | null;
  upload_delay_seconds: number | null;
}

export interface TrackedFile {
  id: string;
  file_name: string;
  current_path: string;
  printer_name: string;
  folder_path: string;
  employee_username: string;
  computer_name: string;
  file_size: number | null;
  file_type: string | null;
  sha256: string | null;
  status: string;
  first_detected_at: string | null;
  last_event_at: string | null;
  agent_id: string | null;
}

export interface History {
  file: TrackedFile;
  timeline: TimelineEntry[];
}

export interface Printer {
  id: string;
  name: string;
  description: string;
  is_active: boolean;
  folder_count: number;
  created_at: string;
}

export interface Folder {
  id: string;
  printer_id: string | null;
  printer_name: string;
  agent_id: string | null;
  agent_computer: string;
  agent_username: string;
  path: string;
  recursive: boolean;
  enabled: boolean;
  suppressed: boolean;
  path_available: boolean | null;
  connection_status: string;
}

export interface NasLocation {
  id: string;
  name: string;
  unc_path: string;
  enabled: boolean;
  status: string;
  scan_interval_seconds: number;
  stable_seconds: number;
  baseline_completed: boolean;
  notifications_active?: boolean;
  folder_count: number;
  file_count: number;
  checked_folders: number;
  last_scan_at: string | null;
  last_success_at: string | null;
  disconnected_at: string | null;
  reconnected_at: string | null;
  last_error: string;
}

export interface NasSummary {
  locations: number;
  connected: number;
  disconnected: number;
  scanning: number;
  folders: number;
  files: number;
  files_added_today: number;
  files_deleted_today: number;
  permission_errors: number;
  inaccessible_folders: number;
}

export interface NasHealthLocation {
  id: string;
  name: string;
  status: string;
  last_success_at: string | null;
  last_scan_at: string | null;
  notifications_active: boolean;
}

export interface NasHealth {
  service_status: string;
  last_heartbeat_at: string | null;
  last_db_write_at: string | null;
  last_reconciliation_at: string | null;
  pending_queue_count: number;
  connected: number;
  disconnected: number;
  monitoring_mode: string;
  process_id: number | null;
  detail: string;
  locations: NasHealthLocation[];
}

export interface NasAccessIssue {
  id: string;
  nas_id: string;
  nas_name: string;
  full_path: string;
  kind: string;
  message: string;
  recorded_at: string;
}

export interface NasEvent {
  id: string;
  nas_id: string;
  node_id: string | null;
  nas_name: string;
  event_type: string;
  file_name: string;
  extension: string;
  relative_path: string;
  full_path: string;
  previous_path: string | null;
  is_directory: boolean;
  file_size: number | null;
  sha256: string | null;
  previous_sha256: string | null;
  detected_at: string;
  copy_completed_at: string | null;
  server_received_at: string;
  event_source: string;
  monitoring_reliable: boolean;
  verification_status: string;
  host_name: string;
  host_user: string;
  notes: string;
}

export interface NasEventPage {
  items: NasEvent[];
  total: number;
  page: number;
  page_size: number;
}

export interface AttributedNasEvent {
  id: string;
  nas_id: string;
  node_id: string | null;
  nas_name: string;
  event_type: string;
  file_name: string;
  relative_path: string;
  full_path: string;
  file_size: number | null;
  detected_at: string;
  verification_status: string;
  monitoring_computer: string;
  monitoring_user: string;
  nas_server: string;
  employee_name: string;
  windows_username: string;
  domain: string;
  sid: string;
  source_computer: string;
  source_ip: string;
  attribution_status: string;
  attribution_notes: string;
  audit_time: string | null;
}

export interface AttributedNasEventPage {
  items: AttributedNasEvent[];
  total: number;
  page: number;
  page_size: number;
}

export interface EmployeeRecord {
  id: string;
  employee_name: string;
  windows_username: string;
  domain: string;
  sid: string;
  department: string;
  active: boolean;
}

export interface AuditServerStatus {
  id: string;
  name: string;
  enabled: boolean;
  last_success_at: string | null;
  last_error: string;
  gap_detected: boolean;
  log_cleared_at: string | null;
}

export interface NasNode {
  id: string;
  nas_id: string;
  parent_id: string | null;
  name: string;
  relative_path: string;
  full_path: string;
  is_directory: boolean;
  extension: string;
  size: number | null;
  status: string;
  available: boolean;
  last_activity: string;
  first_seen_at: string;
  last_seen_at: string | null;
  sha256: string | null;
}

export interface NasNodePage {
  items: NasNode[];
  total: number;
  page: number;
  page_size: number;
}

export interface NasTimelineItem {
  at: string;
  text: string;
  event_type: string;
  event_source: string;
  verification_status: string;
  reconstructed: boolean;
}

export interface NasFileHistory {
  node: NasNode;
  nas_name: string;
  ancestors: NasNode[];
  timeline: NasTimelineItem[];
  events: NasEvent[];
}

export interface AuditRow {
  id: string;
  username: string;
  action: string;
  entity_type: string;
  entity_id: string;
  details: Record<string, unknown>;
  created_at: string;
}
