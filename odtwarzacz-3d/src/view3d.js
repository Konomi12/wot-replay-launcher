/* ---------- widok 3D (WebGL2, bez bibliotek) ----------
   Układ jak w grze, lewoskrętny: x na wschód, y w górę, z na północ. */
const waiting = new Map();
function WOT3D(key, b64) { const w = waiting.get(key); if (w) { waiting.delete(key); w.ok(b64); } }
function loadPack(key, path) {
  return new Promise((ok, no) => {
    const s = document.createElement("script");
    waiting.set(key, { ok }); s.src = path;
    s.onload = () => { s.remove(); if (waiting.delete(key)) no(Error("uszkodzony plik " + path)); };
    s.onerror = () => { s.remove(); waiting.delete(key); no(Error("brak pliku " + path)); };
    document.head.append(s);
  }).then(async b64 => {
    const bytes = Uint8Array.fromBase64 ? Uint8Array.fromBase64(b64) : Uint8Array.from(atob(b64), c => c.charCodeAt(0));
    const buf = await new Response(new Blob([bytes]).stream().pipeThrough(new DecompressionStream("deflate"))).arrayBuffer();
    const n = new DataView(buf).getUint32(0, true), meta = JSON.parse(utf8.decode(new Uint8Array(buf, 4, n)));
    return { meta, get: (r, T) => new T(buf, 4 + n + r[0], r[1] / T.BYTES_PER_ELEMENT), image: r => createImageBitmap(new Blob([new Uint8Array(buf, 4 + n + r[0], r[1])], { type: "image/webp" }), { premultiplyAlpha: "none", colorSpaceConversion: "none" }) };
  });
}

const V3 = (() => {
  let gl = null, P = {}, world = null, tanks = new Map(), token = 0;
  const cam = { mode: "follow", yaw: 0, pitch: .28, dist: 17, auto: true, x: 0, y: 60, z: 0, zoom: 1, eye: [0, 0, 0], ready: false };
  const keys = new Set();
  const SUN = norm([.45, .8, -.38]);
  function norm(a) { const l = Math.hypot(...a) || 1; return a.map(x => x / l); }
  const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
  const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];

  const LIGHT = `
  uniform highp sampler2DShadow uShadow, uShadowT; uniform mat4 uSunVP, uSunVPT; uniform vec3 uSun, uEye;
  float tap(highp sampler2DShadow s, mat4 m, vec3 p, float px, float bias){
    vec3 q=(m*vec4(p,1.)).xyz*.5+.5; if(any(lessThan(q,vec3(0.)))||any(greaterThan(q,vec3(1.)))) return 1.;
    q.z-=bias; float a=0.; for(int i=0;i<4;i++){ vec2 o=(vec2(i&1,i>>1)-.5)*1.5*px; a+=texture(s,vec3(q.xy+o,q.z)); } return a*.25; }
  vec3 shade(vec3 c, vec3 n, vec3 p, float spec){
    float nl=max(dot(n,uSun),0.); vec3 q=p+n*.06;
    float sh=nl>0.?min(tap(uShadow,uSunVP,q,1./4096.,.00022),tap(uShadowT,uSunVPT,q,1./2048.,.0001)):0.;
    vec3 v=normalize(uEye-p); float s=pow(max(dot(n,normalize(uSun+v)),0.),32.)*spec*sh;
    return c*(mix(vec3(.17,.16,.14),vec3(.36,.42,.52),n.y*.5+.5)+vec3(1.25,1.15,.98)*nl*sh)+s; }
  vec3 fog(vec3 c, vec3 p){ float d=length(uEye-p); return mix(c,vec3(.50,.58,.66),1.-exp(-pow(d*.00085,1.6))); }
  vec4 finish(vec3 c, float a){ c=c*1.25; c=c/(1.+c*.22); return vec4(pow(c,vec3(1./2.2)),a); }
  vec3 lin(vec3 c){ return pow(c,vec3(2.2)); }`;
  const HEAD = "#version 300 es\nprecision highp float; precision highp int; precision highp sampler2DArray;\n";
  const SRC = {
    sky: [`out vec3 d; uniform vec3 uR,uU,uF; uniform vec2 uT; void main(){ vec2 q=vec2(gl_VertexID&1,gl_VertexID>>1)*4.-1.; d=uF+uR*q.x*uT.x+uU*q.y*uT.y; gl_Position=vec4(q,1.,1.); }`,
      `in vec3 d; out vec4 o; uniform vec3 uSun; void main(){ vec3 v=normalize(d); vec3 c=mix(vec3(.50,.58,.66),vec3(.13,.27,.52),pow(clamp(v.y*1.5,0.,1.),.6)); c+=vec3(1.,.85,.6)*pow(max(dot(v,uSun),0.),300.); o=vec4(pow(c,vec3(1./2.2)),1.); }`],
    terrain: [`layout(location=0) in vec3 g; uniform highp sampler2D uH; uniform mat4 uVP; uniform vec4 uO; uniform vec2 uC; out vec3 p, n; out vec2 uv;
      float h(ivec2 i){ return texelFetch(uH,clamp(i,ivec2(0),textureSize(uH,0)-1),0).r; }
      void main(){ ivec2 i=ivec2(uC+g.xy); ivec2 s=textureSize(uH,0); p=vec3(uO.x+float(i.x)*uO.z,h(i)-g.z*3.,uO.y+float(i.y)*uO.z);
      n=normalize(vec3(h(i-ivec2(1,0))-h(i+ivec2(1,0)),2.*uO.z,h(i-ivec2(0,1))-h(i+ivec2(0,1)))); uv=vec2(i)/vec2(s-1); gl_Position=uVP*vec4(p,1.); }`,
      `in vec3 p,n; in vec2 uv; out vec4 o; uniform sampler2D uTex; uniform highp usampler2D uHoles; uniform vec4 uO; uniform bool uDepth;` + LIGHT + `
      float hash(vec2 q){ return fract(sin(dot(q,vec2(127.1,311.7)))*43758.5453); }
      float vn(vec2 q){ vec2 i=floor(q),f=fract(q); f=f*f*(3.-2.*f); return mix(mix(hash(i),hash(i+vec2(1,0)),f.x),mix(hash(i+vec2(0,1)),hash(i+1.),f.x),f.y); }
      void main(){ if(texelFetch(uHoles,clamp(ivec2((p.xz-uO.xy)/uO.z),ivec2(0),textureSize(uHoles,0)-1),0).r>0u) discard;
      if(uDepth){ o=vec4(1.); return; } vec3 c=lin(texture(uTex,vec2(uv.x,1.-uv.y)).rgb); float d=length(uEye-p);
      float k=vn(p.xz*1.7)*.5+vn(p.xz*6.)*.3+vn(p.xz*19.)*.2; c*=mix(1.,.55+k*.9,exp(-d*.012));
      o=finish(fog(shade(c,normalize(n),p,0.),p),1.); }`],
    model: [`layout(location=0) in vec4 a; layout(location=1) in vec4 an; layout(location=2) in vec2 at; layout(location=3) in vec3 m0; layout(location=4) in vec3 m1; layout(location=5) in vec3 m2; layout(location=6) in vec3 m3;
      uniform mat4 uVP; uniform vec3 uLo,uSize; out vec3 p,n; out vec2 uv; flat out float l; out float leaf;
      void main(){ vec3 q=uLo+a.xyz/65535.*uSize; p=q.x*m0+q.y*m1+q.z*m2+m3; n=an.x*m0+an.y*m1+an.z*m2; uv=at; l=a.w; leaf=an.w; gl_Position=uVP*vec4(p,1.); }`,
      `in vec3 p,n; in vec2 uv; in float leaf; flat in float l; uniform vec4 uKeep; out vec4 o; uniform sampler2DArray uTex; uniform bool uDepth;` + LIGHT + `
      void main(){ vec4 c=texture(uTex,vec3(uv,l)); float d=length(uEye-p); if(c.a<(leaf>.5?mix(.38,.12,clamp(d/160.,0.,1.)):.4)) discard; if(uDepth){ o=vec4(1.); return; }
      // Okienko na obserwowany czołg: to, co stoi między nim a kamerą, robi się rzadkie.
      if(uKeep.w>0.){ vec3 e=uKeep.xyz-uEye; float len=length(e); e/=len; float t=dot(p-uEye,e); if(t<len-3.&&length(p-uEye-e*t)<1.+uKeep.w*clamp(t/len,0.,1.)&&fract(dot(floor(gl_FragCoord.xy),vec2(.5,.25)))<.74) discard; }
      vec3 m=normalize(n); if(leaf<.5&&dot(m,uEye-p)<0.) m=-m; vec3 b=lin(c.rgb); if(leaf>.5) b*=1.15; o=finish(fog(shade(b,m,p,leaf>.5?0.:.05),p),1.); }`],
    tank: [`layout(location=0) in vec4 a; layout(location=1) in vec3 an; layout(location=2) in vec2 at; uniform mat4 uVP,uM; uniform vec3 uLo,uSize; uniform float uScroll; out vec3 p,n; out vec2 uv;
      void main(){ vec3 q=uLo+a.xyz/65535.*uSize; p=(uM*vec4(q,1.)).xyz; n=mat3(uM)*an; uv=at+vec2(0.,uScroll); gl_Position=uVP*vec4(p,1.); }`,
      `in vec3 p,n; in vec2 uv; out vec4 o; uniform sampler2D uTex; uniform bool uDepth; uniform vec4 uTeam; uniform float uDead,uGhost;` + LIGHT + `
      void main(){ if(uGhost>0.&&fract(dot(floor(gl_FragCoord.xy),vec2(.5,.25)))<uGhost) discard; if(uDepth){ o=vec4(1.); return; }
      vec3 c=lin(texture(uTex,uv).rgb); c=mix(c,c*.12+.004,uDead); vec3 m=normalize(n),v=normalize(uEye-p); if(dot(m,v)<0.) m=-m;
      vec3 r=shade(c,m,p,.25*(1.-uDead)); r+=uTeam.rgb*uTeam.a*pow(1.-max(dot(m,v),0.),3.); o=finish(fog(r,p),1.); }`],
    water: [`uniform mat4 uVP; uniform vec3 uA,uB; out vec3 p; void main(){ vec2 q=vec2(gl_VertexID&1,gl_VertexID>>1); p=vec3(mix(uA.x,uB.x,q.x),uA.y,mix(uA.z,uB.z,q.y)); gl_Position=uVP*vec4(p,1.); }`,
      `in vec3 p; out vec4 o; uniform float uTime;` + LIGHT + `
      void main(){ vec2 q=p.xz; float wa=22.+length(uEye-p)*.6; vec3 n=normalize(vec3(sin(q.x*.9+uTime)+sin(q.y*1.7+q.x*.6-uTime*1.3),wa,sin(q.y*1.1-uTime*.8)+sin(q.x*1.9-q.y*.4+uTime*1.1)));
      vec3 v=normalize(uEye-p); float f=.04+.96*pow(1.-max(dot(n,v),0.),5.); vec3 r=reflect(-v,n); vec3 s=mix(vec3(.50,.58,.66),vec3(.13,.27,.52),clamp(r.y*1.5,0.,1.));
      vec3 c=mix(vec3(.025,.06,.065),s,f)+vec3(1.,.9,.7)*pow(max(dot(r,uSun),0.),180.)*.8; o=finish(fog(c,p),.72+.28*f); }`],
    spark: [`layout(location=0) in vec4 a; layout(location=1) in vec4 c; uniform mat4 uVP; uniform float uPx; out vec4 k; void main(){ gl_Position=uVP*vec4(a.xyz,1.); gl_PointSize=min(900.,a.w*uPx/gl_Position.w); k=c; }`,
      `in vec4 k; out vec4 o; void main(){ float d=length(gl_PointCoord-.5)*2.; float a=k.a*smoothstep(1.,.15,d); o=vec4(k.rgb*a,a*step(0.,k.r-0.)*(k.r>.9?.15:1.)); }`],
    line: [`layout(location=0) in vec3 a; layout(location=1) in vec4 c; uniform mat4 uVP; out vec4 k; void main(){ gl_Position=uVP*vec4(a,1.); k=c; }`,
      `in vec4 k; out vec4 o; void main(){ o=vec4(k.rgb*k.a,k.a*.2); }`],
  };

  function program([vs, fs]) {
    const p = gl.createProgram();
    for (const [t, s] of [[gl.VERTEX_SHADER, vs], [gl.FRAGMENT_SHADER, fs]]) {
      const x = gl.createShader(t); gl.shaderSource(x, HEAD + s); gl.compileShader(x);
      if (!gl.getShaderParameter(x, gl.COMPILE_STATUS)) throw Error("shader: " + gl.getShaderInfoLog(x));
      gl.attachShader(p, x);
    }
    gl.linkProgram(p);
    if (!gl.getProgramParameter(p, gl.LINK_STATUS)) throw Error("program: " + gl.getProgramInfoLog(p));
    const u = {};
    for (let i = gl.getProgramParameter(p, gl.ACTIVE_UNIFORMS) - 1; i >= 0; i--) { const n = gl.getActiveUniform(p, i).name; u[n] = gl.getUniformLocation(p, n); }
    return { p, u };
  }
  function shadowMap(n) {
    const t = gl.createTexture(), f = gl.createFramebuffer();
    gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, t); gl.texStorage2D(gl.TEXTURE_2D, 1, gl.DEPTH_COMPONENT24, n, n);
    for (const [k, v] of [[gl.TEXTURE_COMPARE_MODE, gl.COMPARE_REF_TO_TEXTURE], [gl.TEXTURE_COMPARE_FUNC, gl.LEQUAL], [gl.TEXTURE_MIN_FILTER, gl.LINEAR], [gl.TEXTURE_MAG_FILTER, gl.LINEAR], [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]]) gl.texParameteri(gl.TEXTURE_2D, k, v);
    gl.bindFramebuffer(gl.FRAMEBUFFER, f); gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.DEPTH_ATTACHMENT, gl.TEXTURE_2D, t, 0);
    gl.drawBuffers([gl.NONE]); gl.readBuffer(gl.NONE); gl.bindFramebuffer(gl.FRAMEBUFFER, null);
    return { t, f, n };
  }
  let sunMap, tankMap, aniso, grid, dyn, ibuf, inst;
  function init() {
    if (gl) return;
    gl = $("gl").getContext("webgl2", { antialias: true, alpha: false, powerPreference: "high-performance" });
    if (!gl) throw Error("ta przeglądarka nie obsługuje WebGL2");
    for (const k in SRC) P[k] = program(SRC[k]);
    aniso = gl.getExtension("EXT_texture_filter_anisotropic");
    sunMap = shadowMap(4096); tankMap = shadowMap(2048);
    dyn = gl.createBuffer(); ibuf = gl.createBuffer();
    grid = patch(64);
  }
  // Kafel terenu 64x64 z trzema gęstościami i fartuchem, który zasłania szpary między nimi.
  function patch(n) {
    const v = [], m = n + 1, id = (x, y) => y * m + x, lods = [];
    for (let y = 0; y <= n; y++) for (let x = 0; x <= n; x++) v.push(x, y, 0);
    for (let y = 0; y <= n; y++) for (let x = 0; x <= n; x++) v.push(x, y, 1);
    const ix = [];
    for (const s of [1, 2, 4, 8]) {
      const at = ix.length;
      for (let y = 0; y < n; y += s) for (let x = 0; x < n; x += s) ix.push(id(x, y), id(x, y + s), id(x + s, y), id(x + s, y), id(x, y + s), id(x + s, y + s));
      const side = (a, b) => ix.push(a, b, a + m * m, a + m * m, b, b + m * m);
      for (let k = 0; k < n; k += s) { side(id(k, 0), id(k + s, 0)); side(id(k, n), id(k + s, n)); side(id(0, k), id(0, k + s)); side(id(n, k), id(n, k + s)); }
      lods.push([at * 2, ix.length - at]);
    }
    const vao = gl.createVertexArray(); gl.bindVertexArray(vao);
    buffer(gl.ARRAY_BUFFER, new Float32Array(v)); gl.enableVertexAttribArray(0); gl.vertexAttribPointer(0, 3, gl.FLOAT, false, 0, 0);
    buffer(gl.ELEMENT_ARRAY_BUFFER, new Uint16Array(ix)); gl.bindVertexArray(null);
    return { vao, lods };
  }
  const buffer = (t, d) => { const b = gl.createBuffer(); gl.bindBuffer(t, b); gl.bufferData(t, d, gl.STATIC_DRAW); own.push(() => gl.deleteBuffer(b)); return b; };
  let own = [];
  function mesh(pk, m) {
    const vao = gl.createVertexArray(); gl.bindVertexArray(vao);
    buffer(gl.ARRAY_BUFFER, pk.get(m.v, Uint8Array));
    gl.enableVertexAttribArray(0); gl.vertexAttribPointer(0, 4, gl.UNSIGNED_SHORT, false, 16, 0);
    gl.enableVertexAttribArray(1); gl.vertexAttribPointer(1, 4, gl.BYTE, true, 16, 8);
    gl.enableVertexAttribArray(2); gl.vertexAttribPointer(2, 2, gl.HALF_FLOAT, false, 16, 12);
    buffer(gl.ELEMENT_ARRAY_BUFFER, pk.get(m.i, Uint8Array));
    gl.bindVertexArray(null); own.push(() => gl.deleteVertexArray(vao));
    return { vao, n: m.i[1] / 4, lo: m.lo, size: m.size, g: m.g };
  }
  function texture(target, setup) {
    const t = gl.createTexture(); gl.activeTexture(gl.TEXTURE0); gl.bindTexture(target, t); setup();
    own.push(() => gl.deleteTexture(t)); return t;
  }
  function image2d(im, wrap) {
    return texture(gl.TEXTURE_2D, () => {
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA8, gl.RGBA, gl.UNSIGNED_BYTE, im); gl.generateMipmap(gl.TEXTURE_2D);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, wrap); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, wrap);
      if (aniso) gl.texParameterf(gl.TEXTURE_2D, aniso.TEXTURE_MAX_ANISOTROPY_EXT, 8);
    });
  }
  const point = (fmt, w, h, f, type, data) => texture(gl.TEXTURE_2D, () => {
    gl.pixelStorei(gl.UNPACK_ALIGNMENT, 1); gl.texImage2D(gl.TEXTURE_2D, 0, fmt, w, h, 0, f, type, data); gl.pixelStorei(gl.UNPACK_ALIGNMENT, 4);
    for (const [k, v] of [[gl.TEXTURE_MIN_FILTER, gl.NEAREST], [gl.TEXTURE_MAG_FILTER, gl.NEAREST], [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]]) gl.texParameteri(gl.TEXTURE_2D, k, v);
  });

  async function loadMap(name) {
    const pk = await loadPack("map:" + name, "dane/mapy/" + name + ".js"), m = pk.meta, t = m.terrain, w = { t };
    const raw = pk.get(t.heights, Uint16Array), H = w.H = new Float32Array(raw.length), k = (t.hi - t.lo) / 65535;
    for (let i = 0; i < raw.length; i++) H[i] = t.lo + raw[i] * k;
    const ground = await pk.image(m.ground), layers = await Promise.all(m.textures.map(pk.image));
    return () => { // tworzenie zasobów karty graficznej, już bez czekania
      w.hTex = point(gl.R32F, t.w, t.h, gl.RED, gl.FLOAT, H);
      w.holes = t.holes ? point(gl.R8UI, t.w - 1, t.h - 1, gl.RED_INTEGER, gl.UNSIGNED_BYTE, pk.get(t.holes, Uint8Array)) : point(gl.R8UI, 1, 1, gl.RED_INTEGER, gl.UNSIGNED_BYTE, new Uint8Array(1));
      w.ground = image2d(ground, gl.CLAMP_TO_EDGE);
      const max = gl.getParameter(gl.MAX_ARRAY_TEXTURE_LAYERS);
      w.layers = texture(gl.TEXTURE_2D_ARRAY, () => {
        gl.texStorage3D(gl.TEXTURE_2D_ARRAY, 9, gl.RGBA8, 256, 256, Math.min(max, layers.length));
        layers.slice(0, max).forEach((im, i) => gl.texSubImage3D(gl.TEXTURE_2D_ARRAY, 0, 0, 0, i, 256, 256, 1, gl.RGBA, gl.UNSIGNED_BYTE, im));
        gl.generateMipmap(gl.TEXTURE_2D_ARRAY); gl.texParameteri(gl.TEXTURE_2D_ARRAY, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR);
        if (aniso) gl.texParameterf(gl.TEXTURE_2D_ARRAY, aniso.TEXTURE_MAX_ANISOTROPY_EXT, 4);
      });
      const I = w.I = pk.get(m.instances, Float32Array); let at = 0;
      w.models = m.models.map(e => {
        const lods = e.lods.map(l => mesh(pk, l)), a = lods[0], c = a.size.map((s, i) => a.lo[i] + s / 2), r0 = Math.hypot(...a.size) / 2;
        const s = new Float32Array(e.n * 4), from = at; at += e.n;
        for (let i = 0; i < e.n; i++) {
          const o = (from + i) * 12; let sc = 0;
          for (let q = 0; q < 3; q++) { s[i * 4 + q] = c[0] * I[o + q] + c[1] * I[o + 3 + q] + c[2] * I[o + 6 + q] + I[o + 9 + q]; sc = Math.max(sc, Math.hypot(I[o + q * 3], I[o + q * 3 + 1], I[o + q * 3 + 2])); }
          s[i * 4 + 3] = r0 * sc;
        }
        return { lods, s, from, n: e.n, tree: e.tree };
      });
      inst = new Float32Array(at * 12);
      w.water = m.water || [];
      return w;
    };
  }

  async function loadTank(type) {
    const pk = await loadPack("tank:" + type, "dane/czolgi/" + type.replace(":", "-") + ".js"), im = await Promise.all(pk.meta.tex.map(pk.image));
    return () => ({ ...pk.meta, tex: im.map(i => image2d(i, gl.REPEAT)), parts: pk.meta.parts.map(p => mesh(pk, p)) });
  }
  const lastKey = o => Object.keys(o).at(-1);
  // Wieża i działo, które gracz miał w bitwie; gdy ich nie znamy, najlepsze dostępne.
  function outfit(model, tk) {
    const c = model.chassis[tk.kit && tk.kit[0]] || model.chassis[lastKey(model.chassis)] || [-1, [0, 0, 0]];
    let t = tk.kit && model.turrets[tk.kit[1]]; const known = !!t; t = t || model.turrets[lastKey(model.turrets)] || [-1, [0, 0, 0], {}];
    const g = known && t[2][tk.kit[2]] || t[2][lastKey(t[2])] || [-1, [-20, 10]];
    return { model, chassis: c, turret: t, gun: g };
  }

  async function load(b, say) {
    const mine = ++token; unload(false); init();
    say("Wczytuję mapę 3D…");
    const make = await loadMap(b.head.mapName); if (mine !== token) return false;
    say("Wczytuję czołgi…");
    const types = [...new Set([...b.tanks.values()].map(t => t.type))];
    const made = await Promise.all(types.map(t => loadTank(t).catch(() => null))); if (mine !== token) return false;
    world = make();
    const byType = new Map(types.map((t, i) => [t, made[i] && made[i]()]));
    for (const tk of b.tanks.values()) { const m = byType.get(tk.type); if (m) tanks.set(tk, outfit(m, tk)); }
    bake(); cam.auto = true; cam.ready = false; cam.mode = "follow"; cam.pitch = .28; cam.dist = 17; cam.zoom = 1;
    return true;
  }
  function unload(cancel = true) { if (cancel) token++; for (const f of own) f(); own = []; world = null; tanks = new Map(); if (gl) grid = patch(64); }

  function height(x, z) {
    const t = world.t, u = Math.max(0, Math.min(t.w - 1.001, (x - t.x) / t.cell)), v = Math.max(0, Math.min(t.h - 1.001, (z - t.z) / t.cell)), i = u | 0, j = v | 0, a = u - i, b = v - j, H = world.H, o = j * t.w + i;
    return (H[o] * (1 - a) + H[o + 1] * a) * (1 - b) + (H[o + t.w] * (1 - a) + H[o + t.w + 1] * a) * b;
  }
  function sunMatrix(c, r, depth) {
    const f = SUN.map(x => -x), R = norm(cross([0, 1, 0], f)), U = cross(f, R), m = new Float32Array(16);
    for (let i = 0; i < 3; i++) { m[i * 4] = R[i] / r; m[i * 4 + 1] = U[i] / r; m[i * 4 + 2] = f[i] / depth; }
    m[12] = -dot(R, c) / r; m[13] = -dot(U, c) / r; m[14] = -dot(f, c) / depth; m[15] = 1; return m;
  }
  let sunVP = new Float32Array(16), tankVP = new Float32Array(16);
  function common(p, vp, depth) {
    gl.useProgram(p.p); const u = p.u;
    gl.uniformMatrix4fv(u.uVP, false, vp); if (u.uDepth) gl.uniform1i(u.uDepth, depth ? 1 : 0);
    if (u.uSun) gl.uniform3fv(u.uSun, SUN); if (u.uEye) gl.uniform3fv(u.uEye, cam.eye);
    if (u.uSunVP) gl.uniformMatrix4fv(u.uSunVP, false, sunVP); if (u.uSunVPT) gl.uniformMatrix4fv(u.uSunVPT, false, tankVP);
    if (u.uShadow) gl.uniform1i(u.uShadow, 4); if (u.uShadowT) gl.uniform1i(u.uShadowT, 5);
    // Podczas rysowania cieni mapa cieni nie może być jednocześnie czytana.
    gl.activeTexture(gl.TEXTURE4); gl.bindTexture(gl.TEXTURE_2D, depth ? null : sunMap.t); gl.activeTexture(gl.TEXTURE5); gl.bindTexture(gl.TEXTURE_2D, depth ? null : tankMap.t);
    return u;
  }
  const bind = (unit, target, t, loc) => { gl.activeTexture(gl.TEXTURE0 + unit); gl.bindTexture(target, t); gl.uniform1i(loc, unit); };

  let F = null; // ostrosłup widzenia bieżącej kamery
  const seen = (x, y, z, r) => {
    if (!F) return 0;
    const a = x - F.e[0], b = y - F.e[1], c = z - F.e[2], d = a * F.f[0] + b * F.f[1] + c * F.f[2];
    if (d < -r || Math.abs(a * F.r[0] + b * F.r[1] + c * F.r[2]) > d * F.tx + r * F.kx || Math.abs(a * F.u[0] + b * F.u[1] + c * F.u[2]) > d * F.ty + r * F.ky) return -1;
    return Math.hypot(a, b, c);
  };
  function drawTerrain(vp, depth) {
    const u = common(P.terrain, vp, depth), t = world.t;
    bind(0, gl.TEXTURE_2D, world.hTex, u.uH); bind(1, gl.TEXTURE_2D, world.holes, u.uHoles); bind(2, gl.TEXTURE_2D, world.ground, u.uTex);
    gl.uniform4f(u.uO, t.x, t.z, t.cell, 0); gl.bindVertexArray(grid.vao);
    const mid = (t.lo + t.hi) / 2, S = 64 * t.cell, R = Math.hypot(S / 2, S / 2, (t.hi - t.lo) / 2);
    for (let j = 0; j < t.h - 1; j += 64) for (let i = 0; i < t.w - 1; i += 64) {
      const d = seen(t.x + i * t.cell + S / 2, mid, t.z + j * t.cell + S / 2, R); if (d < 0) continue;
      const l = grid.lods[!F ? 1 : d < 260 ? 0 : d < 520 ? 1 : d < 950 ? 2 : 3];
      gl.uniform2f(u.uC, i, j); gl.drawElements(gl.TRIANGLES, l[1], gl.UNSIGNED_SHORT, l[0]);
    }
  }
  function drawModels(vp, depth) {
    const u = common(P.model, vp, depth); bind(0, gl.TEXTURE_2D_ARRAY, world.layers, u.uTex); gl.uniform4f(u.uKeep, ...(F && F.keep || [0, 0, 0, 0]));
    const I = world.I, runs = []; let n = 0;
    for (const m of world.models) for (let l = 0; l < m.lods.length; l++) {
      const from = n;
      for (let i = 0; i < m.n; i++) {
        const o = i * 4, r = m.s[o + 3], d = seen(m.s[o], m.s[o + 1], m.s[o + 2], r);
        if (d < 0 || (F && r * F.z < d * .0035)) continue;
        const far = m.lods.length > 1 && F && d > (m.tree ? 70 : r * 9 + 25) * F.z ? 1 : 0;
        if (far !== l) continue;
        const q = (m.from + i) * 12; for (let k = 0; k < 12; k++) inst[n * 12 + k] = I[q + k]; n++;
      }
      if (n > from) runs.push([m.lods[l], from, n - from]);
    }
    gl.bindVertexArray(null); gl.bindBuffer(gl.ARRAY_BUFFER, ibuf); gl.bufferData(gl.ARRAY_BUFFER, inst.subarray(0, n * 12), gl.DYNAMIC_DRAW);
    for (const [g, from, count] of runs) {
      gl.bindVertexArray(g.vao);
      for (let k = 0; k < 4; k++) { gl.enableVertexAttribArray(3 + k); gl.vertexAttribPointer(3 + k, 3, gl.FLOAT, false, 48, from * 48 + k * 12); gl.vertexAttribDivisor(3 + k, 1); }
      gl.uniform3fv(u.uLo, g.lo); gl.uniform3fv(u.uSize, g.size); gl.drawElementsInstanced(gl.TRIANGLES, g.n, gl.UNSIGNED_INT, 0, count);
    }
    return n;
  }
  // Cienie mapy się nie zmieniają, więc liczymy je raz.
  function bake() {
    const b = B.box, c = [(b[0] + b[2]) / 2, (world.t.lo + world.t.hi) / 2, (b[1] + b[3]) / 2];
    sunVP = sunMatrix(c, (b[2] - b[0]) * .62, 900); F = null;
    gl.bindFramebuffer(gl.FRAMEBUFFER, sunMap.f); gl.viewport(0, 0, sunMap.n, sunMap.n); gl.enable(gl.DEPTH_TEST); gl.depthMask(true); gl.clear(gl.DEPTH_BUFFER_BIT);
    gl.enable(gl.POLYGON_OFFSET_FILL); gl.polygonOffset(1.5, 2); drawTerrain(sunVP, true); drawModels(sunVP, true); gl.disable(gl.POLYGON_OFFSET_FILL);
    gl.bindFramebuffer(gl.FRAMEBUFFER, null);
  }

  // Osie czołgu z kursu, pochylenia (dodatnie: dziób w dół) i przechyłu.
  function axes(yaw, pitch, roll) {
    const f = [Math.sin(yaw) * Math.cos(pitch), -Math.sin(pitch), Math.cos(yaw) * Math.cos(pitch)], r0 = [Math.cos(yaw), 0, -Math.sin(yaw)], u0 = cross(f, r0), c = Math.cos(roll), s = Math.sin(roll);
    return [r0.map((x, i) => x * c + u0[i] * s), u0.map((x, i) => x * c - r0[i] * s), f];
  }
  const compose = (A, p) => new Float32Array([...A[0], 0, ...A[1], 0, ...A[2], 0, ...p, 1]);
  const go = (A, p, v) => [0, 1, 2].map(i => p[i] + A[0][i] * v[0] + A[1][i] * v[1] + A[2][i] * v[2]);
  const spin = (A, yaw, pitch) => { const c = Math.cos(yaw), s = Math.sin(yaw), r = A[0].map((x, i) => x * c - A[2][i] * s), f = A[2].map((x, i) => x * c + A[0][i] * s), k = Math.cos(pitch), q = Math.sin(pitch); return [r, A[1].map((x, i) => x * k + f[i] * q), f.map((x, i) => x * k - A[1][i] * q)]; };
  function pose(tk) {
    const p = place(tk, Math.min(time, tk.dead)); if (!p) return null;
    const o = tanks.get(tk), A = axes(p.yaw, p.pitch, p.roll), base = [p.x, p.y, p.z];
    if (!o) return { p, A, base, o: null, top: go(A, base, [0, 2, 0]), T: A };
    const hull = go(A, base, o.chassis[1]), tur = go(A, hull, o.model.turretPos), T = spin(A, p.gun - p.yaw, 0), L = o.gun[1], G = spin(T, 0, tk.dead <= time ? .12 : (L[0] + (L[1] - L[0]) * p.lift) * Math.PI / 180), gun = go(T, tur, o.turret[1]);
    return { p, A, base, o, hull, tur, T, G, gun, top: tur };
  }
  function drawTanks(vp, poses, depth) {
    const u = common(P.tank, vp, depth);
    for (const [tk, q] of poses) {
      if (!q.o) continue;
      if (depth ? Math.hypot(q.base[0] - F.c[0], q.base[2] - F.c[2]) > 90 : seen(...q.base, 9) < 0) continue;
      const c = tk === B.me ? [1, .7, .15] : ally(tk) ? [.1, .8, .3] : [1, .15, .06], dead = time >= tk.dead;
      gl.uniform4f(u.uTeam, ...c, dead ? 0 : tk === sel ? .15 : .1); gl.uniform1f(u.uDead, dead ? 1 : 0); gl.uniform1f(u.uGhost, q.p.vis || dead ? 0 : .5);
      const one = (i, A, at) => {
        const m = q.o.model.parts[i]; if (!m) return;
        gl.uniformMatrix4fv(u.uM, false, compose(A, at)); gl.uniform3fv(u.uLo, m.lo); gl.uniform3fv(u.uSize, m.size); gl.bindVertexArray(m.vao);
        for (const [s, n, t, track] of m.g) { gl.uniform1f(u.uScroll, track ? q.p.run * .55 % 1 : 0); bind(0, gl.TEXTURE_2D, q.o.model.tex[t], u.uTex); gl.drawElements(gl.TRIANGLES, n, gl.UNSIGNED_INT, s * 4); }
      };
      one(q.o.chassis[0], q.A, q.base); one(q.o.model.hull, q.A, q.hull); one(q.o.turret[0], q.T, q.tur); one(q.o.gun[0], q.G, q.gun);
    }
  }

  function moveCamera(dt, poses) {
    const q = sel && poses.get(sel), look = a => [Math.sin(a) * Math.cos(cam.pitch), -Math.sin(cam.pitch), Math.cos(a) * Math.cos(cam.pitch)];
    const move = [(keys.has("KeyD") ? 1 : 0) - (keys.has("KeyA") ? 1 : 0), (keys.has("KeyE") ? 1 : 0) - (keys.has("KeyQ") ? 1 : 0), (keys.has("KeyW") ? 1 : 0) - (keys.has("KeyS") ? 1 : 0)];
    if (cam.mode !== "free" && move.some(x => x)) setMode("free");
    let fov = .95;
    if (cam.mode === "free" || !q) {
      const f = look(cam.yaw), r = [Math.cos(cam.yaw), 0, -Math.sin(cam.yaw)], v = (keys.has("ShiftLeft") || keys.has("ShiftRight") ? 110 : 35) * dt;
      cam.x += (f[0] * move[2] + r[0] * move[0]) * v; cam.y += (f[1] * move[2] + move[1]) * v; cam.z += (f[2] * move[2] + r[2] * move[0]) * v;
      cam.y = Math.max(cam.y, height(cam.x, cam.z) + 1.2); cam.eye = [cam.x, cam.y, cam.z]; fov /= cam.zoom;
    } else {
      const aim = q.G ? q.G[2] : q.A[2];
      if (cam.auto || cam.mode === "gun") {
        const k = cam.ready ? 1 - Math.exp(-dt * (cam.mode === "gun" ? 14 : 4)) : 1;
        cam.yaw = turn(cam.yaw, Math.atan2(aim[0], aim[2]), k); if (cam.mode === "gun") cam.pitch += (-Math.asin(aim[1]) - cam.pitch) * k;
      }
      const f = look(cam.yaw), k = cam.ready ? 1 - Math.exp(-dt * 18) : 1;
      if (cam.mode === "gun") { cam.eye = q.gun ? go(q.T, q.gun, [0, .35, .4]) : go(q.A, q.base, [0, 2.4, 0]); fov = .95 / Math.max(2, cam.zoom * 2); }
      else {
        const to = [q.base[0], q.base[1] + 2.6, q.base[2]]; cam.at = cam.at && cam.ready && Math.hypot(to[0] - cam.at[0], to[2] - cam.at[2]) < 60 ? cam.at.map((x, i) => x + (to[i] - x) * k) : to;
        cam.eye = cam.at.map((x, i) => x - f[i] * cam.dist); cam.eye[1] = Math.max(cam.eye[1] + 1.2, height(cam.eye[0], cam.eye[2]) + 1);
      }
      [cam.x, cam.y, cam.z] = cam.eye;
    }
    cam.ready = true;
    const c = $("gl"), a = c.width / c.height, f = look(cam.yaw), r = [Math.cos(cam.yaw), 0, -Math.sin(cam.yaw)], U = cross(f, r), ty = Math.tan(fov / 2), tx = ty * a, n = .25, z = 3000, A = (z + n) / (z - n), m = new Float32Array(16), e = cam.eye;
    for (let i = 0; i < 3; i++) { m[i * 4] = r[i] / tx; m[i * 4 + 1] = U[i] / ty; m[i * 4 + 2] = f[i] * A; m[i * 4 + 3] = f[i]; }
    m[12] = -dot(r, e) / tx; m[13] = -dot(U, e) / ty; m[14] = -dot(f, e) * A - 2 * z * n / (z - n); m[15] = -dot(f, e);
    F = { e, f, r, u: U, tx, ty, kx: Math.hypot(1, tx), ky: Math.hypot(1, ty), z: Math.tan(.475) / ty, vp: m, c: q ? q.base : e, keep: q && cam.mode === "follow" ? [q.base[0], q.base[1] + 1.5, q.base[2], 3.2] : null };
    return m;
  }

  const arc = (s, k) => { const T = s.end - s.t; return [s.x + (s.ex - s.x) * k, s.y + (s.ey - s.y) * k + .5 * s.g * T * T * k * (1 - k), s.z + (s.ez - s.z) * k]; };
  function effects(vp, poses) {
    const L = [], S = [], put = (p, size, r, g2, b, a) => S.push(...p, size, r, g2, b, a);
    for (const s of B.shots) {
      const a = time - s.t; if (a < 0 || a > s.end - s.t + 1.6) continue;
      const v = norm([s.vx, s.vy, s.vz]), m = [s.x + v[0], s.y + v[1], s.z + v[2]];
      if (a < .12) put(m, 5, 1, .75, .3, 1 - a / .12);
      if (a < 1.4) for (let i = 0; i < 3; i++) put([m[0] + v[0] * (i + a * 2), m[1] + a * .8, m[2] + v[2] * (i + a * 2)], 1.5 + a * 4, .55, .54, .5, .3 * (1 - a / 1.4));
      const k = a / (s.end - s.t);
      if (k < 1) { const c = s.by === B.me ? [1, .85, .3] : ally(s.by) ? [.5, 1, .6] : [1, .5, .3], p = arc(s, k), t = arc(s, Math.max(0, k - 28 / Math.max(28, Math.hypot(s.ex - s.x, s.ez - s.z)))); L.push(...t, ...c, 0, ...p, ...c, 1); put(p, 1.1, 1, .85, .5, 1); }
      else if (s.hit) { const h = time - s.end; if (h < .18) put([s.ex, s.ey, s.ez], 7, 1, .6, .2, 1 - h / .18); if (h < 1.6) for (let i = 0; i < 4; i++) put([s.ex + Math.sin(i * 2.4) * h * 1.6, s.ey + h * (1 + i * .5), s.ez + Math.cos(i * 2.4) * h * 1.6], 2 + h * 3, .38, .35, .3, .4 * (1 - h / 1.6)); }
    }
    for (const [tk, q] of poses) if (time >= tk.dead) {
      const a = time - tk.dead; if (a < .5) put(q.top, 14 * (1 + a), 1, .55, .15, 1 - a / .5);
      for (let i = 0; i < 12; i++) { const k = (time * .16 + i / 12) % 1; if (a < k * 6) continue; put([q.top[0] + k * 5 + Math.sin(i * 5) * .5, q.top[1] + k * 15, q.top[2] + k * 2 + Math.cos(i * 3) * .5], 2.5 + k * 7, .05, .05, .05, .5 * (1 - k) * Math.min(1, k * 6)); }
      if (a < 40) for (let i = 0; i < 3; i++) put([q.top[0] + Math.sin(time * 7 + i * 2) * .3, q.top[1] + .3 + i * .5, q.top[2]], 2.2 - i * .4, 1, .45, .1, .5 * (1 - a / 40));
    }
    gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA); gl.depthMask(false); gl.bindVertexArray(null); gl.bindBuffer(gl.ARRAY_BUFFER, dyn);
    for (let i = 1; i < 8; i++) gl.disableVertexAttribArray(i);
    const run = (pr, data, w, mode, n0) => { if (!data.length) return; gl.useProgram(pr.p); gl.uniformMatrix4fv(pr.u.uVP, false, vp); if (pr.u.uPx) gl.uniform1f(pr.u.uPx, $("gl").height / 2 / F.ty); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(data), gl.DYNAMIC_DRAW); gl.enableVertexAttribArray(0); gl.vertexAttribPointer(0, n0, gl.FLOAT, false, w * 4, 0); gl.enableVertexAttribArray(1); gl.vertexAttribPointer(1, 4, gl.FLOAT, false, w * 4, n0 * 4); gl.drawArrays(mode, 0, data.length / w); };
    run(P.line, L, 7, gl.LINES, 3); run(P.spark, S, 8, gl.POINTS, 4);
    gl.disable(gl.BLEND); gl.depthMask(true);
  }

  const project = p => { const m = F.vp, w = m[3] * p[0] + m[7] * p[1] + m[11] * p[2] + m[15]; if (w < .5) return null; const o = $("ov"); return [((m[0] * p[0] + m[4] * p[1] + m[8] * p[2] + m[12]) / w * .5 + .5) * o.clientWidth, (.5 - (m[1] * p[0] + m[5] * p[1] + m[9] * p[2] + m[13]) / w * .5) * o.clientHeight, w]; };
  function overlay(poses) {
    const o = $("ov"), d = devicePixelRatio || 1, W = Math.round(o.clientWidth * d), H = Math.round(o.clientHeight * d); if (o.width !== W || o.height !== H) { o.width = W; o.height = H; }
    const g2 = o.getContext("2d"); g2.setTransform(d, 0, 0, d, 0, 0); g2.clearRect(0, 0, W, H); g2.textAlign = "center"; g2.lineJoin = "round";
    const text = (s, x, y, c, f = "600 12px system-ui") => { g2.font = f; g2.lineWidth = 3; g2.strokeStyle = "#0009"; g2.strokeText(s, x, y); g2.fillStyle = c; g2.fillText(s, x, y); };
    for (const [tk, q] of poses) {
      if (time >= tk.dead || (cam.mode === "gun" && tk === sel)) continue;
      const s = project([q.top[0], q.top[1] + 2.4, q.top[2]]); if (!s) continue;
      const c = color(tk), w = 56, f = tk.max ? health(tk, time) / tk.max : 1, far = s[2] > 450;
      g2.globalAlpha = q.p.vis ? 1 : .45;
      if (showNames || tk === sel) { text(tk.tank, s[0], s[1] - 8, c); if (!far) text(tk.name, s[0], s[1] - 22, "#e8e6df", "500 11px system-ui"); }
      g2.fillStyle = "#000a"; g2.fillRect(s[0] - w / 2 - 1, s[1] - 4, w + 2, 6); g2.fillStyle = c; g2.fillRect(s[0] - w / 2, s[1] - 3, w * Math.min(1, f), 4); g2.globalAlpha = 1;
    }
    for (const h of B.hits) { const a = time - h.t, q = poses.get(h.a); if (a < 0 || a > 1.8 || !q) continue; const s = project([q.top[0], q.top[1] + 3.4, q.top[2]]); if (!s) continue; g2.globalAlpha = 1 - a / 1.8; text("-" + h.dmg, s[0] + 34, s[1] - 12 - a * 26, "#fff", "700 16px system-ui"); g2.globalAlpha = 1; }
    if (cam.mode === "gun") { const x = o.clientWidth / 2, y = o.clientHeight / 2; g2.strokeStyle = "#ffffffc0"; g2.lineWidth = 1.5; g2.beginPath(); g2.arc(x, y, 26, 0, 7); for (const [a, b] of [[1, 0], [-1, 0], [0, 1], [0, -1]]) { g2.moveTo(x + a * 34, y + b * 34); g2.lineTo(x + a * 62, y + b * 62); } g2.stroke(); }
  }

  function frame(dt) {
    if (!world || !B) return;
    const c = $("gl"), d = Math.min(devicePixelRatio || 1, 2), W = Math.round(c.clientWidth * d), H = Math.round(c.clientHeight * d); if (!W || !H) return; if (c.width !== W || c.height !== H) { c.width = W; c.height = H; }
    const poses = new Map(); for (const tk of B.tanks.values()) { const q = pose(tk); if (q) poses.set(tk, q); }
    const vp = moveCamera(dt, poses), main = F;
    gl.enable(gl.DEPTH_TEST); gl.depthFunc(gl.LEQUAL);
    tankVP = sunMatrix(main.c, 90, 300); gl.bindFramebuffer(gl.FRAMEBUFFER, tankMap.f); gl.viewport(0, 0, tankMap.n, tankMap.n); gl.clear(gl.DEPTH_BUFFER_BIT); drawTanks(tankVP, poses, true); gl.bindFramebuffer(gl.FRAMEBUFFER, null);
    gl.viewport(0, 0, W, H); gl.clear(gl.DEPTH_BUFFER_BIT | gl.COLOR_BUFFER_BIT);
    drawTanks(vp, poses, false); stats.objects = drawModels(vp, false); drawTerrain(vp, false);
    gl.bindVertexArray(null); gl.useProgram(P.sky.p); const s = P.sky.u; gl.uniform3fv(s.uR, F.r); gl.uniform3fv(s.uU, F.u); gl.uniform3fv(s.uF, F.f); gl.uniform2f(s.uT, F.tx, F.ty); gl.uniform3fv(s.uSun, SUN); gl.drawArrays(gl.TRIANGLES, 0, 3);
    if (world.water.length) { const u = common(P.water, vp, false); gl.bindVertexArray(null); gl.uniform1f(u.uTime, time); gl.enable(gl.BLEND); gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA); gl.depthMask(false); for (const w of world.water) { gl.uniform3f(u.uA, w[0], w[1], w[2]); gl.uniform3f(u.uB, w[3], w[4], w[5]); gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4); } gl.disable(gl.BLEND); gl.depthMask(true); }
    effects(vp, poses); overlay(poses);
  }
  const stats = { objects: 0 };
  function setMode(m) { if (m === "free" && cam.mode !== "free") cam.zoom = 1; if (m !== "free") { cam.auto = true; cam.ready = false; if (m === "follow") cam.pitch = .28; } cam.mode = m; for (const b of document.querySelectorAll("[data-cam]")) b.setAttribute("aria-pressed", b.dataset.cam === m); }
  return {
    cam, keys, load, unload, frame, setMode, stats, height: (x, z) => height(x, z), get ready() { return !!world; }, get models() { return tanks; }, error: () => gl && gl.getError(), pose,
    drag(dx, dy) { if (cam.mode === "gun") return; cam.auto = false; const k = .005 / cam.zoom; cam.yaw += dx * k; cam.pitch = Math.max(-1.2, Math.min(1.5, cam.pitch + dy * k)); },
    wheel(d) { const k = Math.exp(d * .0012); if (cam.mode === "follow") cam.dist = Math.max(6, Math.min(400, cam.dist * k)); else cam.zoom = Math.max(1, Math.min(8, cam.zoom / k)); },
    jump(x, z) { setMode("free"); cam.x = x; cam.z = z; cam.y = height(x, z) + 45; cam.pitch = .6; },
  };
})();
