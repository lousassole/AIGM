extends Node
class_name GMWorldInterface

## Bridge between the Godot Runtime and the Python MCP Server.
## Handles synchronization of world state and interaction requests.

var mcp_client = null # Reference to the MCP server connection

func _ready():
    # In a real implementation, this connects to the MCP server
    # For now, we assume the connection is handled by a global GMDirectorLink
    pass

## Request the contents of a specific block to render loot/items.
func get_block_contents(x: int, y: int, z: int) -> Array:
    var response = await GMDirectorLink.request("get_block_contents", {"x": x, "y": y, "z": z})
    if response.ok:
        return response.data # List of item IDs
    return []

## Trigger the mining interaction.
func request_mine_block(x: int, y: int, z: int) -> bool:
    var response = await GMDirectorLink.request("mine_block", {"x": x, "y": y, "z": z})
    
    if response.ok and response.data.success:
        # Update the local mesh immediately for symmetry
        # GMWorldManager.get_chunk(x, y, z).mark_dirty()
        return true
        
    return false

## Trigger the chiseling interaction.
func request_chisel_voxel(x: int, y: int, z: int, sx: int, sy: int, sz: int, exists: bool) -> bool:
    var response = await GMDirectorLink.request("chisel_voxel", {
        "x": x, "y": y, "z": z, 
        "sx": sx, "sy": sy, "sz": sz, 
        "exists": exists
    })
    
    if response.ok and response.data.success:
        # Update the local mesh
        # GMWorldManager.get_chunk(x, y, z).mark_dirty()
        return true
        
    return false
