#!/bin/bash
# Deploy ASI Swarm agents to Hugging Face Spaces

# Login first (requires HF_TOKEN)
# huggingface-cli login --token $HF_TOKEN

# Create and deploy 10 spaces
for i in {001..010}; do
    SPACE_NAME="asi-swarm-$i"
    echo "Creating space: $SPACE_NAME"
    
    # Create space via API
    curl -X POST "https://huggingface.co/api/spaces"         -H "Authorization: Bearer $HF_TOKEN"         -H "Content-Type: application/json"         -d "{"name": "$SPACE_NAME", "sdk": "docker", "private": true}"
    
    # Clone the space repo
    git clone "https://huggingface.co/spaces/$USER/$SPACE_NAME" "$SPACE_NAME"
    cd "$SPACE_NAME"
    
    # Copy agent files
    cp ../swarm_agents/hf_spaces/agent.py .
    cp ../swarm_agents/hf_spaces/Dockerfile .
    
    # Update agent ID in agent.py
    sed -i "s/asi-swarm-001/asi-swarm-$i/" agent.py
    
    # Commit and push
    git add .
    git commit -m "Deploy asi-swarm-$i agent"
    git push
    
    cd ..
    echo "Deployed $SPACE_NAME"
done
