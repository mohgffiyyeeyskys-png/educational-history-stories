// Floor Zero staging. Alex = youngman. Every person on floor zero is also a youngman (that is the story).
import {TOTAL, shotAt, T, type V3} from '../../engine/core/clock';
import {PersonP, seq} from '../../engine/chars/rig';
import type {CarP, MeterP, Things} from '../../engine/kits/downtown/street';
import type {CartP} from '../../engine/kits/grocery/store';
import {SHOT_REAL as R} from './timeline';
export {TOTAL, shotAt};
export type Doors = {lobby: number; street: number; gap?: number};
export type Stage = {people: PersonP[]; carts: CartP[]; extra: string[]; cars: CarP[]; meters: MeterP[]; things: Things; clock: number; nStoryCars: number;
  doors: Doors; hideOuter: boolean; hideBack: boolean; display: {txt: string; arrow: '' | 'up' | 'down'; glitch: number; red: number}; lit10: number; press: number; needle: number; hand: number; t: number};
const cl = (x: number, a = 0, b = 1) => Math.min(b, Math.max(a, x));
const sm = (x: number) => { x = cl(x); return x * x * (3 - 2 * x); };
const lerp = (a: number, b: number, k: number) => a + (b - a) * k;
const hash = (n: number) => { const s = Math.sin(n * 91.7 + 17.3) * 43758.5453; return s - Math.floor(s); };

// ---------- the crowd on floor zero: deterministic walkers on both sidewalks and the road ----------
type Walker = {x0: number; z: number; v: number; d: number; seed: number};
const CROWD: Walker[] = [];
{
  const lanes: [number, number, number][] = [[6.7, 7.6, 34], [9.2, 10.4, 16], [11.4, 12.6, 14], [13.6, 14.8, 14], [15.6, 16.8, 12], [18.8, 21.4, 34]];
  let s = 1;
  for (const [z0, z1, n] of lanes) for (let i = 0; i < n; i++) {
    const r = (k: number) => hash(s * 13 + k); s++;
    CROWD.push({x0: -44 + (88 * (i + 0.15 + 0.7 * r(1))) / n, z: z0 + (z1 - z0) * r(2), v: (r(3) > 0.5 ? 1 : -1) * (0.95 + 0.4 * r(4)), d: 0, seed: s});
  }
  CROWD.forEach((w) => { w.d = Math.abs(w.x0) * 0.02 + Math.abs(w.z - 4) * 0.035 + 0.25 * hash(w.seed * 3); });
}
const wrap = (x: number) => ((((x + 44) % 88) + 88) % 88) - 44;
const ALEX_HEAD: V3 = [0, 1.55, 3.7];
const TURN = () => T('S10', 'turned');
/** whisperer: walks in from the left on the near sidewalk, stops in front of the doors */
const WHISPER_STOP: V3 = [0.15, 0, 5.35];
function crowd(t: number, P: PersonP[], f: number) {
  const tt = TURN(), t0 = R.S06;
  CROWD.forEach((w, i) => {
    const turnAt = tt + w.d, moving = t < turnAt, tx = Math.min(t, turnAt) - t0;
    const x = wrap(w.x0 + w.v * tx);
    const gazeAt: V3 | 'cam' = t < R.S11 ? 'cam' : ALEX_HEAD;
    const p: PersonP = moving
      ? {who: 'youngman', p: [x, 0, w.z], act: 'walk', expr: 'neutral', pace: 0.85 + 0.15 * hash(w.seed), seed: w.seed, bg: true}
      : {who: 'youngman', p: [x, 0, w.z], ...seq(Math.round((t - turnAt) * 30), [[0, 'walk', 'neutral'], [4, 'idle', 'neutral']], 6), view: 'front', gaze: gazeAt, seed: w.seed, bg: true};
    P.push(p); void i; void f;
  });
}

const DOOR_LOBBY = (t: number) => {   // lobby doors: open as Alex arrives, close behind him
  const o0 = R.S02 + 1.6, o1 = o0 + 1.1, c0 = T('S02', 'elevator') + 0.35, c1 = c0 + 1.0;
  return t < o0 ? 0 : t < o1 ? sm((t - o0) / (o1 - o0)) : t < c0 ? 1 : 1 - sm((t - c0) / (c1 - c0));
};
const DOOR_STREET = (t: number) => {
  if (t < T('S06', 'doors')) return 0;
  if (t < R.S11) return sm((t - T('S06', 'doors')) / (T('S06', 'opened') + 0.45 - T('S06', 'doors')));
  const c0 = T('S11', 'began'), c1 = T('S11', 'shut') + 0.25;
  if (t < R.S12) return 1 - 0.86 * sm((t - c0) / (c1 - c0));   // nearly shut: a 17 cm gap is left
  // the hand stops the doors and pries them back a little
  const h = T('S12', 'reached');
  return 0.14 - 0.06 * sm((t - R.S12) / 0.3) + 0.2 * sm((t - h - 0.15) / 0.9);
};

export function stage(f: number): Stage {
  const s = shotAt(f), lf = s.lf, t = f / 30, P: PersonP[] = [];
  const st: Stage = {people: P, carts: [], extra: [], cars: [], meters: [], things: {}, clock: 0, nStoryCars: 0,
    doors: {lobby: DOOR_LOBBY(t), street: DOOR_STREET(t)}, hideOuter: false, hideBack: false,
    display: {txt: '1', arrow: '', glitch: 0, red: 0}, lit10: 0, press: 0, needle: 1, hand: 0, t};
  // lobby dial needle: sits on 1, twitches past it to an unmarked 0 on "shouldn't exist"
  { const a = T('S01', "shouldn't"), b = T('S01', 'exist') + 0.7; st.needle = t > a && t < b ? 1 - 1.0 * sm((t - a) / 0.25) * (1 - sm((t - b + 0.3) / 0.3)) : t > T('S02', 'entered') ? 1 + 0.0 : 1; }
  // floor display in the cab
  const pressT = T('S03', 'ten');
  st.press = sm((t - (pressT - 0.55)) / 0.45) * (1 - sm((t - pressT - 0.35) / 0.5));
  st.lit10 = t >= pressT ? 1 : 0;
  if (t >= T('S04', 'down')) st.display.arrow = 'down';
  if (t >= T('S05', 'strange')) { st.display.glitch = 1; st.display.txt = ['1', '?', '-1', '#', 'B', '0', '1', '%', '-', '0'][Math.floor(t * 15) % 10]; }
  if (t >= T('S05', 'ZERO')) { st.display = {txt: '0', arrow: '', glitch: 0, red: 1}; st.lit10 = 0; }
  if (t >= R.S04 && t < T('S04', 'down')) st.display.arrow = 'up';
  if (t >= T('S04', 'down') && t < T('S05', 'strange')) { st.display.arrow = 'down'; st.display.txt = '1'; }
  st.hand = sm((t - T('S12', 'hand') + 0.15) / 0.45);
  const alexStreet: V3 = [0, 0, 3.55];
  switch (s.name) {
    case 'S01': break;   // empty lobby
    case 'S02': {   // Alex walks in from behind the camera to the lobby elevator, steps in, turns round
      const a = R.S02, arrive = T('S02', 'elevator') - 0.25, u = sm((t - a) / (arrive - a));
      const z = lerp(3.5, -7.1, u), walking = t < arrive - 0.05;
      P.push({who: 'youngman', p: [150 + 0.25 * Math.sin(u * 3), 0, z], ...seq(lf, [[0, 'walk', 'neutral'], [Math.round((arrive - a) * 30), 'idle', 'tired']]), view: walking ? 'back' : 'front', pace: 0.9});
      break;
    }
    case 'S03': P.push({who: 'youngman', p: [0.15, 0, 3.0], act: 'idle', expr: 'tired', view: 'front'}); break;
    case 'S04': st.hideOuter = true;
      P.push({who: 'youngman', p: [-0.2, 0, 3.05], ...seq(lf, [[0, 'idle', 'tired'], [Math.round((T('S04', 'instead') - R.S04) * 30), 'lookSide', 'surprised'], [Math.round((T('S04', 'down') - R.S04) * 30), 'idle', 'worried'], [Math.round((T('S04', 'lights') - R.S04) * 30), 'idle', 'shock']]), view: 'front', gaze: [0.9, 2.2, 3.6]});
      break;
    case 'S05': st.hideOuter = t > T('S05', 'ZERO') + 0.3;
      P.push({who: 'youngman', p: [-0.2, 0, 3.05], ...seq(lf, [[0, 'idle', 'worried'], [Math.round((T('S05', 'ZERO') - R.S05) * 30), 'idle', 'shock']]), view: 'front', gaze: [0, 2.3, 4.0]});
      break;
    case 'S06': st.hideBack = true;
      P.push({who: 'youngman', p: [-0.05, 0, 3.15], act: 'idle', expr: 'worried', view: 'back'}); crowd(t, P, f); break;
    case 'S07': {
      const rev = t >= T('S07', 'but'); st.hideBack = !rev;
      P.push({who: 'youngman', p: [lerp(-0.05, 0, sm((t - R.S07) / 1.2)), 0, lerp(3.15, 3.55, sm((t - R.S07) / 1.2))], act: rev ? 'idle' : 'walk', expr: rev ? 'worried' : 'neutral', view: rev ? 'front' : 'back', pace: 0.5,
        ...(rev ? {gaze: [-3, 1.5, 9] as V3} : {})});
      crowd(t, P, f); break;
    }
    case 'S08': {
      // the featured double walks along the near sidewalk past the camera
      const fx = lerp(-4.5, 3.2, (t - R.S08) / (R.S09 - R.S08));
      P.push({who: 'youngman', p: [fx, 0, 6.0], act: 'walk', expr: 'neutral', pace: 0.85, gaze: t > T('S08', 'exactly') ? 'cam' : undefined, view: 'side', dir: 1});
      P.push({who: 'youngman', p: alexStreet, act: 'idle', expr: 'shock', view: 'front'});
      crowd(t, P, f); break;
    }
    case 'S09': {   // whisperer first (the camera frames the first youngman)
      const stop = T('S09', 'suddenly'), u = cl((t - R.S09) / (stop - R.S09));
      const wx = lerp(-3.2, WHISPER_STOP[0], 1 - (1 - u) * (1 - u));
      const lk = Math.round((T('S09', 'looked') - R.S09) * 30), wh = Math.round((T('S09', "you're") - R.S09) * 30);
      P.push({who: 'youngman', p: [wx, 0, WHISPER_STOP[2]], ...seq(lf, [[0, 'walk', 'neutral'], [Math.round((stop - R.S09) * 30), 'idle', 'neutral'], [lk, 'idle', 'surprised'], [wh, 'talk', 'worried']]),
        view: t < stop ? 'side' : 'front', dir: 1, gaze: t > T('S09', 'looked') ? ALEX_HEAD : undefined, talk: t > T('S09', "you're") && t < T('S09', 'here') + 0.45});
      P.push({who: 'youngman', p: [-0.45, 0, 3.75], act: 'idle', expr: 'worried', view: 'back'});
      crowd(t, P, f); break;
    }
    case 'S10': st.hideBack = true;
      P.push({who: 'youngman', p: [-0.45, 0, 3.75], act: 'idle', expr: t > TURN() + 0.4 ? 'shock' : 'worried', view: 'back'});
      P.push({who: 'youngman', p: WHISPER_STOP, act: 'idle', expr: 'neutral', view: 'front', gaze: 'cam'});
      crowd(t, P, f); break;
    case 'S11': {
      const back = sm((t - R.S11) / 0.8);
      P.push({who: 'youngman', p: [0, 0, lerp(3.55, 3.05, back)], ...seq(lf, [[0, 'idle', 'shock'], [Math.round((T('S11', 'before') - R.S11) * 30), 'slump', 'shock']]), view: 'front', gaze: 'cam'});
      P.push({who: 'youngman', p: [1.35, 0, 5.7], act: 'idle', expr: 'neutral', view: 'back'});
      crowd(t, P, f); break;
    }
    case 'S12': {
      const own = T('S12', 'own');
      const me: PersonP = {who: 'youngman', p: [-0.42, 0, 3.15], ...seq(lf, [[0, 'idle', 'shock'], [Math.round((own - R.S12) * 30), 'idle', 'shock']]), view: 'front', gaze: [0.05, 1.2, 4.1]};
      // the other Alex, right outside, his hand through the gap (first in the list from "own": the camera frames him)
      const him: PersonP = {who: 'youngman', p: [0.08, 0, 4.62], act: 'idle', expr: t > own ? 'smirk' : 'neutral', view: 'front', gaze: 'cam'};
      if (t >= own - 0.1) P.push(him, me); else P.push(me, him);
      crowd(t, P, f); break;
    }
  }
  return st;
}
