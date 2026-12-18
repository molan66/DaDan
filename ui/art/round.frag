#version 440
layout(location=0) in vec2 qt_TexCoord0;
layout(location=0) out vec4 fragColor;
layout(std140, binding=0) uniform buf { mat4 qt_Matrix; float qt_Opacity; float corner; };
layout(binding=1) uniform sampler2D source;
void main(){
    vec2 p=abs(qt_TexCoord0-.5)-.5+corner;
    float d=length(max(p,vec2(0)))-corner;
    fragColor=texture(source,qt_TexCoord0)*qt_Opacity*(1.-smoothstep(-0.012,0.0,d));
}
