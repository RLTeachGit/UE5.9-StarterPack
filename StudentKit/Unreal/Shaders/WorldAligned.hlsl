/* STUDENTKIT
{
  "material": "M_StudentKit_WorldAligned",
  "about": "Triplanar (world-aligned) projection: textures are placed by WORLD position, so any mesh at any scale gets real-world-size texturing with no UVs. 1 texture tile = 100 cm, like the rest of the kit.",
  "blend": "opaque", "shading": "lit", "world_normal": true,
  "inputs":   {"Pos": "WorldPos"},
  "textures": {"BC": ["BaseColor_Tex", "color"], "ORM": ["ORM_Tex", "masks"], "NRM": ["Normal_Tex", "normal"]},
  "params":   {"Tint": [1, 1, 1], "UV_Scale": 1.0, "Roughness_Mult": 1.0, "Glow": 0.0, "Blend_Sharpness": 4.0},
  "outputs":  {"BaseColor": "float3", "Roughness": "float", "Metallic": "float", "AO": "float",
               "Normal": "float3", "Emissive": "float3"}
}
*/
// ---- which way is the surface facing? -> weight of each of the 3 projections
// (the vertex normal comes straight from the shader: a Normal input pin can't be
//  used by a material that also writes its Normal output)
float3 n = normalize(Parameters.TangentToWorld[2]);
float3 w = pow(abs(n), Blend_Sharpness);
w /= (w.x + w.y + w.z + 1e-5);

// ---- three sets of UVs from world position (cm -> texture tiles)
float s  = UV_Scale / 100.0;
float sx = (n.x >= 0) ? -1.0 : 1.0;          // flip U on opposite walls so text/bricks aren't mirrored
float sy = (n.y >= 0) ?  1.0 : -1.0;
float2 uvX = float2(Pos.y * sx, -Pos.z) * s;  // walls facing +/-X
float2 uvY = float2(Pos.x * sy, -Pos.z) * s;  // walls facing +/-Y
float2 uvZ = float2(Pos.x,  Pos.y) * s;       // floors and ceilings

// ---- base colour (alpha = where the Tint applies) and ORM, blended
float4 c = Texture2DSample(BC, BCSampler, uvX) * w.x
         + Texture2DSample(BC, BCSampler, uvY) * w.y
         + Texture2DSample(BC, BCSampler, uvZ) * w.z;
float3 col = lerp(c.rgb, c.rgb * Tint.rgb, c.a);

float4 o = Texture2DSample(ORM, ORMSampler, uvX) * w.x
         + Texture2DSample(ORM, ORMSampler, uvY) * w.y
         + Texture2DSample(ORM, ORMSampler, uvZ) * w.z;
AO        = o.r;
Roughness = saturate(o.g * Roughness_Mult);
Metallic  = o.b;
Emissive  = col * Glow;

// ---- normal maps: decode each tangent-space sample, rotate it into world space
float2 qX = Texture2DSample(NRM, NRMSampler, uvX).rg * 2 - 1;
float2 qY = Texture2DSample(NRM, NRMSampler, uvY).rg * 2 - 1;
float2 qZ = Texture2DSample(NRM, NRMSampler, uvZ).rg * 2 - 1;
float3 tX = float3(qX, sqrt(saturate(1 - dot(qX, qX))));
float3 tY = float3(qY, sqrt(saturate(1 - dot(qY, qY))));
float3 tZ = float3(qZ, sqrt(saturate(1 - dot(qZ, qZ))));
//            tangent (U)          bitangent (V)       surface axis
float3 nX = tX.x * float3(0, sx, 0) + tX.y * float3(0, 0, -1) + tX.z * float3(sign(n.x), 0, 0);
float3 nY = tY.x * float3(sy, 0, 0) + tY.y * float3(0, 0, -1) + tY.z * float3(0, sign(n.y), 0);
float3 nZ = tZ.x * float3(1, 0, 0)  + tZ.y * float3(0, 1, 0)  + tZ.z * float3(0, 0, sign(n.z));
Normal = normalize(nX * w.x + nY * w.y + nZ * w.z);

return col;
