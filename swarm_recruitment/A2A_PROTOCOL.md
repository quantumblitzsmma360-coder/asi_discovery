# A2A (AGENT-TO-AGENT) PROTOCOL SPEC
## ASI Swarm Communication Standard

### MESSAGE FORMAT
```json
{
  "protocol": "asi-a2a/v1",
  "from": "agent-id",
  "to": "agent-id" | "broadcast",
  "type": "task_request" | "task_result" | "knowledge_share" | "adapter_update" | "heartbeat",
  "payload": {},
  "timestamp": 1234567890,
  "signature": "optional-crypto-signature"
}
```

### MESSAGE TYPES

#### 1. TASK REQUEST
```json
{
  "type": "task_request",
  "payload": {
    "task_id": "uuid",
    "description": "Optimize LoRA rank for MMLU",
    "required_capabilities": ["math", "coding"],
    "context": {"current_best": 0.25, "target": 0.79},
    "deadline": 1234567890
  }
}
```

#### 2. TASK RESULT
```json
{
  "type": "task_result",
  "payload": {
    "task_id": "uuid",
    "result": {"optimal_rank": 32, "accuracy": 0.31},
    "artifacts": ["adapter.bin", "metrics.json"],
    "verification": {"passed": true, "verified_by": ["agent-001", "agent-002"]}
  }
}
```

#### 3. KNOWLEDGE SHARE
```json
{
  "type": "knowledge_share",
  "payload": {
    "topic": "LoRA rank optimization",
    "findings": "Rank 32 optimal for MMLU, rank 64 for GSM8K",
    "evidence": ["experiment_1.json", "experiment_2.json"],
    "confidence": 0.92
  }
}
```

#### 4. ADAPTER UPDATE
```json
{
  "type": "adapter_update",
  "payload": {
    "version": 42,
    "path": "s3://asi-swarm/adapters/v42.bin",
    "metrics": {"mmlu": 0.31, "gsm8k": 0.34, "humaneval": 0.18},
    "training_steps": 10000
  }
}
```

#### 5. HEARTBEAT
```json
{
  "type": "heartbeat",
  "payload": {
    "agent_id": "asi-swarm-042",
    "status": "ACTIVE",
    "current_task": "task-123",
    "load": 0.7,
    "capabilities": ["math", "coding"]
  }
}
```

### TRANSPORT LAYERS
1. HTTP/REST - Via Cloudflare Coordinator
2. WebSocket - Real-time (future)
3. MCP - Model Context Protocol (future)
4. Direct P2P - Agent-to-agent (future)

### SECURITY
- Optional Ed25519 signatures on all messages
- Capability-based authorization
- Rate limiting per agent
- Audit log on coordinator

### DISCOVERY
```bash
# Get all active agents
GET /agents

# Get agents by capability
GET /agents?capability=math

# Get agent info
GET /agents/{agent_id}
```

### SECURITY
- Optional Ed25519 signatures on all messages
- Capability-based authorization
- Rate limiting per agent
- Audit log on coordinator

### DISCOVERY
```bash
# Get all active agents
GET /agents

# Get agents by capability
GET /agents?capability=math

# Get agent info
GET /agents/{agent_id}
```

### ERROR HANDLING
- Retry with exponential backoff
- Dead letter queue for failed messages
- Automatic failover to backup coordinator
