/* STUDENTKIT
{
  "material": "M_Proc_PulseGlow",
  "about": "Solid colour that pulses with light: for pickups, buttons, objectives. Speed = pulses per second.",
  "blend": "opaque", "shading": "lit",
  "inputs":  {"T": "Time"},
  "params":  {"Color": [1.0, 0.7, 0.05], "Intensity": 6.0, "Speed": 1.0, "MinGlow": 0.1, "Roughness_Value": 0.35},
  "outputs": {"BaseColor": "float3", "Emissive": "float3", "Roughness": "float"}
}
*/
float t = 0.5 + 0.5 * sin(T * Speed * 6.2831853);
float g = lerp(MinGlow, 1.0, t * t);
Emissive  = Color.rgb * Intensity * g;
Roughness = Roughness_Value;
return Color.rgb;
