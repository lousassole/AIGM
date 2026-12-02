extends MeshInstance3D
class_name ChunkedVoxelMesh

## Optimized mesh generator for 16x16x16 voxel regions.
## This class replaces separate Node3D voxels with a single combined mesh.

const CHUNK_SIZE = 16

## Maps material IDs to colors. 
## In a full implementation, this would likely be handled by a texture atlas or multiple surfaces.
@export var material_color_map: Dictionary = {
	"GRANITE": Color.DARK_GRAY,
	"AIR": Color.TRANSPARENT,
	"SANDSTONE": Color.GOLDENROD
}

## Generates the mesh based on provided voxel data.
## [param data]: A dictionary where keys are "x,y,z" strings and values are material IDs.
func update_mesh(data: Dictionary) -> void:
    var st = SurfaceTool.new()
    st.begin(Mesh.PRIMITIVE_TRIANGLES)
    func update_mesh(data: Dictionary) -> void:
        var st = SurfaceTool.new()
        st.begin(Mesh.PRIMITIVE_TRIANGLES)
        
        var block_size = 2.0 
        
        for coord_str in data.keys():
            var coords = coord_str.split(",")
            var vx = int(coords[0]) * block_size
            var vy = int(coords[1]) * block_size
            var vz = int(coords[2]) * block_size
            
            var mat_id = data[coord_str]
            var color = material_color_map.get(mat_id, Color.GRAY)
            
            if color.a == 0:
                continue
            
            var faces = [
                { "normal": Vector3.UP, "verts": [Vector3(0,1,0), Vector3(1,1,0), Vector3(1,1,1), Vector3(0,1,1)] },
                { "normal": Vector3.DOWN, "verts": [Vector3(0,0,1), Vector3(1,0,1), Vector3(1,0,0), Vector3(0,0,0)] },
                { "normal": Vector3.FORWARD, "verts": [Vector3(0,0,1), Vector3(0,1,1), Vector3(1,1,1), Vector3(1,0,1)] },
                { "normal": Vector3.BACK, "verts": [Vector3(1,0,0), Vector3(1,1,0), Vector3(0,1,0), Vector3(0,0,0)] },
                { "normal": Vector3.LEFT, "verts": [Vector3(0,0,0), Vector3(0,1,0), Vector3(0,1,1), Vector3(0,0,1)] },
                { "normal": Vector3.RIGHT, "verts": [Vector3(1,0,1), Vector3(1,1,1), Vector3(1,1,0), Vector3(1,0,0)] }
            ]
            
            var pos = Vector3(vx, vy, vz)
            
            for i in range(6):
                var face = faces[i]
                var normal = face["normal"]
                var neighbor_coord = str(int(vx/block_size) + normal.x) + "," + str(int(vy/block_size) + normal.y) + "," + str(int(vz/block_size) + normal.z)
                var neighbor_mat = data.get(neighbor_coord, "AIR")
                
                if material_//color_map.get(neighbor_mat, Color.TRANSPARENT).a == 0:
                    var v = face["verts"]
                    # Set vertex colors to pass the material color to the vector shader
                    st.set_color(color) 
                    st.set_normal(normal)
                    st.add_vertex(pos + v[0] * block_size)
                    st.add_vertex(pos + v[1] * block_size)
                    st.add_vertex(pos + v[2] * block_size)
                    
                    st.set_color(color)
                    st.set_normal(normal)
                    st.add_vertex(pos + v[0] * block_size)
                    st.add_vertex(pos + v[2] * block_size)
                    st.add_vertex(pos + v[3] * block_size)
        
        st.generate_normals()
        self.mesh = st.commit()
        
        # Assign the VectorVoxelShader instead of a standard material
        if material_override == null:
            var mat = ShaderMaterial.new()
            mat.shader = load("res://addons/game_master/runtime/shaders/voxel_vector.gdshader")
            material_override = mat
