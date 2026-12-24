'use strict';
// A small WebGL viewer for the games' models: drag to turn, wheel to zoom. No libraries.
function modelViewer(model, width, height) {
  const canvas = el('canvas', {width: width || 520, height: height || 300});
  const gl = canvas.getContext('webgl');
  if (!gl) return el('div', {class: 'card'}, 'This browser cannot draw 3D (WebGL is off).');
  const shader = (type, src) => { const s = gl.createShader(type); gl.shaderSource(s, src); gl.compileShader(s); return s; };
  const prog = gl.createProgram();
  gl.attachShader(prog, shader(gl.VERTEX_SHADER,
    'attribute vec3 p,n;attribute vec2 t;uniform mat4 m;uniform mat3 r;varying vec3 vn;varying vec2 vt;' +
    'void main(){gl_Position=m*vec4(p,1.0);vn=r*n;vt=t;gl_PointSize=7.0;}'));
  gl.attachShader(prog, shader(gl.FRAGMENT_SHADER,
    'precision mediump float;varying vec3 vn;varying vec2 vt;uniform sampler2D s;uniform vec4 flat_;' +
    'void main(){if(flat_.a>0.0){gl_FragColor=flat_;return;}' +
    'float l=0.6+0.7*abs(dot(normalize(vn),normalize(vec3(0.4,0.7,0.6))));' +
    'vec4 c=texture2D(s,vt);gl_FragColor=vec4(c.rgb*l,1.0);}'));
  gl.linkProgram(prog);
  gl.useProgram(prog);
  const loc = n => gl.getAttribLocation(prog, n), uni = n => gl.getUniformLocation(prog, n);

  const lo = [1e9, 1e9, 1e9], hi = [-1e9, -1e9, -1e9];
  const meshes = model.parts.map(part => {
    const P = [], N = [], T = [], normals = part.verts.map(() => [0, 0, 0]);
    const tris = [];
    for (const f of part.faces) for (let k = 1; k < f.length - 1; k++) tris.push([f[0], f[k], f[k + 1]]);
    for (const [a, b, c] of tris) {
      const A = part.verts[a], B = part.verts[b], C = part.verts[c];
      if (!A || !B || !C) continue;
      const u = B.map((v, i) => v - A[i]), w = C.map((v, i) => v - A[i]);
      const n = [u[1] * w[2] - u[2] * w[1], u[2] * w[0] - u[0] * w[2], u[0] * w[1] - u[1] * w[0]];
      for (const i of [a, b, c]) for (let j = 0; j < 3; j++) normals[i][j] += n[j];
    }
    const uv = part.uvs.length === part.verts.length;
    for (const tri of tris) for (const i of tri) {
      const v = part.verts[i];
      if (!v) continue;
      P.push(...v); N.push(...normals[i]); T.push(...(uv ? part.uvs[i] : [0, 0]));
      for (let j = 0; j < 3; j++) { lo[j] = Math.min(lo[j], v[j]); hi[j] = Math.max(hi[j], v[j]); }
    }
    const buffer = data => { const b = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, b); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(data), gl.STATIC_DRAW); return b; };
    const tex = gl.createTexture();
    gl.bindTexture(gl.TEXTURE_2D, tex);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, 1, 1, 0, gl.RGBA, gl.UNSIGNED_BYTE, new Uint8Array([150, 150, 155, 255]));
    if (part.texture) {
      const img = new Image();
      img.onload = () => {
        gl.bindTexture(gl.TEXTURE_2D, tex);
        const pow2 = v => (v & (v - 1)) === 0;
        gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, img);
        if (pow2(img.width) && pow2(img.height)) gl.generateMipmap(gl.TEXTURE_2D);
        else for (const k of [gl.TEXTURE_WRAP_S, gl.TEXTURE_WRAP_T]) gl.texParameteri(gl.TEXTURE_2D, k, gl.CLAMP_TO_EDGE);
        if (!(pow2(img.width) && pow2(img.height))) gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
        draw();
      };
      img.src = part.texture.startsWith('data:') ? part.texture : '/texture?' + q({name: part.texture});
    }
    return {p: buffer(P), n: buffer(N), t: buffer(T), count: P.length / 3, tex};
  });
  const centre = lo.map((v, i) => (v + hi[i]) / 2);
  const size = Math.max(...hi.map((v, i) => v - lo[i])) || 1;
  const dots = gl.createBuffer();
  gl.bindBuffer(gl.ARRAY_BUFFER, dots);
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array((model.points || []).flatMap(p => [p[1], p[2], p[3]])), gl.STATIC_DRAW);

  // start side on: the games point barrels along +Z
  let yaw = model.yaw ?? -Math.PI / 2, pitch = 0, zoom = 1, showPoints = false;
  function draw() {
    const cy = Math.cos(yaw), sy = Math.sin(yaw), cx = Math.cos(pitch), sx = Math.sin(pitch);
    const R = [cy, sx * sy, -cx * sy, 0, cx, sx, sy, -sx * cy, cx * cy];   // column major
    const s = 1.9 / size * zoom, ax = canvas.height / canvas.width;
    const M = [R[0] * s * ax, R[1] * s, -R[2] * s * .2, 0, R[3] * s * ax, R[4] * s, -R[5] * s * .2, 0,
      R[6] * s * ax, R[7] * s, -R[8] * s * .2, 0, 0, 0, 0, 1];
    for (let row = 0; row < 3; row++) M[12 + row] = -(M[row] * centre[0] + M[4 + row] * centre[1] + M[8 + row] * centre[2]);
    gl.viewport(0, 0, canvas.width, canvas.height);
    gl.clearColor(...(model.background || [.063, .067, .078]), 1);
    gl.enable(gl.DEPTH_TEST);
    gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    gl.uniformMatrix4fv(uni('m'), false, M);
    gl.uniformMatrix3fv(uni('r'), false, R);
    gl.uniform4f(uni('flat_'), 0, 0, 0, 0);
    const bind = (name, buf, n) => { const l = loc(name); gl.bindBuffer(gl.ARRAY_BUFFER, buf); gl.enableVertexAttribArray(l); gl.vertexAttribPointer(l, n, gl.FLOAT, false, 0, 0); };
    for (const m of meshes) {
      bind('p', m.p, 3); bind('n', m.n, 3); bind('t', m.t, 2);
      gl.bindTexture(gl.TEXTURE_2D, m.tex);
      gl.drawArrays(gl.TRIANGLES, 0, m.count);
    }
    if (showPoints && model.points?.length) {
      gl.disable(gl.DEPTH_TEST);
      gl.disableVertexAttribArray(loc('n')); gl.disableVertexAttribArray(loc('t'));
      bind('p', dots, 3);
      gl.uniform4f(uni('flat_'), .95, .3, .5, 1);
      gl.drawArrays(gl.POINTS, 0, model.points.length);
    }
  }
  let last = null;
  canvas.onpointerdown = e => { last = [e.clientX, e.clientY]; canvas.setPointerCapture(e.pointerId); };
  canvas.onpointerup = () => last = null;
  canvas.onpointermove = e => {
    if (!last) return;
    yaw += (e.clientX - last[0]) / 90; pitch = Math.max(-1.5, Math.min(1.5, pitch + (e.clientY - last[1]) / 90));
    last = [e.clientX, e.clientY]; draw();
  };
  canvas.onwheel = e => { e.preventDefault(); zoom = Math.max(.3, Math.min(8, zoom * (e.deltaY < 0 ? 1.12 : .89))); draw(); };
  setTimeout(draw, 0);
  const names = (model.points || []).map(p => p[0]).join(', ');
  return el('div', {}, canvas, el('div', {class: 'dim'}, 'Drag to turn, wheel to zoom. ',
    names ? el('label', {}, el('input', {type: 'checkbox', onchange: e => { showPoints = e.target.checked; draw(); }}), ' show attach points (' + names + ')') : ''));
}
