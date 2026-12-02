import math
from typing import Dict, Tuple, Optional
from dataclasses import dataclass

@dataclass
class SubVoxelState:
    # A 16x16x16 grid = 4096 bits. 
    # We use a bytearray to store the occupancy mask.
    # 4096 bits = 512 bytes.
    mask: bytearray 

    def __init__(self, initial_mask: Optional[bytearray] = None):
        # Default: all bits set to 1 (block is full)
        self.mask = initial_mask if initial_mask else bytearray([255] * 512)

    def set_voxel(self, x: int, y: int, z: int, exists: bool) -> bool:
        """Sets the state of a sub-voxel and returns True if the block is now full."""
        if not (0 <= x < 16 and 0 <= y < 16 and 0 <= z < 16):
            raise IndexError("Sub-voxel coordinates must be 0-15")
        
        index = x + (y * 16) + (z * 256)
        byte_idx = index // 8
        bit_idx = index % 8
        
        if exists:
            self.mask[byte_idx] |= (1 << bit_idx)
        else:
            self.mask[byte_idx] &= ~(1 << bit_idx)
        
        return self.is_full()

    def get_voxel(self, x: int, y: int, z: int) -> bool:
        """Checks if a sub-voxel exists."""
        index = x + (y * 16) + (z * 256)
        byte_idx = index // 8
        bit_idx = index % 8
        return bool(self.mask[byte_idx] & (1 << bit_idx))

    def is_full(self) -> bool:
        """Returns True if the block is completely filled (all bits 1)."""
        return all(byte == 255 for byte in self.mask)

    def to_bytes(self) -> bytes:
        return bytes(self.mask)

    @classmethod
    def from_bytes(cls, data: bytes):
        return cls(initial_mask=bytearray(data))

class SubVoxelRegistry:
    def __init__(self):
        # Map of (world_x, world_y, world_z) -> SubVoxelState
        self.chiseled_blocks: Dict[Tuple[int, int, int], SubVoxelState] = {}

    def set_block_state(self, x: int, y: int, z: int, state: SubVoxelState):
        self.chiseled_blocks[(x, y, z)] = state

    def get_block_state(self, x: int, y: int, z: int) -> Optional[SubVoxelState]:
        return self.chiseled_blocks.get((x, y, z))

# Singleton for the server
_sv_registry = None

def get_sub_voxel_registry():
    global _sv_registry
    if _sv_registry is None:
        _sv_registry = SubVoxelRegistry()
    return _sv_registry
