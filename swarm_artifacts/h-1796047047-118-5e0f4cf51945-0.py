from dataclasses import dataclass
from typing import Dict, Set, Tuple, List
import numpy as np
from enum import Enum

class CapabilityType(Enum):
    SENSING = "sensing"          # lidar, camera, thermal, RF
    ACTUATION = "actuation"      # gripper, thruster, manipulator
    COMPUTE = "compute"          # CPU, GPU, TPU, neuromorphic
    ENERGY = "energy"            # battery, solar, fuel cell
    COMMUNICATION = "comm"       # mesh, satellite, optical, acoustic
    MOBILITY = "mobility"        # ground, aerial, aquatic, hybrid

@dataclass(frozen=True)
class CapabilityVector:
    """Normalized capability profile in [0,1]^d"""
    vector: np.ndarray  # dimension = len(CapabilityType) * granularity
    metadata: Dict[str, float]  # continuous params: max_range, bandwidth, tfops, Wh
    
    def distance(self, other: 'CapabilityVector') -> float:
        return np.linalg.norm(self.vector - other.vector)
    
    def covers(self, requirement: 'CapabilityVector', threshold: float = 0.8) -> bool:
        return np.all(self.vector >= requirement.vector * threshold)

@dataclass
class AgentProfile:
    agent_id: str
    capabilities: CapabilityVector
    state: Dict[str, float]  # battery, position, load, health
    neighbors: Set[str]
    current_role: 'Role' = None
