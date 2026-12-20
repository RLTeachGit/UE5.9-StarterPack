/* STUDENTKIT
{
  "material": "M_Proc_GreyboxGrid",
  "about": "Procedural level-blockout grid drawn in world space: thin lines every MinorSize cm, thick lines every MajorSize cm. No textures, never stretches, crisp at any distance.",
  "blend": "opaque", "shading": "lit",
  "inputs":  {"Pos": "WorldPos", "Nrm": "Normal"},
  "params":  {"Color": [0.45, 0.46, 0.48], "LineColor": [0.12, 0.12, 0.13], "MinorSize": 10.0,
              "MajorSize": 100.0, "LineWidth": 1.0, "Roughness_Value": 0.7},
  "outputs": {"BaseColor": "float3", "Roughness": "float"}
}
*/
// Use the two world axes that lie flat on this surface.
float3 a = abs(normalize(Nrm));
float2 p = (a.z >= a.x && a.z >= a.y) ? Pos.xy : ((a.x >= a.y) ? Pos.yz : Pos.xz);

// Distance (cm) to the nearest minor / major line, anti-aliased with fwidth.
float2 fw = max(fwidth(p), 0.001);
float2 d1 = abs(frac(p / MinorSize + 0.5) - 0.5) * MinorSize;
float2 d2 = abs(frac(p / MajorSize + 0.5) - 0.5) * MajorSize;
float2 l1 = 1 - smoothstep(LineWidth * 0.5, LineWidth * 0.5 + fw, d1);
float2 l2 = 1 - smoothstep(LineWidth, LineWidth + fw, d2);
float minorLine = max(l1.x, l1.y) * saturate(2.0 - fw.x / MinorSize * 8.0);  // fade minor lines far away
float majorLine = max(l2.x, l2.y);

float3 col = lerp(Color.rgb, LineColor.rgb, minorLine * 0.45);
col = lerp(col, LineColor.rgb, majorLine);
Roughness = Roughness_Value;
return col;
