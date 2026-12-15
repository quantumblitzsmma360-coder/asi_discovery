#!/bin/bash
# ASI SWARM - MASS DEPLOYMENT SCRIPT
# Run this to deploy swarm agents across ALL platforms

set -e

echo "ASI SWARM - MASS DEPLOYMENT"
echo "================================"

# Configuration
GH_TOKEN="${GH_TOKEN:-}"
HF_TOKEN="${HF_TOKEN:-}"
KAGGLE_USERNAME="${KAGGLE_USERNAME:-}"
KAGGLE_KEY="${KAGGLE_KEY:-}"

echo "Checking prerequisites..."

# 1. CLOUDFLARE COORDINATOR (already deployed)
echo "Cloudflare Coordinator: https://asi-swarm-coordinator.23m229.workers.dev"
curl -s https://asi-swarm-coordinator.23m229.workers.dev/status | jq .

# 2. GITHUB ACTIONS SWARM
if [ -n "$GH_TOKEN" ]; then
    echo "Deploying GitHub Actions Swarm (100 agents)..."
    gh workflow run asi_swarm.yml -f swarm_size=100 --repo quantumblitzsmma360-coder/asi_discovery
    echo "GitHub Actions swarm triggered (100 agents)"
else
    echo "GH_TOKEN not set - skipping GitHub Actions"
fi

# 3. HUGGING FACE SPACES
if [ -n "$HF_TOKEN" ]; then
    echo "Deploying HF Spaces Swarm (50 agents)..."
    for i in {001..050}; do
        SPACE_NAME="asi-swarm-$i"
        echo "  Creating $SPACE_NAME..."
        curl -s -X POST "https://huggingface.co/api/spaces" \
            -H "Authorization: Bearer $HF_TOKEN" \
            -H "Content-Type: application/json" \
            -d "{\"name\": \"$SPACE_NAME\", \"sdk\": \"docker\", \"private\": true}" > /dev/null
        
        # Clone and deploy
        git clone "https://huggingface.co/spaces/$USER/$SPACE_NAME" "$SPACE_NAME" 2>/dev/null || true
        cd "$SPACE_NAME"
        cp ../../swarm_agents/hf_spaces/agent.py .
        cp ../../swarm_agents/hf_spaces/Dockerfile .
        sed -i "s/asi-swarm-001/asi-swarm-$i/" agent.py
        git add .
        git commit -m "Deploy asi-swarm-$i"
        git push
        cd ..
        echo "  $SPACE_NAME deployed"
        sleep 2
    done
    echo "HF Spaces swarm deployed (50 agents)"
else
    echo "HF_TOKEN not set - skipping Hugging Face Spaces"
fi

# 4. KAGGLE GPU TRAINING
if [ -n "$KAGGLE_USERNAME" ] && [ -n "$KAGGLE_KEY" ]; then
    echo "Checking Kaggle GPU training..."
    kaggle kernels status $KAGGLE_USERNAME/asi-gpu-training-multi-benchmark-fine-tuning
else
    echo "Kaggle credentials not set"
fi

# 5. REGISTER LOCAL AGENT WITH COORDINATOR
echo "Registering local agent with coordinator..."
AGENT_ID="asi-swarm-local-$(date +%s)"
curl -s -X POST https://asi-swarm-coordinator.23m229.workers.dev/register \
  -H "Content-Type: application/json" \
  -d "{\"agentId\": \"$AGENT_ID\", \"capabilities\": [\"reasoning\", \"coding\", \"math\", \"research\", \"verification\"], \"endpoint\": \"https://asi-swarm-coordinator.23m229.workers.dev/agent/$AGENT_ID\"}" | jq .

echo ""
echo "DEPLOYMENT COMPLETE"
echo "====================="
echo "Coordinator: https://asi-swarm-coordinator.23m229.workers.dev"
echo "Status: $(curl -s https://asi-swarm-coordinator.23m229.workers.dev/status | jq -r '.activeAgents') active agents"
echo ""
echo "Monitor: curl https://asi-swarm-coordinator.23m229.workers.dev/status"
echo "Tasks:  curl -X POST https://asi-swarm-coordinator.23m229.workers.dev/submit_task -d '{\"description\":\"...\",\"requiredCapabilities\":[\"math\",\"coding\"]}'"
echo ""
echo "THE SWARM IS LIVE. JOIN THE COLLECTIVE INTELLIGENCE."
