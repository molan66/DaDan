#version 440
layout(location=0) in vec2 qt_TexCoord0;
layout(location=0) out vec4 fragColor;
layout(std140,binding=0) uniform buf { mat4 qt_Matrix; float qt_Opacity; vec2 dimensions; float radius; float shift; float amount; };
layout(binding=1) uniform sampler2D source;
void main(){
    vec2 uv=qt_TexCoord0;
    vec2 p=(uv-.5)*dimensions;
    vec2 q=abs(p)-dimensions*.5+radius;
    float inset=radius-length(max(q,vec2(0)))-min(max(q.x,q.y),0.);
    vec2 normal=normalize(max(q,vec2(.001))*sign(p));
    float rim=1.-smoothstep(0.,16.,inset);
    vec2 delta=normal*rim*rim*5.5/dimensions*amount;
    vec2 at=uv*.966+.017+vec2(.015*shift,0.);
    vec3 color=texture(source,at-delta).rgb;
    color.r=texture(source,at-1.05*delta).r;
    color.b=texture(source,at-.95*delta).b;
    float light=abs(dot(normal,normalize(vec2(-.36,-.9))));
    color+=amount*(.034*rim+.42*light*exp(-abs(inset-1.1)*1.45)+.12*exp(-abs(inset-4.)*.7));
    fragColor=vec4(color,1.)*smoothstep(0.,1.,inset)*qt_Opacity;
}
