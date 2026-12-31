/* Les lumières du mode soirée : brume, faisceaux et onde de choc, calculés par la carte graphique. Rien ne clignote : tout bat en douceur sur les temps.
   Sans carte graphique, `ok` est faux et la page garde ses halos simples. */
const V = "attribute vec2 a;void main(){gl_Position=vec4(a,0.,1.);}";
const F = `precision highp float;uniform vec2 R;uniform float T,B,E,D,U,L;uniform vec3 X,Y,Z;
float h(vec2 p){p=fract(p*vec2(123.34,456.21));p+=dot(p,p+45.32);return fract(p.x*p.y);}
float n(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*(3.-2.*f);return mix(mix(h(i),h(i+vec2(1.,0.)),f.x),mix(h(i+vec2(0.,1.)),h(i+vec2(1.,1.)),f.x),f.y);}
float m(vec2 p){float v=0.,a=.5;for(int i=0;i<4;i++){v+=a*n(p);p=p*2.03+7.1;a*=.5;}return v;}
float ray(vec2 p,vec2 o,float dir,float s,float seed){vec2 d=p-o;float a=atan(d.x,d.y*dir)-s,l=length(d),q=a*7.+seed;float c=pow(.5+.5*cos(q*6.2831/2.6),90.);return c*smoothstep(1.35,.2,abs(a))/(1.+l*.75);}
void main(){vec2 p=(gl_FragCoord.xy*2.-R)/R.y;float w=R.x/R.y,k=exp(-4.5*B);
float f=m(p*1.05+vec2(T*.045,-T*.03)),g=m(p*1.6-vec2(T*.035,T*.05)+f*1.6);
vec3 c=mix(X,Y,smoothstep(.25,.75,f))*g*g*(.42+.5*E+.12*k*E);
float air=.35+.9*m(p*2.2+vec2(T*.12,T*.07));float s=.42*sin(T*.31),z=.42*sin(T*.27+1.7);
float r1=ray(p,vec2(-w-.1,1.25),-1.,.62+s,.3),r2=ray(p,vec2(w+.1,1.25),-1.,-.62+z,1.1),r3=ray(p,vec2(0.,-1.5),1.,.5*sin(T*.19),.7);
c+=(Z*(r1+r2)+Y*r3*.8)*air*(.16+.85*E*E+.55*D)*(.72+.28*k);
float l=length(p*vec2(1.,1.05)),q=l-(.55+B*(1.1+.5*D));c+=mix(X,Z,.5)*exp(-q*q*(90.-55.*D))*(1.-B)*(1.-B)*(.08+.5*E*E);
c+=mix(X,vec3(1.),.35)*U*U*.32*smoothstep(1.5,.1,l)*(.75+.25*k);
c+=X*L*.16*smoothstep(1.2,.0,l);c*=1.-.32*dot(p/vec2(w,1.),p/vec2(w,1.));c+=(h(gl_FragCoord.xy+T)-.5)*.012;gl_FragColor=vec4(max(c,0.),1.);}`;
export class Lights {
  constructor(cv, soft = false) {
    this.cv = cv; this.scale = 1; this.slow = 0; this.soft = soft; const g = (this.g = cv.getContext("webgl", { alpha: false, antialias: false, depth: false, powerPreference: "high-performance", failIfMajorPerformanceCaveat: !soft })); this.ok = !!g && this.make(); if (g) cv.addEventListener("webglcontextlost", (e) => { e.preventDefault(); this.ok = false; });
  }
  make() {
    const g = this.g, one = (t, s) => { const x = g.createShader(t); g.shaderSource(x, s); g.compileShader(x); if (!g.getShaderParameter(x, g.COMPILE_STATUS)) { console.warn(g.getShaderInfoLog(x)); return null; } return x; }, v = one(g.VERTEX_SHADER, V), f = one(g.FRAGMENT_SHADER, F); if (!v || !f) return false;
    const p = g.createProgram(); g.attachShader(p, v); g.attachShader(p, f); g.linkProgram(p); if (!g.getProgramParameter(p, g.LINK_STATUS)) return false; g.useProgram(p); g.bindBuffer(g.ARRAY_BUFFER, g.createBuffer()); g.bufferData(g.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), g.STATIC_DRAW); const a = g.getAttribLocation(p, "a"); g.enableVertexAttribArray(a); g.vertexAttribPointer(a, 2, g.FLOAT, false, 0, 0);
    this.u = Object.fromEntries([..."RTBEDULXYZ"].map((n) => [n, g.getUniformLocation(p, n)])); return true;
  }
  /* L'image est calculée à taille réduite puis agrandie (la brume est floue de toute façon) : même en 8K, la carte ne force pas. */
  size() { const c = this.cv, W = c.clientWidth, H = c.clientHeight, k = Math.min(1, 1500 / Math.max(1, W)) * this.scale, w = Math.max(2, Math.round(W * k)), hh = Math.max(2, Math.round(H * k)); if (c.width !== w || c.height !== hh) { c.width = w; c.height = hh; this.g.viewport(0, 0, w, hh); } }
  /* `beat` : avancée dans le temps (0 à 1) ; energy, drop, build, level : de 0 à 1 ; colors : trois [r, g, b]. */
  draw({ t, beat, energy, drop, build, level, colors }) {
    if (!this.ok) return; const g = this.g, u = this.u; this.size(); g.uniform2f(u.R, this.cv.width, this.cv.height); for (const [k, v] of [["T", t % 3600], ["B", beat], ["E", energy], ["D", drop], ["U", build], ["L", level]]) g.uniform1f(u[k], v); ["X", "Y", "Z"].forEach((k, i) => g.uniform3f(u[k], ...colors[i].map((x) => (x / 255) ** 1.6))); g.drawArrays(g.TRIANGLES, 0, 3);
  }
  /* Une carte un peu juste : l'image se calcule plus petite, sans que ça se voie. */
  feel(ms) { if (ms > 24 && ms < 200) { if (++this.slow > 20 && this.scale > 0.3) { this.scale *= 0.75; this.slow = 0; } } else this.slow = Math.max(0, this.slow - 1); }
  stop() { this.g?.getExtension("WEBGL_lose_context")?.loseContext(); this.ok = false; }
}
