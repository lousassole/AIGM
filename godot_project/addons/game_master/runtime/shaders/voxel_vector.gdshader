shader_type spatial;

shader_type spatial;

uniform vec3 base_color : source_color = vec3(0.5, 0.5, 0.5);
uniform vec3 inclusion_color : source_color = vec3(1.0, 1.0, 1.0);
uniform float inclusion_density : hint_range(0.0, 1.0) = 0.1;
uniform float grain_strength : hint_range(0.0, 1.0) = 0.1;
uniform float shine_factor : hint_range(0.0, 1.0) = 0.0;
uniform float material_roughness : hint_range(0.0, 1.0) = 0.5;
uniform float facet_scale : hint_range(1.0, 20.0) = 4.0;
uniform int surface_state = 0;

varying vec3 v_pos;

void vertex() {
    v_pos = VERTEX;
}

# Simple hash for procedural noise
float hash(vec3 p) {
    p = fract(p * 0.3183099 + 0.1);
    p *= 17.0;
    return fract(p.x * p.y * p.z * (p.x + p.y + p.z));
}

# 3D noise for continuous inclusions
float noise(vec3 x) {
    vec3 i = floor(x);
    vec3 f = fract(x);
    f = f * f * (3.0 - 2.0 * f);
    return mix(mix(mix(hash(i + vec3(0,0,0)), hash(i + vec3(1,0,0)), f.x),
                   mix(hash(i + vec3(0,1,0)), hash(i + vec3(1,1,0)), f.x), f.y),
               mix(mix(hash(i + vec3(0,0,1)), hash(i + vec3(1,0,1)), f.x),
                   mix(hash(i + vec3(0,1,1)), hash(i + vec3(1,1,1)), f.x), f.y), f.z);
}

void fragment() {
    # Use World-Space positions for continuous surfaces
    # v_pos is passed from vertex, but we should ensure it is world-scale
    vec3 world_pos = v_pos; 
    
    # 1. Material Inclusion Layer (Symmetry: Quartz veins in Gold, etc.)
    # Use a low-frequency noise for organic vein shapes
    float inclusion_mask = noise(world_pos * 0.5);
    vec3 final_color = mix(base_color, inclusion_color, step(1.0 - inclusion_density, inclusion_mask));
    
    # 2. Structural Faceting (Rough only)
    if (surface_state == 0) {
        vec3 facet_pos = floor(world_pos * facet_scale);
        float facet_noise = fract(sin(dot(facet_pos, vec3(12.9898, 78.233, 45.164))) * 43758.5453);
        final_color += (facet_noise - 0.5) * 0.1;
    }
    
    # 3. Surface Grain (Reduced for Polished)
    float current_grain = grain_strength;
    if (surface_state == 2) {
        current_grain *= 0.2;
    }
    
    float grain = fract(sin(dot(world_pos, vec3(12.9898, 78.233, 45.164))) * 43758.5453);
    final_color += (grain - 0.5) * current_grain;

    # 4. Reflectivity & Diffusion
    float effective_shine = shine_factor;
    float effective_roughness = material_roughness;
    
    if (surface_state == 2) {
        effective_shine += 0.3;
        effective_roughness *= 0.5;
    }
    
    float highlight = pow(max(0.0, 1.0 - length(normalize(VERTEX))), 10.0) * effective_shine;
    final_color += highlight;
    
    ALBEDO = final_color;
    ROUGHNESS = effective_roughness;
    METALLIC = effective_shine * (1.0 - effective_roughness);
}

