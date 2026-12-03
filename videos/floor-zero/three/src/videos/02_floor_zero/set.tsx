// Floor Zero set: an apartment lobby (x = 150), the elevator cab (one model, used in the lobby and on floor zero), the
// floor-zero building in the downtown row (the free grocery slot, x -4.1..4.1) and a night sky over the Town kit.
// Rooms are built from one-sided planes that face INTO the room, so a camera outside a wall looks straight through it
// (a film-set wild wall); outward faces (facade, outer door skins) can be struck per shot with st.hideOuter.
import React, {useMemo} from 'react';
import * as THREE from 'three';
import {lookToon} from '../../engine/look/look';
import type {Tod} from '../../engine/look/look';
import {drawTiles, drawWallpaper, drawWood, drawBrick, drawMatcap, INK} from '../../engine/look/draw';
import {Town, StreetClock} from '../../engine/kits/downtown/town';
import type {Stage} from './stage';
type V3 = [number, number, number];
export const AUDIO: {voice: string | null; bed: string | null} = {voice: 'fz/voice.mp3', bed: 'fz/bed.mp3'};

const PL = new THREE.PlaneGeometry(1, 1), BX = new THREE.BoxGeometry(1, 1, 1), SP = new THREE.SphereGeometry(1, 18, 12), CY = new THREE.CylinderGeometry(1, 1, 1, 18);
const FONT = '"Archivo Black", Impact, sans-serif';
const cv = (w: number, h: number) => { const c = document.createElement('canvas'); c.width = w; c.height = h; return [c, c.getContext('2d')!] as const; };
const tx = (c: HTMLCanvasElement) => { const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 8; return t; };
const rep = (t: THREE.Texture, x: number, y: number) => { const c = t.clone(); c.wrapS = c.wrapT = THREE.RepeatWrapping; c.repeat.set(x, y); c.needsUpdate = true; return c; };
const toon = (o: THREE.MeshToonMaterialParameters) => lookToon(o);
const glow = (r: number, g: number, b: number) => new THREE.MeshBasicMaterial({color: new THREE.Color(r, g, b), toneMapped: true});

// ---------- painted textures ----------
function paintPanel(lit10: boolean, txt: string, arrow: string) {   // brass car-operating panel: LCD + buttons 10..1
  const [c, g] = cv(256, 576);
  const gr = g.createLinearGradient(0, 0, 256, 0); gr.addColorStop(0, '#b98a3e'); gr.addColorStop(0.5, '#e9c77a'); gr.addColorStop(1, '#a87a34');
  g.fillStyle = gr; g.fillRect(0, 0, 256, 576); g.strokeStyle = INK; g.lineWidth = 10; g.strokeRect(5, 5, 246, 566);
  for (const [x, y] of [[22, 22], [234, 22], [22, 554], [234, 554]]) { g.beginPath(); g.arc(x, y, 7, 0, 7); g.fillStyle = '#6a4a20'; g.fill(); }
  g.fillStyle = '#17121a'; g.fillRect(40, 44, 176, 86); g.strokeStyle = INK; g.lineWidth = 6; g.strokeRect(40, 44, 176, 86);
  g.fillStyle = '#ffb347'; g.font = `64px ${FONT}`; g.textAlign = 'center'; g.textBaseline = 'middle'; g.fillText(txt, 104, 90);
  if (arrow) { g.beginPath(); if (arrow === 'down') { g.moveTo(160, 72); g.lineTo(196, 72); g.lineTo(178, 106); } else { g.moveTo(160, 106); g.lineTo(196, 106); g.lineTo(178, 72); } g.closePath(); g.fillStyle = arrow === 'down' ? '#ff5a3a' : '#ffb347'; g.fill(); }
  const nums = [10, 9, 8, 7, 6, 5, 4, 3, 2, 1];
  nums.forEach((n, i) => { const x = i % 2 ? 176 : 80, y = 190 + Math.floor(i / 2) * 76, on = lit10 && n === 10;
    g.beginPath(); g.arc(x, y, 30, 0, 7); g.fillStyle = on ? '#fff1b8' : '#efe4c8'; g.fill(); g.lineWidth = 7; g.strokeStyle = on ? '#ff9a2a' : INK; g.stroke();
    if (on) { g.beginPath(); g.arc(x, y, 38, 0, 7); g.lineWidth = 5; g.strokeStyle = 'rgba(255,170,60,.8)'; g.stroke(); }
    g.fillStyle = on ? '#c2410c' : INK; g.font = `${n === 10 ? 28 : 32}px ${FONT}`; g.fillText(String(n), x, y + 2); });
  g.fillStyle = '#d94a2a'; g.beginPath(); g.arc(128, 532, 16, 0, 7); g.fill(); g.lineWidth = 5; g.strokeStyle = INK; g.stroke();
  return tx(c);
}
function paintDisplay(txt: string, arrow: string, red: number, glitch: number, seed: number) {   // floor indicator above the doors (inside)
  const [c, g] = cv(384, 144);
  g.fillStyle = '#100c14'; g.fillRect(0, 0, 384, 144); g.strokeStyle = '#c99a4a'; g.lineWidth = 14; g.strokeRect(7, 7, 370, 130);
  const col = red ? '#ff3b2a' : '#ffb347';
  g.shadowColor = col; g.shadowBlur = 18; g.fillStyle = col; g.font = `96px ${FONT}`; g.textAlign = 'center'; g.textBaseline = 'middle';
  g.fillText(txt, arrow ? 160 : 192, 78);
  if (arrow) { g.beginPath(); if (arrow === 'down') { g.moveTo(250, 48); g.lineTo(314, 48); g.lineTo(282, 104); } else { g.moveTo(250, 104); g.lineTo(314, 104); g.lineTo(282, 48); } g.closePath(); g.fill(); }
  g.shadowBlur = 0;
  if (glitch) { let s = seed; const r = () => { s = (s * 16807) % 2147483647; return s / 2147483647; };
    for (let i = 0; i < 7; i++) { const y = r() * 144, h = 4 + r() * 14, dx = (r() - 0.5) * 80; g.drawImage(c, 0, y, 384, h, dx, y, 384, h); }
    g.fillStyle = 'rgba(120,255,220,.25)'; g.fillRect(0, r() * 144, 384, 6); }
  return tx(c);
}
function paintDial() {   // lobby floor dial: brass half-moon, 1..10 (no 0 on it)
  const [c, g] = cv(512, 288);
  g.beginPath(); g.moveTo(16, 270); g.arc(256, 270, 240, Math.PI, 0); g.closePath(); g.fillStyle = '#d6aa5a'; g.fill(); g.lineWidth = 14; g.strokeStyle = INK; g.stroke();
  g.beginPath(); g.moveTo(52, 270); g.arc(256, 270, 204, Math.PI, 0); g.closePath(); g.fillStyle = '#f6ecd2'; g.fill(); g.lineWidth = 6; g.stroke();
  g.fillStyle = INK; g.font = `34px ${FONT}`; g.textAlign = 'center'; g.textBaseline = 'middle';
  for (let n = 1; n <= 10; n++) { const a = Math.PI - (Math.PI * (n - 0.5)) / 10; g.fillText(String(n), 256 + Math.cos(a) * 160, 270 - Math.sin(a) * 160); }
  return tx(c);
}
function paintSign0() {   // the plaque over the floor-zero door
  const [c, g] = cv(256, 256);
  g.fillStyle = '#1b2a2a'; g.beginPath(); g.arc(128, 128, 120, 0, 7); g.fill(); g.lineWidth = 14; g.strokeStyle = '#d9a94e'; g.stroke();
  g.fillStyle = '#ffd27a'; g.font = `150px ${FONT}`; g.textAlign = 'center'; g.textBaseline = 'middle'; g.shadowColor = '#ffb040'; g.shadowBlur = 22; g.fillText('0', 128, 138);
  return tx(c);
}
function paintWindow(lit: boolean, seed: number) {
  const [c, g] = cv(128, 192); g.fillStyle = '#e8dcc0'; g.fillRect(0, 0, 128, 192);
  const gl = g.createLinearGradient(0, 0, 0, 192); gl.addColorStop(0, lit ? '#ffd88a' : '#26304a'); gl.addColorStop(1, lit ? '#e8913a' : '#151b2e');
  g.fillStyle = gl; g.fillRect(12, 12, 104, 168); g.fillStyle = '#e8dcc0'; g.fillRect(60, 12, 8, 168); g.fillRect(12, 90, 104, 8);
  if (lit && seed % 2) { g.fillStyle = 'rgba(40,20,30,.55)'; g.beginPath(); g.arc(88, 64, 14, 0, 7); g.fill(); g.fillRect(74, 76, 28, 60); }
  g.lineWidth = 8; g.strokeStyle = INK; g.strokeRect(8, 8, 112, 176); return tx(c);
}
function paintNight() {   // night sky band (wraps the cylinder twice)
  const [c, g] = cv(1024, 512), sk = g.createLinearGradient(0, 0, 0, 512);
  sk.addColorStop(0, '#070a1e'); sk.addColorStop(0.45, '#141a44'); sk.addColorStop(0.72, '#2b2a5e'); sk.addColorStop(0.86, '#4a3a6e'); sk.addColorStop(1, '#5a4670');
  g.fillStyle = sk; g.fillRect(0, 0, 1024, 512);
  let s = 7; const r = () => { s = (s * 16807) % 2147483647; return s / 2147483647; };
  for (let i = 0; i < 420; i++) { const y = r() * 330, a = 0.25 + 0.75 * r() * (1 - y / 380); g.fillStyle = `rgba(255,250,235,${a.toFixed(2)})`; g.fillRect(r() * 1024, y, r() > 0.93 ? 3 : 2, r() > 0.93 ? 3 : 2); }
  return tx(c);
}
function paintMoon() { const [c, g] = cv(256, 256); const r = g.createRadialGradient(128, 128, 40, 128, 128, 128); r.addColorStop(0, 'rgba(255,248,225,.55)'); r.addColorStop(1, 'rgba(255,248,225,0)');
  g.fillStyle = r; g.fillRect(0, 0, 256, 256); g.beginPath(); g.arc(128, 128, 54, 0, 7); g.fillStyle = '#fbf2d6'; g.fill(); g.fillStyle = 'rgba(200,190,170,.5)';
  for (const [x, y, rr] of [[110, 112, 12], [146, 140, 9], [120, 152, 6]]) { g.beginPath(); g.arc(x, y, rr, 0, 7); g.fill(); } return tx(c); }

const texCache = new Map<string, THREE.Texture>();
const cached = (k: string, f: () => THREE.Texture) => { let t = texCache.get(k); if (!t) { t = f(); texCache.set(k, t); } return t; };

// ---------- materials (built once) ----------
export const useSetData = () => useMemo(() => {
  const brass = new THREE.MeshMatcapMaterial({matcap: drawMatcap('brass')});
  const tiles = drawTiles(), wp = drawWallpaper(1.333), wood = drawWood('#7a4a2c', {planks: 4, vertical: true, seed: 5}), brick = drawBrick('#4a3e5a', '#6c6280');
  const night = paintNight(); night.wrapS = THREE.RepeatWrapping; night.repeat.set(3, 1);
  return {
    brass, ink: new THREE.MeshBasicMaterial({color: INK}),
    lobbyFloor: toon({map: rep(tiles, 6, 6)}), lobbyWall: toon({map: rep(wp, 9, 1)}), lobbyWallS: toon({map: rep(wp, 9, 1)}), lobbyCeil: toon({color: '#efe2c4'}),
    rug: toon({color: '#a8443a'}), rugB: toon({color: '#e8c46a'}), green: toon({color: '#3f6a4a'}), pot: toon({color: '#b8643a'}), bench: toon({map: rep(drawWood('#8a5a34', {planks: 3, seed: 9}), 1, 1)}),
    cabWall: toon({map: rep(wood, 2, 1)}), cabFloor: toon({map: rep(tiles, 1.4, 1.6)}), cabCeil: toon({color: '#d8c8a8'}), cabFront: toon({color: '#c9a45a'}), cabLight: glow(1.7, 1.55, 1.25),
    door: toon({color: '#c7a25a'}), doorIn: toon({color: '#b89650'}), jamb: toon({color: '#8a6a34'}),
    facade: toon({map: rep(brick, 8.2, 12.1)}), facadeD: toon({color: '#2a2436'}), trim: toon({color: '#e8dcc0'}), stone: toon({color: '#5a5068'}),
    dial: toon({map: paintDial(), transparent: true, alphaTest: 0.5}), sign0: new THREE.MeshBasicMaterial({map: paintSign0(), transparent: true}),
    win: [0, 1, 2, 3].map((i) => toon({map: paintWindow(i === 1 || i === 3, i), emissive: i === 1 || i === 3 ? '#5a3010' : '#000000'})),
    sconce: glow(2.0, 1.6, 1.0), night: new THREE.MeshBasicMaterial({map: night, side: THREE.BackSide, fog: false}), nightCap: new THREE.MeshBasicMaterial({color: '#070a1e', side: THREE.DoubleSide, fog: false}),
    moon: new THREE.MeshBasicMaterial({map: paintMoon(), transparent: true, fog: false, depthWrite: false}),
    limb: new THREE.MeshBasicMaterial({color: '#3a2a2c'}), mPanel: toon({color: '#ffffff'}), mDisplay: new THREE.MeshBasicMaterial({color: '#ffffff'}),
  };
}, []);
type D = ReturnType<typeof useSetData>;

// a one-sided quad: centre, size, facing (+z, -z, +x, -x, up, down)
type Face = '+z' | '-z' | '+x' | '-x' | 'up' | 'down';
const ROT: Record<Face, V3> = {'+z': [0, 0, 0], '-z': [0, Math.PI, 0], '+x': [0, Math.PI / 2, 0], '-x': [0, -Math.PI / 2, 0], up: [-Math.PI / 2, 0, 0], down: [Math.PI / 2, 0, 0]};
const Q: React.FC<{m: THREE.Material; p: V3; s: [number, number]; f: Face; shadow?: boolean}> = ({m, p, s, f, shadow = true}) =>
  <mesh geometry={PL} material={m} position={p} rotation={ROT[f]} scale={[s[0], s[1], 1]} castShadow={shadow} receiveShadow />;
const B: React.FC<{m: THREE.Material; p: V3; s: V3; r?: V3}> = ({m, p, s, r}) => <mesh geometry={BX} material={m} position={p} scale={s} rotation={r} castShadow receiveShadow />;

// ---------- the elevator cab (local: doors at z = 0, interior towards -z) ----------
const CW = 1.2, CD = 2.4, CH = 2.45, DW = 0.6, DH = 2.1;
const Cab: React.FC<{d: D; st: Stage; open: number; panel?: boolean; outer: boolean}> = ({d, st, open, panel = true, outer}) => {
  const pk = `${st.lit10}|${st.display.txt}|${st.display.arrow}`, dk = `${st.display.txt}|${st.display.arrow}|${st.display.red}|${st.display.glitch ? Math.floor(st.t * 15) : 0}`;
  const pt = cached('p' + pk, () => paintPanel(!!st.lit10, st.display.txt, st.display.arrow)), dt = cached('d' + dk, () => paintDisplay(st.display.txt, st.display.arrow, st.display.red, st.display.glitch, Math.floor(st.t * 15) + 3));
  if (d.mPanel.map !== pt) { d.mPanel.map = pt; d.mPanel.needsUpdate = true; } if (d.mDisplay.map !== dt) { d.mDisplay.map = dt; d.mDisplay.needsUpdate = true; }
  const lx = -DW / 2 - open * (DW - 0.02), rx = DW / 2 + open * (DW - 0.02), lw = DW + 0.01;
  return (<group>
    {/* shell, facing in */}
    <Q m={d.cabFloor} p={[0, 0.002, -CD / 2]} s={[2 * CW, CD]} f="up" />
    <Q m={d.cabCeil} p={[0, CH, -CD / 2]} s={[2 * CW, CD]} f="down" />
    <Q m={d.cabLight} p={[0, CH - 0.012, -CD / 2 - 0.1]} s={[1.1, 1.3]} f="down" shadow={false} />
    {!st.hideBack && <Q m={d.cabWall} p={[0, CH / 2, -CD]} s={[2 * CW, CH]} f="+z" />}
    <Q m={d.cabWall} p={[-CW, CH / 2, -CD / 2]} s={[CD, CH]} f="+x" />
    <Q m={d.cabWall} p={[CW, CH / 2, -CD / 2]} s={[CD, CH]} f="-x" />
    {/* brass hand rails on the side walls */}
    <B m={d.brass} p={[-CW + 0.06, 0.95, -CD / 2 - 0.1]} s={[0.04, 0.04, CD - 0.6]} />
    <B m={d.brass} p={[CW - 0.06, 0.95, -CD / 2 - 0.25]} s={[0.04, 0.04, CD - 0.9]} />
    {/* front wall (inside face) around the door opening + floor display (struck with the outside: the ink pass would still draw their edges) */}
    {outer && <>
    <Q m={d.cabFront} p={[-(CW + DW) / 2, CH / 2, -0.09]} s={[CW - DW, CH]} f="-z" />
    <Q m={d.cabFront} p={[(CW + DW) / 2, CH / 2, -0.09]} s={[CW - DW, CH]} f="-z" />
    <Q m={d.cabFront} p={[0, (CH + DH) / 2, -0.09]} s={[2 * DW, CH - DH]} f="-z" />
    <Q m={d.mDisplay} p={[0, DH + 0.18, -0.1]} s={[0.42, 0.158]} f="-z" shadow={false} />
    </>}
    {/* jambs + header soffit + sill in the wall thickness */}
    {outer && <><Q m={d.jamb} p={[-DW, DH / 2, -0.015]} s={[0.15, DH]} f="+x" /><Q m={d.jamb} p={[DW, DH / 2, -0.015]} s={[0.15, DH]} f="-x" />
    <Q m={d.jamb} p={[0, DH, -0.015]} s={[2 * DW, 0.15]} f="down" /></>}<B m={d.brass} p={[0, 0.006, -0.015]} s={[2 * DW, 0.012, 0.15]} />
    {/* car operating panel on the right wall */}
    {panel && <Q m={d.mPanel} p={[CW - 0.012, 1.25, -0.42]} s={[0.2, 0.45]} f="-x" shadow={false} />}
    {/* doors: inner skins face the cab, outer skins face out (struck with st.hideOuter) */}
    {outer && [lx, rx].map((x, i) => <group key={i}>
      <Q m={d.doorIn} p={[x, DH / 2, -0.05]} s={[lw, DH]} f="-z" />
      {!outer ? null : <Q m={d.door} p={[x, DH / 2, 0.035]} s={[lw, DH]} f="+z" />}
      {outer && <Q m={d.jamb} p={[x + (i ? -1 : 1) * lw / 2, DH / 2, -0.008]} s={[0.085, DH]} f={i ? '-x' : '+x'} />}
    </group>)}
  </group>);
};

// ---------- lobby (x = 150): back wall z = -6 holds the elevator ----------
const LX = 150, LZ0 = -6, LZ1 = 6, LW = 6, LH = 3.6;
const Lobby: React.FC<{d: D; st: Stage}> = ({d, st}) => {
  const needle = (Math.PI * (st.needle - 0.5)) / 10;   // 1 = first mark; 0 = an unmarked spot left of it
  return (<group>
    <Q m={d.lobbyFloor} p={[LX, 0, 0]} s={[2 * LW, LZ1 - LZ0]} f="up" />
    <Q m={d.lobbyCeil} p={[LX, LH, 0]} s={[2 * LW, LZ1 - LZ0]} f="down" />
    <Q m={d.lobbyWall} p={[LX - LW, LH / 2, 0]} s={[LZ1 - LZ0, LH]} f="+x" />
    <Q m={d.lobbyWall} p={[LX + LW, LH / 2, 0]} s={[LZ1 - LZ0, LH]} f="-x" />
    <Q m={d.lobbyWall} p={[LX, LH / 2, LZ1]} s={[2 * LW, LH]} f="-z" />
    {/* back wall pieces around the 1.2 x 2.1 opening */}
    <Q m={d.lobbyWallS} p={[LX - (LW + DW) / 2 - 0.075, LH / 2, LZ0]} s={[LW - DW - 0.15, LH]} f="+z" />
    <Q m={d.lobbyWallS} p={[LX + (LW + DW) / 2 + 0.075, LH / 2, LZ0]} s={[LW - DW - 0.15, LH]} f="+z" />
    <Q m={d.lobbyWallS} p={[LX, (LH + DH + 0.15) / 2, LZ0]} s={[2 * DW + 0.3, LH - DH - 0.15]} f="+z" />
    {/* brass door frame + dial */}
    <B m={d.brass} p={[LX - DW - 0.075, (DH + 0.15) / 2, LZ0 + 0.03]} s={[0.15, DH + 0.15, 0.08]} />
    <B m={d.brass} p={[LX + DW + 0.075, (DH + 0.15) / 2, LZ0 + 0.03]} s={[0.15, DH + 0.15, 0.08]} />
    <B m={d.brass} p={[LX, DH + 0.075, LZ0 + 0.03]} s={[2 * DW + 0.3, 0.15, 0.08]} />
    <mesh geometry={PL} material={d.dial} position={[LX, DH + 0.5, LZ0 + 0.02]} scale={[0.9, 0.506, 1]} />
    <group position={[LX, DH + 0.5 - 0.253 + 0.02, LZ0 + 0.04]} rotation={[0, 0, needle]}>
      <mesh geometry={BX} material={d.ink} position={[0, 0.17, 0]} scale={[0.022, 0.34, 0.01]} />
    </group>
    <mesh geometry={SP} material={d.ink} position={[LX, DH + 0.5 - 0.253 + 0.02, LZ0 + 0.045]} scale={[0.035, 0.035, 0.01]} />
    {/* call button */}
    <B m={d.brass} p={[LX + DW + 0.38, 1.15, LZ0 + 0.02]} s={[0.12, 0.22, 0.03]} />
    <mesh geometry={SP} material={st.doors.lobby > 0 && st.doors.lobby < 1 ? d.sconce : d.trim} position={[LX + DW + 0.38, 1.15, LZ0 + 0.04]} scale={[0.03, 0.03, 0.02]} />
    {/* the cab behind the opening */}
    <group position={[LX, 0, LZ0]}><Cab d={d} st={{...st, hideBack: false}} open={st.doors.lobby} outer={true} panel={false} /></group>
    {/* rug, bench, plants, mailboxes, pendants */}
    <B m={d.rug} p={[LX, 0.006, -1.5]} s={[2.2, 0.012, 7.0]} /><B m={d.rugB} p={[LX, 0.004, -1.5]} s={[2.45, 0.008, 7.25]} />
    <B m={d.bench} p={[LX + 4.3, 0.45, -3.6]} s={[0.55, 0.08, 2.2]} /><B m={d.bench} p={[LX + 4.55, 0.85, -3.6]} s={[0.06, 0.7, 2.2]} />
    {[-4.6, -2.6].map((z) => <B key={z} m={d.ink} p={[LX + 4.3, 0.22, z]} s={[0.5, 0.44, 0.06]} />)}
    {[[LX - 2.6, -5.3], [LX + 2.6, -5.3]].map(([x, z], i) => <group key={i}>
      <mesh geometry={CY} material={d.pot} position={[x, 0.3, z]} scale={[0.26, 0.6, 0.26]} castShadow receiveShadow />
      {[[0, 1.05, 0, 0.42], [0.18, 0.8, 0.1, 0.3], [-0.16, 0.86, -0.06, 0.3]].map(([a, y, b, r], j) => <mesh key={j} geometry={SP} material={d.green} position={[x + a, y, z + b]} scale={[r, r * 1.15, r]} castShadow receiveShadow />)}
    </group>)}
    <B m={d.brass} p={[LX - LW + 0.08, 1.45, -2.5]} s={[0.12, 0.9, 1.8]} />
    {[0, 1, 2, 3].map((r) => [0, 1, 2, 3, 4].map((c) => <B key={r * 9 + c} m={d.ink} p={[LX - LW + 0.145, 1.13 + r * 0.21, -3.2 + c * 0.35]} s={[0.01, 0.12, 0.26]} />))}
    {[[LX - 2, -2.5], [LX + 2, -2.5], [LX, -4.6]].map(([x, z], i) => <group key={i}>
      <mesh geometry={CY} material={d.ink} position={[x, LH - 0.3, z]} scale={[0.008, 0.6, 0.008]} />
      <mesh geometry={CY} material={d.cabFront} position={[x, LH - 0.62, z]} scale={[0.22, 0.12, 0.22]} castShadow />
      <mesh geometry={SP} material={d.sconce} position={[x, LH - 0.7, z]} scale={[0.1, 0.07, 0.1]} />
    </group>)}
    <pointLight position={[LX, 2.6, -3.5]} intensity={6} distance={7} decay={1.5} color={'#ffcf8a'} />
    <pointLight position={[LX, 2.0, -7.2]} intensity={st.doors.lobby * 5} distance={3.5} decay={1.6} color={'#fff0c8'} />
  </group>);
};

// ---------- floor-zero building in the downtown row (front z = 4.12) ----------
const FZ = 4.12, BX0 = -4.1, BX1 = 4.1, BH = 12.1, BD = 6;
const ZeroBuilding: React.FC<{d: D; st: Stage}> = ({d, st}) => {
  const o = !st.hideOuter;
  return (<group>
    {o && <>
      <Q m={d.facade} p={[(BX0 - DW - 0.15) / 2, BH / 2, FZ + 0.06]} s={[-BX0 - DW - 0.15, BH]} f="+z" />
      <Q m={d.facade} p={[(BX1 + DW + 0.15) / 2, BH / 2, FZ + 0.06]} s={[BX1 - DW - 0.15, BH]} f="+z" />
      <Q m={d.facade} p={[0, (BH + DH + 0.15) / 2, FZ + 0.06]} s={[2 * DW + 0.3, BH - DH - 0.15]} f="+z" />
      {/* stone base, cornice, brass frame, plaque, sconces, windows */}
      <B m={d.stone} p={[(BX0 - DW - 0.15) / 2, 0.3, FZ + 0.1]} s={[-BX0 - DW - 0.15, 0.6, 0.08]} />
      <B m={d.stone} p={[(BX1 + DW + 0.15) / 2, 0.3, FZ + 0.1]} s={[BX1 - DW - 0.15, 0.6, 0.08]} />
      <B m={d.stone} p={[0, BH - 0.25, FZ + 0.25]} s={[BX1 - BX0 + 0.2, 0.5, 0.5]} /><B m={d.stone} p={[0, 4.4, FZ + 0.14]} s={[BX1 - BX0, 0.22, 0.16]} />
      <B m={d.brass} p={[-DW - 0.075, (DH + 0.15) / 2, FZ + 0.1]} s={[0.15, DH + 0.15, 0.1]} />
      <B m={d.brass} p={[DW + 0.075, (DH + 0.15) / 2, FZ + 0.1]} s={[0.15, DH + 0.15, 0.1]} />
      <B m={d.brass} p={[0, DH + 0.075, FZ + 0.1]} s={[2 * DW + 0.3, 0.15, 0.1]} />
      <mesh geometry={PL} material={d.sign0} position={[0, DH + 0.62, FZ + 0.09]} scale={[0.75, 0.75, 1]} />
      {[-1.15, 1.15].map((x) => <group key={x}><B m={d.brass} p={[x, 2.3, FZ + 0.12]} s={[0.08, 0.3, 0.08]} /><mesh geometry={SP} material={d.sconce} position={[x, 2.48, FZ + 0.2]} scale={[0.11, 0.13, 0.11]} /></group>)}
      {[-2.9, 2.9].map((x) => <mesh key={'g' + x} geometry={PL} material={d.win[0]} position={[x, 1.75, FZ + 0.08]} scale={[1.4, 1.9, 1]} />)}
      {[5.6, 9.0].map((y, r) => [-3, -1, 1, 3].map((x, c) => <mesh key={y + ':' + x} geometry={PL} material={d.win[(r * 4 + c * 3) % 4]} position={[x, y, FZ + 0.08]} scale={[0.95, 1.5, 1]} />))}
      {/* outer sides + roof (face out) */}
      <Q m={d.facadeD} p={[BX0, BH / 2, FZ - BD / 2]} s={[BD, BH]} f="-x" /><Q m={d.facadeD} p={[BX1, BH / 2, FZ - BD / 2]} s={[BD, BH]} f="+x" />
      <Q m={d.facadeD} p={[0, BH, FZ - BD / 2]} s={[BX1 - BX0, BD]} f="up" />
    </>}
    <group position={[0, 0, FZ]}><Cab d={d} st={st} open={st.doors.street} outer={o} /></group>
    {/* warm light inside the cab when we are on the street, and a cool pool on the sidewalk */}
    <pointLight position={[0, 2.15, FZ - 1.1]} intensity={7} distance={4.5} decay={1.4} color={'#ffd79a'} />
    <pointLight position={[0, 2.3, FZ + 1.0]} intensity={3 + 4 * st.doors.street} distance={5} decay={1.5} color={'#ffc27a'} />
  </group>);
};

// ---------- the hand (S12): a dark stick arm through the door gap, fingers hooked round the left door's edge ----------
const Hand: React.FC<{d: D; st: Stage}> = ({d, st}) => {
  if (st.hand <= 0) return null;
  const k = st.hand, edge = 0.005 - st.doors.street * (DW - 0.02);   // inner edge of the left leaf
  const reach = 0.06 + 0.2 * k, sh: V3 = [0.2, 1.22, FZ + 0.48], hd: V3 = [edge + 0.02, 1.2, FZ - reach];
  const dx = hd[0] - sh[0], dy = hd[1] - sh[1], dz = hd[2] - sh[2], len = Math.hypot(dx, dy, dz);
  const q = new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0, 1, 0), new THREE.Vector3(dx, dy, dz).normalize());
  return (<group>
    <mesh geometry={CY} material={d.limb} position={[(sh[0] + hd[0]) / 2, (sh[1] + hd[1]) / 2, (sh[2] + hd[2]) / 2]} quaternion={q} scale={[0.016, len, 0.016]} />
    <mesh geometry={SP} material={d.limb} position={hd} scale={[0.036, 0.04, 0.03]} />
    {[0, 1, 2, 3].map((i) => <mesh key={i} geometry={CY} material={d.limb} position={[hd[0] - 0.032, hd[1] + 0.03 - i * 0.021, hd[2] + 0.008]} rotation={[0, 0, Math.PI / 2 + 0.25]} scale={[0.009, 0.042, 0.009]} />)}
    <mesh geometry={CY} material={d.limb} position={[hd[0] - 0.02, hd[1] - 0.055, hd[2] - 0.01]} rotation={[0.4, 0, 0.6]} scale={[0.01, 0.036, 0.01]} />
  </group>);
};

// ---------- the finger that presses 10 (S03) ----------
const Press: React.FC<{d: D; st: Stage}> = ({d, st}) => {
  if (st.press <= 0.001) return null;
  const btn: V3 = [CW - 0.012, 1.25 + 0.225 - (190 / 576) * 0.45, FZ - 0.4575];   // button 10 (left column, top row)
  const k = st.press, hd: V3 = [btn[0] - 0.07 - 0.25 * (1 - k), btn[1] - 0.02 - 0.12 * (1 - k), btn[2] + 0.02 - 0.25 * (1 - k)], el: V3 = [hd[0] - 0.32, hd[1] - 0.22, hd[2] - 0.12];
  const dx = hd[0] - el[0], dy = hd[1] - el[1], dz = hd[2] - el[2], len = Math.hypot(dx, dy, dz);
  const q = new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0, 1, 0), new THREE.Vector3(dx, dy, dz).normalize());
  return (<group>
    <mesh geometry={CY} material={d.limb} position={[(el[0] + hd[0]) / 2, (el[1] + hd[1]) / 2, (el[2] + hd[2]) / 2]} quaternion={q} scale={[0.022, len, 0.022]} />
    <mesh geometry={SP} material={d.limb} position={hd} scale={[0.042, 0.042, 0.042]} />
    <mesh geometry={CY} material={d.limb} position={[hd[0] + 0.04, hd[1] + 0.012, hd[2] + 0.004]} rotation={[0, 0, -Math.PI / 2 + 0.2]} scale={[0.012, 0.06, 0.012]} />
  </group>);
};

// ---------- night sky inside the Town's day sky ----------
const Night: React.FC<{d: D}> = ({d}) => (<group>
  <mesh geometry={useMemo(() => new THREE.CylinderGeometry(178, 178, 170, 48, 1, true), [])} material={d.night} position={[0, 62, 10]} />
  <mesh geometry={useMemo(() => new THREE.CircleGeometry(179, 32), [])} material={d.nightCap} position={[0, 124, 10]} rotation={[Math.PI / 2, 0, 0]} />
  <mesh geometry={PL} material={d.moon} position={[-38, 52, 160]} rotation={[0, Math.PI, 0]} scale={[26, 26, 1]} />
  <mesh geometry={PL} material={d.moon} position={[30, 48, -150]} scale={[22, 22, 1]} />
</group>);

type P = {d: D; f: number; st: Stage; cam: THREE.Vector3; vel: (THREE.Vector3 | null)[]; tod: Tod};
export const SetBefore: React.FC<P> = ({d, st, tod}) => (<>
  <Town tod={tod} /><StreetClock hours={0} /><Night d={d} />
  <ZeroBuilding d={d} st={st} />
  <Lobby d={d} st={st} />
  {/* street lamps at night */}
  {st.t >= 21.5 && st.t < 46.2 && <>
    <pointLight position={[-6.75, 3.3, 7.9]} intensity={14} distance={11} decay={1.5} color={'#ffcf8a'} />
    <pointLight position={[15.75, 3.3, 7.9]} intensity={14} distance={11} decay={1.5} color={'#ffcf8a'} />
    <pointLight position={[-2.25, 3.3, 18.5]} intensity={14} distance={11} decay={1.5} color={'#ffcf8a'} />
    <pointLight position={[6.75, 3.3, 18.5]} intensity={14} distance={11} decay={1.5} color={'#ffcf8a'} />
  </>}
</>);
export const SetAfter: React.FC<P> = ({d, st}) => (<><Hand d={d} st={st} /><Press d={d} st={st} /></>);
