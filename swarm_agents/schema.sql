CREATE TABLE IF NOT EXISTS agents (
  id TEXT PRIMARY KEY,
  capabilities TEXT,
  endpoint TEXT,
  last_seen INTEGER,
  born INTEGER,
  completed INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS tasks (
  id TEXT PRIMARY KEY,
  description TEXT,
  required_caps TEXT,
  context TEXT,
  status TEXT,
  assigned_to TEXT,
  created_at INTEGER,
  completed_at INTEGER,
  result TEXT
);
CREATE TABLE IF NOT EXISTS results (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  agent_id TEXT,
  task_id TEXT,
  result TEXT,
  ts INTEGER
);
CREATE INDEX IF NOT EXISTS idx_tasks_status ON tasks(status);
CREATE INDEX IF NOT EXISTS idx_results_agent ON results(agent_id);
CREATE INDEX IF NOT EXISTS idx_agents_seen ON agents(last_seen);
