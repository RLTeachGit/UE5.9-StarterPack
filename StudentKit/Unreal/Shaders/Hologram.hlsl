/* STUDENTKIT
{
  "material": "M_Proc_Hologram",
  "about": "Sci-fi hologram: glowing edges (fresnel), scanlines scrolling up, slight flicker. See-through and unlit: turn Nanite OFF on meshes you use it on.",
  "blend": "translucent", "shading": "unlit", "two_sided": true,
  "inputs":  {"Pos": "WorldPos", "Nrm": "Normal", "CamVec": "CameraVector", "T": "Time"},
  "params":  {"Color": [0.1, 0.6, 1.0], "Intensity": 4.0, "ScanSpacing": 4.0, "ScanSpeed": 15.0,
              "FresnelPower": 2.5, "BaseOpacity": 0.08},
  "outputs": {"Emissive": "float3", "Opacity": "float"}
}
*/
float3 n = normalize(Nrm);
float3 v = normalize(CamVec);
float rim = pow(1.0 - saturate(abs(dot(n, v))), FresnelPower);         // bright edges

float phase = (Pos.z - T * ScanSpeed) / ScanSpacing;                   // lines scroll upwards
float scan  = pow(0.5 + 0.5 * sin(phase * 6.2831853), 6.0);

float flicker = 0.88 + 0.12 * sin(T * 37.0) * sin(T * 11.0);
float glow = (rim + scan * 0.4 + BaseOpacity) * flicker;

Opacity = saturate(glow);
return Color.rgb * glow * Intensity;
