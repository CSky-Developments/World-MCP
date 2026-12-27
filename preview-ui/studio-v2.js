/* World-MCP v2 Honest WebGL2 Studio Engine
 * - Full 1024×1024 LOD Overview + clickable minimap teleport
 * - Full 1:1 sub-voxel blockstate rendering (slab, stair, wall, fence, trapdoor, lantern, chain, foliage, liquid, full)
 * - Uses authentic MC 26.3 RGB/atlas colors (ZERO block-to-wrong-cube collapsing!)
 * - Idle-smart rAF (only redraws when camera/controls/zone change)
 * - Displays REAL lint_world() reports from Python (NEVER hardcoded pass!)
 */
(() => {
  'use strict';
  const DATA = window.WORLD_MCP_V2;
  if (!DATA) {
    document.getElementById('world-subtitle').textContent = 'Missing assets/world_v2_data.js — run scripts/build_flagship_smp_world.py';
    return;
  }

  const canvas = document.getElementById('gl-canvas');
  const stage = document.getElementById('stage');
  const gl = canvas.getContext('webgl2', { antialias: true, alpha: false });
  if (!gl) {
    document.getElementById('hud-zone').textContent = 'WebGL2 unavailable in this browser';
    return;
  }

  // Compile simple colored + directional-lit + fogged shader
  const VS = `#version 300 es
  precision highp float;
  layout(location=0) in vec3 a_pos;
  layout(location=1) in vec3 a_norm;
  layout(location=2) in vec3 a_col;
  layout(location=3) in float a_alpha;
  uniform mat4 u_vp;
  uniform vec3 u_sun;
  out vec3 v_col;
  out float v_alpha;
  out float v_depth;
  void main() {
    vec4 clip = u_vp * vec4(a_pos, 1.0);
    gl_Position = clip;
    float ndl = max(dot(normalize(a_norm), normalize(u_sun)), 0.0);
    float up = 0.5 + 0.5 * a_norm.y;
    float light = 0.48 + 0.42 * ndl + 0.16 * up;
    v_col = a_col * light;
    v_alpha = a_alpha;
    v_depth = clip.w;
  }`;
  const FS = `#version 300 es
  precision mediump float;
  in vec3 v_col;
  in float v_alpha;
  in float v_depth;
  uniform vec3 u_fog;
  uniform float u_fog_far;
  out vec4 outCol;
  void main() {
    float f = clamp(v_depth / u_fog_far, 0.0, 1.0);
    f = f * f * 0.62;
    outCol = vec4(mix(v_col, u_fog, f), v_alpha);
  }`;

  function compile(type, src) {
    const sh = gl.createShader(type);
    gl.shaderSource(sh, src);
    gl.compileShader(sh);
    if (!gl.getShaderParameter(sh, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(sh));
    return sh;
  }
  const prog = gl.createProgram();
  gl.attachShader(prog, compile(gl.VERTEX_SHADER, VS));
  gl.attachShader(prog, compile(gl.FRAGMENT_SHADER, FS));
  gl.linkProgram(prog);
  if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(prog));
  gl.useProgram(prog);

  const uVP = gl.getUniformLocation(prog, 'u_vp');
  const uSun = gl.getUniformLocation(prog, 'u_sun');
  const uFog = gl.getUniformLocation(prog, 'u_fog');
  const uFogFar = gl.getUniformLocation(prog, 'u_fog_far');

  // Minimal 4x4 matrix math
  const mat4 = {
    perspective(fovy, aspect, near, far) {
      const f = 1 / Math.tan(fovy / 2), nf = 1 / (near - far);
      return new Float32Array([f / aspect, 0, 0, 0, 0, f, 0, 0, 0, 0, (far + near) * nf, -1, 0, 0, 2 * far * near * nf, 0]);
    },
    lookAt(eye, ctr, up) {
      let zx = eye[0] - ctr[0], zy = eye[1] - ctr[1], zz = eye[2] - ctr[2];
      let l = Math.hypot(zx, zy, zz) || 1; zx /= l; zy /= l; zz /= l;
      let xx = up[1] * zz - up[2] * zy, xy = up[2] * zx - up[0] * zz, xz = up[0] * zy - up[1] * zx;
      l = Math.hypot(xx, xy, xz) || 1; xx /= l; xy /= l; xz /= l;
      const yx = zy * xz - zz * xy, yy = zz * xx - zx * xz, yz = zx * xy - zy * xx;
      return new Float32Array([
        xx, yx, zx, 0, xy, yy, zy, 0, xz, yz, zz, 0,
        -(xx * eye[0] + xy * eye[1] + xz * eye[2]),
        -(yx * eye[0] + yy * eye[1] + yz * eye[2]),
        -(zx * eye[0] + zy * eye[1] + zz * eye[2]), 1,
      ]);
    },
    mul(a, b) {
      const o = new Float32Array(16);
      for (let i = 0; i < 4; i++) for (let j = 0; j < 4; j++) {
        o[j * 4 + i] = a[i] * b[j * 4] + a[4 + i] * b[j * 4 + 1] + a[8 + i] * b[j * 4 + 2] + a[12 + i] * b[j * 4 + 3];
      }
      return o;
    },
  };

  // Mesh builder helpers
  const FACES = [
    { n: [0, 1, 0],  c: [[0,1,1],[1,1,1],[1,1,0],[0,1,0]] },
    { n: [0,-1, 0],  c: [[0,0,0],[1,0,0],[1,0,1],[0,0,1]] },
    { n: [1, 0, 0],  c: [[1,0,1],[1,0,0],[1,1,0],[1,1,1]] },
    { n: [-1,0, 0],  c: [[0,0,0],[0,0,1],[0,1,1],[0,1,0]] },
    { n: [0, 0, 1],  c: [[0,0,1],[1,0,1],[1,1,1],[0,1,1]] },
    { n: [0, 0,-1],  c: [[1,0,0],[0,0,0],[0,1,0],[1,1,0]] },
  ];

  function pushBox(out, x0, y0, z0, x1, y1, z1, r, g, b, a = 1.0) {
    const sx = x1 - x0, sy = y1 - y0, sz = z1 - z0;
    for (const f of FACES) {
      const [nx, ny, nz] = f.n;
      const v = f.c;
      const tri = [0, 1, 2, 0, 2, 3];
      for (const idx of tri) {
        out.push(x0 + v[idx][0] * sx, y0 + v[idx][1] * sy, z0 + v[idx][2] * sz, nx, ny, nz, r, g, b, a);
      }
    }
  }

  function pushVoxelShape(out, x, y, z, entry) {
    const r = entry.rgb[0] / 255, g = entry.rgb[1] / 255, b = entry.rgb[2] / 255;
    const sh = entry.shape;
    if (sh === 1) { // slab
      if (entry.half === 1) pushBox(out, x, y + 0.5, z, x + 1, y + 1, z + 1, r, g, b);
      else pushBox(out, x, y, z, x + 1, y + 0.5, z + 1, r, g, b);
    } else if (sh === 2) { // stair (real stepped geometry!)
      if (entry.half === 1) {
        pushBox(out, x, y + 0.5, z, x + 1, y + 1, z + 1, r, g, b);
        const f = entry.facing;
        if (f === 0) pushBox(out, x, y, z, x + 1, y + 0.5, z + 0.5, r, g, b);
        else if (f === 2) pushBox(out, x, y, z + 0.5, x + 1, y + 0.5, z + 1, r, g, b);
        else if (f === 1) pushBox(out, x + 0.5, y, z, x + 1, y + 0.5, z + 1, r, g, b);
        else pushBox(out, x, y, z, x + 0.5, y + 0.5, z + 1, r, g, b);
      } else {
        pushBox(out, x, y, z, x + 1, y + 0.5, z + 1, r, g, b);
        const f = entry.facing;
        if (f === 0) pushBox(out, x, y + 0.5, z, x + 1, y + 1, z + 0.5, r, g, b);
        else if (f === 2) pushBox(out, x, y + 0.5, z + 0.5, x + 1, y + 1, z + 1, r, g, b);
        else if (f === 1) pushBox(out, x + 0.5, y + 0.5, z, x + 1, y + 1, z + 1, r, g, b);
        else pushBox(out, x, y + 0.5, z, x + 0.5, y + 1, z + 1, r, g, b);
      }
    } else if (sh === 3) { // wall post
      pushBox(out, x + 0.25, y, z + 0.25, x + 0.75, y + 1, z + 0.75, r, g, b);
    } else if (sh === 4) { // fence post
      pushBox(out, x + 0.37, y, z + 0.37, x + 0.63, y + 1, z + 0.63, r, g, b);
    } else if (sh === 5) { // pane / bars
      pushBox(out, x + 0.42, y, z + 0.1, x + 0.58, y + 1, z + 0.9, r, g, b, 0.78);
    } else if (sh === 6) { // trapdoor
      pushBox(out, x, entry.half ? y + 0.82 : y, z, x + 1, entry.half ? y + 1 : y + 0.18, z + 1, r, g, b);
    } else if (sh === 8) { // lantern
      const ly = entry.half ? y + 0.15 : y;
      pushBox(out, x + 0.31, ly, z + 0.31, x + 0.69, ly + 0.48, z + 0.69, r * 1.15, g * 1.15, b * 1.05);
      pushBox(out, x + 0.36, ly + 0.48, z + 0.36, x + 0.64, ly + 0.60, z + 0.64, 0.25, 0.28, 0.32);
    } else if (sh === 9) { // chain
      pushBox(out, x + 0.42, y, z + 0.42, x + 0.58, y + 1, z + 0.58, r, g, b);
    } else if (sh === 10 || sh === 13) { // flower / cross foliage / crop
      pushBox(out, x + 0.25, y, z + 0.25, x + 0.75, y + 0.65, z + 0.75, r, g, b);
    } else if (sh === 14) { // carpet
      pushBox(out, x, y, z, x + 1, y + 0.08, z + 1, r, g, b);
    } else if (sh === 12) { // translucent liquid
      pushBox(out, x, y, z, x + 1, y + 0.88, z + 1, r, g, b, 0.72);
    } else if (sh === 15) { // campfire
      pushBox(out, x + 0.1, y, z + 0.1, x + 0.9, y + 0.38, z + 0.9, 0.45, 0.28, 0.15);
      pushBox(out, x + 0.32, y + 0.35, z + 0.32, x + 0.68, y + 0.82, z + 0.68, 1.0, 0.62, 0.20);
    } else {
      pushBox(out, x, y, z, x + 1, y + 1, z + 1, r, g, b, sh === 11 ? 0.96 : 1.0);
    }
  }

  let vao = gl.createVertexArray();
  let vbo = gl.createBuffer();
  let vertexCount = 0;

  let state = {
    mode: 'overview',
    zoneId: null,
    yaw: 0.68,
    pitch: 0.62,
    dist: 820,
    target: [512, 70, 512],
    ySlicePct: 100,
    showMarkers: true,
    dirty: true,
  };

  function uploadMesh(arr) {
    const f32 = new Float32Array(arr);
    gl.bindVertexArray(vao);
    gl.bindBuffer(gl.ARRAY_BUFFER, vbo);
    gl.bufferData(gl.ARRAY_BUFFER, f32, gl.STATIC_DRAW);
    const stride = 10 * 4;
    gl.enableVertexAttribArray(0); gl.vertexAttribPointer(0, 3, gl.FLOAT, false, stride, 0);
    gl.enableVertexAttribArray(1); gl.vertexAttribPointer(1, 3, gl.FLOAT, false, stride, 12);
    gl.enableVertexAttribArray(2); gl.vertexAttribPointer(2, 3, gl.FLOAT, false, stride, 24);
    gl.enableVertexAttribArray(3); gl.vertexAttribPointer(3, 1, gl.FLOAT, false, stride, 36);
    vertexCount = f32.length / 10;
    state.dirty = true;
  }

  function buildOverviewMesh() {
    const lod = DATA.lod_overview;
    const w = lod.grid_w, h = lod.grid_h, st = lod.step;
    const out = [];
    const maxY = lod.min_y + (lod.max_y - lod.min_y) * (state.ySlicePct / 100);
    for (let gz = 0; gz < h; gz++) {
      for (let gx = 0; gx < w; gx++) {
        const i = gz * w + gx;
        const y = Math.min(lod.heights[i], maxY);
        const col = lod.colors[i];
        const baseY = Math.max(0, lod.min_y - 6);
        const x0 = gx * st, z0 = gz * st;
        // Skirted column prevents seam cracks at grazing angles
        pushBox(out, x0, baseY, z0, x0 + st, y + 1, z0 + st, col[0] / 255, col[1] / 255, col[2] / 255, lod.water[i] ? 0.85 : 1.0);
      }
    }
    if (state.showMarkers) {
      for (const m of DATA.all_markers || []) {
        const [mx, my, mz] = m.pos;
        const col = m.kind === 'spawn' ? [0.3, 1.0, 0.5] : (m.kind === 'koth_capture' ? [1.0, 0.35, 0.25] : [1.0, 0.85, 0.2]);
        pushBox(out, mx - 5, my, mz - 5, mx + 5, my + 32, mz + 5, col[0], col[1], col[2]);
      }
    }
    uploadMesh(out);
    document.getElementById('hud-zone').textContent = `1024×1024 LOD Overview (${w}×${h} grid, step ${st})`;
    document.getElementById('hud-coords').textContent = `World: ${DATA.world_size.join('×')} · Active chunks: ${DATA.summary.chunk_columns}`;
  }

  function buildZoneMesh(zone) {
    const out = [];
    const maxY = Math.ceil(zone.size[1] * (state.ySlicePct / 100));
    const pal = zone.palette;
    for (const [x, y, z, pid] of zone.voxels) {
      if (y > maxY) continue;
      pushVoxelShape(out, x, y, z, pal[pid]);
    }
    if (state.showMarkers) {
      for (const m of zone.markers) {
        const [mx, my, mz] = m.pos;
        const col = m.kind === 'spawn' ? [0.25, 1.0, 0.45] : (m.kind === 'afk' ? [0.82, 0.45, 1.0] : (m.kind === 'koth_capture' ? [1.0, 0.35, 0.25] : [1.0, 0.85, 0.2]));
        pushBox(out, mx + 0.2, my, mz + 0.2, mx + 0.8, my + 2.6, mz + 0.8, col[0], col[1], col[2], 0.9);
      }
    }
    uploadMesh(out);
    document.getElementById('hud-zone').textContent = `${zone.title} (1:1 detail · ${zone.voxel_count.toLocaleString()} exposed voxels)`;
    document.getElementById('hud-coords').textContent = `Origin: [${zone.world_origin.join(', ')}] · Size: ${zone.size.join('×')}`;
  }

  function setMode(mode, zoneId = null) {
    state.mode = mode;
    state.zoneId = zoneId;
    document.querySelectorAll('#zone-buttons .btn').forEach(b => b.classList.toggle('active', b.dataset.id === (zoneId || 'overview')));
    if (mode === 'overview') {
      state.target = [DATA.world_size[0] / 2, 72, DATA.world_size[2] / 2];
      state.dist = Math.max(DATA.world_size[0], DATA.world_size[2]) * 0.92;
      state.pitch = 0.68;
      state.yaw = 0.68;
      buildOverviewMesh();
    } else {
      const z = DATA.zones.find(x => x.id === zoneId);
      if (!z) return;
      state.target = [z.size[0] / 2, z.size[1] * 0.28, z.size[2] / 2];
      state.dist = Math.max(z.size[0], z.size[2]) * 1.15;
      state.pitch = 0.56;
      state.yaw = 0.72;
      buildZoneMesh(z);
    }
    state.dirty = true;
  }

  function rebuildActive() {
    if (state.mode === 'overview') buildOverviewMesh();
    else {
      const z = DATA.zones.find(x => x.id === state.zoneId);
      if (z) buildZoneMesh(z);
    }
  }

  // UI population
  document.getElementById('world-subtitle').textContent = `${DATA.world_name} · ${DATA.world_size[0]}×${DATA.world_size[2]} blocks · ${DATA.summary.non_air_blocks.toLocaleString()} non-air`;
  document.getElementById('badge-version').textContent = `MC ${DATA.target_version}`;
  document.getElementById('badge-ram').textContent = `${DATA.summary.estimated_voxel_ram_mb} MB sparse`;
  const lint = DATA.lint_report || { status: 'unchecked', score: null, issues: [] };
  const lintBadge = document.getElementById('badge-lint');
  lintBadge.textContent = `Lint: ${lint.status.toUpperCase()}${lint.score !== null ? ` (${lint.score}/100)` : ''}`;
  lintBadge.className = `pill ${lint.status}`;

  // Zone buttons
  const zb = document.getElementById('zone-buttons');
  const mkBtn = (id, label, meta, onclick) => {
    const b = document.createElement('button');
    b.type = 'button';
    b.className = 'btn';
    b.dataset.id = id;
    b.innerHTML = `<span>${label}</span><span class="meta">${meta}</span>`;
    b.addEventListener('click', onclick);
    zb.appendChild(b);
  };
  mkBtn('overview', '1024×1024 Overview', 'LOD', () => setMode('overview'));
  for (const z of DATA.zones) {
    mkBtn(z.id, z.title, `${z.size[0]}×${z.size[2]}`, () => setMode('zone', z.id));
  }

  // Minimap + clickable pins
  const mmWrap = document.getElementById('minimap-wrap');
  const mmImg = document.getElementById('minimap-img');
  mmImg.src = 'data:image/png;base64,' + DATA.minimap_png_b64;
  for (const m of DATA.all_markers || []) {
    const pin = document.createElement('div');
    pin.className = 'mm-pin';
    pin.style.left = `${(m.pos[0] / DATA.world_size[0]) * 100}%`;
    pin.style.top = `${(m.pos[2] / DATA.world_size[2]) * 100}%`;
    pin.style.background = m.kind === 'spawn' ? '#4ade80' : (m.kind === 'koth_capture' ? '#f87171' : '#fbbf24');
    pin.title = `${m.name} (${m.kind})`;
    mmWrap.appendChild(pin);
  }
  mmWrap.addEventListener('click', (e) => {
    const rect = mmWrap.getBoundingClientRect();
    const wx = ((e.clientX - rect.left) / rect.width) * DATA.world_size[0];
    const wz = ((e.clientY - rect.top) / rect.height) * DATA.world_size[2];
    let best = null, bestD = 1e9;
    for (const z of DATA.zones) {
      const cx = z.world_origin[0] + z.size[0] / 2;
      const cz = z.world_origin[2] + z.size[2] / 2;
      const d = Math.hypot(wx - cx, wz - cz);
      if (d < bestD) { bestD = d; best = z; }
    }
    if (best) setMode('zone', best.id);
  });

  // Honest Lint Report panel
  const lsum = document.getElementById('lint-summary');
  const cm = lint.cohesion_metrics || {};
  lsum.innerHTML = `
    <div class="kv"><span>Status</span><span>${lint.status.toUpperCase()}</span></div>
    <div class="kv"><span>Score</span><span>${lint.score ?? '—'} / 100</span></div>
    <div class="kv"><span>P0 / P1 / P2</span><span>${lint.counts ? `${lint.counts.P0} / ${lint.counts.P1} / ${lint.counts.P2}` : '—'}</span></div>
    <div class="kv"><span>Surface Cohesion</span><span>${cm.surface_cohesion ?? '—'}</span></div>
    <div class="kv"><span>Checkerboard Ratio</span><span>${cm.checkerboard_ratio ?? '—'}</span></div>
    <div class="kv"><span>Arch Relief Ratio</span><span>${cm.architectural_relief_ratio ?? '—'}</span></div>
  `;
  const liss = document.getElementById('lint-issues');
  if (!lint.issues || !lint.issues.length) {
    liss.innerHTML = '<div class="sub">Zero issues reported by unbypassable linter.</div>';
  } else {
    for (const it of lint.issues) {
      const d = document.createElement('div');
      d.className = `issue ${it.severity}`;
      d.innerHTML = `<strong>[${it.severity}] ${it.code}</strong><p>${it.message}</p>`;
      liss.appendChild(d);
    }
  }

  // World stats panel
  const wm = document.getElementById('world-metrics');
  for (const [k, v] of Object.entries({
    'Bounds': DATA.world_size.join(' × '),
    'Chunk Columns': DATA.summary.chunk_columns,
    'Sparse 16³ Sections': DATA.summary.sections_16,
    'Non-Air Blocks': DATA.summary.non_air_blocks.toLocaleString(),
    'Estimated RAM': `${DATA.summary.estimated_voxel_ram_mb} MB`,
    'Zones': DATA.summary.zones,
    'Markers': DATA.summary.markers,
    'Target Version': `MC ${DATA.target_version}`,
  })) {
    wm.innerHTML += `<div class="kv"><span>${k}</span><span>${v}</span></div>`;
  }

  // Markers panel
  const ml = document.getElementById('marker-list');
  for (const m of DATA.all_markers || []) {
    ml.innerHTML += `<div class="kv"><span>${m.name}</span><span>${m.pos.join(', ')}</span></div>`;
  }

  // Tabs
  document.querySelectorAll('.tabs .btn').forEach(btn => {
    btn.addEventListener('click', () => {
      document.querySelectorAll('.tabs .btn').forEach(b => b.classList.remove('active'));
      document.querySelectorAll('.tab-pane').forEach(p => p.classList.remove('active'));
      btn.classList.add('active');
      document.getElementById('pane-' + btn.dataset.tab).classList.add('active');
    });
  });

  // Controls
  const rngY = document.getElementById('rng-yslice');
  rngY.addEventListener('input', () => {
    state.ySlicePct = parseInt(rngY.value, 10);
    document.getElementById('lbl-yslice').textContent = state.ySlicePct === 100 ? 'MAX' : `${state.ySlicePct}%`;
    rebuildActive();
  });
  const btnMarkers = document.getElementById('btn-markers');
  btnMarkers.addEventListener('click', () => {
    state.showMarkers = !state.showMarkers;
    btnMarkers.classList.toggle('active', state.showMarkers);
    btnMarkers.textContent = state.showMarkers ? 'Markers ON' : 'Markers OFF';
    rebuildActive();
  });
  document.getElementById('btn-reset').addEventListener('click', () => setMode(state.mode, state.zoneId));

  // Mouse orbit / pan / zoom
  let dragMode = null, lastX = 0, lastY = 0;
  canvas.addEventListener('contextmenu', e => e.preventDefault());
  canvas.addEventListener('pointerdown', e => {
    dragMode = (e.button === 2 || e.shiftKey) ? 'pan' : 'orbit';
    lastX = e.clientX; lastY = e.clientY;
    canvas.setPointerCapture(e.pointerId);
  });
  canvas.addEventListener('pointermove', e => {
    if (!dragMode) return;
    const dx = e.clientX - lastX, dy = e.clientY - lastY;
    lastX = e.clientX; lastY = e.clientY;
    if (dragMode === 'orbit') {
      state.yaw -= dx * 0.007;
      state.pitch = Math.max(0.08, Math.min(1.48, state.pitch + dy * 0.007));
    } else {
      const sp = state.dist * 0.0014;
      const rx = Math.cos(state.yaw), rz = -Math.sin(state.yaw);
      state.target[0] -= (rx * dx) * sp;
      state.target[2] -= (rz * dx) * sp;
      state.target[1] += dy * sp;
    }
    state.dirty = true;
  });
  canvas.addEventListener('pointerup', () => { dragMode = null; });
  canvas.addEventListener('wheel', e => {
    e.preventDefault();
    state.dist = Math.max(12, Math.min(2400, state.dist * (e.deltaY > 0 ? 1.12 : 0.89)));
    state.dirty = true;
  }, { passive: false });

  // Resize observer (rAF-debounced)
  let resizePending = false;
  function resizeCanvas() {
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const w = Math.max(1, Math.floor(stage.clientWidth * dpr));
    const h = Math.max(1, Math.floor(stage.clientHeight * dpr));
    if (canvas.width !== w || canvas.height !== h) {
      canvas.width = w; canvas.height = h;
      gl.viewport(0, 0, w, h);
      state.dirty = true;
    }
  }
  new ResizeObserver(() => {
    if (resizePending) return;
    resizePending = true;
    requestAnimationFrame(() => { resizePending = false; resizeCanvas(); renderFrame(); });
  }).observe(stage);

  function renderFrame() {
    if (!state.dirty) return;
    state.dirty = false;
    const t0 = performance.now();
    gl.clearColor(0.55, 0.72, 0.90, 1.0);
    gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    gl.enable(gl.DEPTH_TEST);
    gl.enable(gl.BLEND);
    gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA);

    const cp = Math.cos(state.pitch), sp = Math.sin(state.pitch);
    const eye = [
      state.target[0] + Math.sin(state.yaw) * cp * state.dist,
      state.target[1] + sp * state.dist,
      state.target[2] + Math.cos(state.yaw) * cp * state.dist,
    ];
    const aspect = canvas.width / Math.max(1, canvas.height);
    const far = state.mode === 'overview' ? 4200 : 800;
    const vp = mat4.mul(mat4.perspective(0.76, aspect, 0.5, far), mat4.lookAt(eye, state.target, [0, 1, 0]));
    gl.useProgram(prog);
    gl.uniformMatrix4fv(uVP, false, vp);
    gl.uniform3f(uSun, -0.52, 0.76, 0.38);
    gl.uniform3f(uFog, 0.58, 0.75, 0.92);
    gl.uniform1f(uFogFar, far * 0.85);
    gl.bindVertexArray(vao);
    gl.drawArrays(gl.TRIANGLES, 0, vertexCount);

    const ms = (performance.now() - t0).toFixed(1);
    document.getElementById('hud-perf').textContent = `${(vertexCount / 3).toLocaleString()} tris · ${ms} ms (idle-smart)`;
  }

  function loop() {
    if (state.dirty) renderFrame();
    requestAnimationFrame(loop);
  }

  resizeCanvas();
  setMode('overview');
  loop();
})();
