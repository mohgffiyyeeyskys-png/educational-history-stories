// Floor Zero light story. Interiors (lobby, cab) are practical-lit; floor zero is a blue night street in the wrong colours.
import type {Tod} from '../../engine/look/look';
import {SHOT_REAL as R} from './timeline';
import {T} from '../../engine/core/clock';
type V3 = [number, number, number];
export const TOD: [number, Tod][] = [[0, 'workshop'], [R.S07, 'day'], [R.S12, 'workshop']];
type Int = {centre: [number, number]; pool: V3; lamp: V3; lampPt: V3; cool: V3; warm: V3};
const LOBBY: Int = {centre: [150, -1.5], pool: [150, 0, -2.5], lamp: [150, 3.3, -0.5], lampPt: [150, 3.1, -1.5], cool: [145, 2.2, 3], warm: [150, 2.8, 0]};
const CAB: Int = {centre: [0, 3.0], pool: [0, 0, 3.0], lamp: [0.1, 2.35, 2.8], lampPt: [0, 2.25, 2.9], cool: [0, 1.8, 6.0], warm: [0, 2.2, 3.0]};
const BY: Record<string, Int> = {S01: LOBBY, S02: LOBBY, S03: CAB, S04: CAB, S05: CAB, S06: CAB, S12: CAB};
/** per-shot practical interior (the patched Video.tsx asks INTERIOR.at(shot)) */
export const INTERIOR = {shots: Object.keys(BY), ...CAB, at: (n: string): Int | null => BY[n] ?? null};
const cl = (x: number) => Math.max(0, Math.min(1, x));
const OPEN = () => T('S06', 'opened');
/** night mood 0..1: the cab is warm until the doors open on floor zero, then the blue night pours in */
export const MOOD = (f: number) => {
  const t = f / 30;
  if (t < R.S06) return 0;
  if (t < R.S07) return 0.75 * cl((t - T('S06', 'doors')) / (OPEN() + 0.4 - T('S06', 'doors')));
  if (t < R.S12) return 1;
  return 0.7;
};
// ---- CSS filter over the 3D frame: light flicker (S04), display glitch (S05), wrong colours on floor zero ----
const hash = (n: number) => { const s = Math.sin(n * 127.1 + 311.7) * 43758.5453; return s - Math.floor(s); };
export const HUE = -22;   // floor zero: the colours are shifted
export const FILTER = (f: number): string | undefined => {
  const t = f / 30, out: string[] = [];
  // the lights flicker (S04 "The lights flickered.")
  const fl0 = T('S04', 'lights');
  if (t >= fl0 && t < fl0 + 1.25) { const k = Math.floor((t - fl0) * 30 / 2); const v = [1, 0.25, 1, 0.12, 0.7, 1, 0.2, 0.05, 0.6, 1, 0.35, 1, 1, 0.5, 1, 1, 1, 1, 1, 1][k] ?? 1; if (v < 1) out.push(`brightness(${v})`); }
  // the screen glitches before ZERO
  const g0 = T('S05', 'strange'), g1 = T('S05', 'ZERO');
  if (t >= g0 && t < g1 + 0.12) { const k = Math.floor(t * 15); if (hash(k) > 0.45) out.push(`hue-rotate(${Math.round((hash(k + 7) - 0.5) * 160)}deg) contrast(1.25)`); }
  // floor zero: wrong colours, from the moment the doors open to the end
  const h0 = T('S06', 'opened');
  if (t >= h0) { const k = t < R.S07 ? cl((t - h0) / 1.6) : 1; out.push(`hue-rotate(${Math.round(HUE * k)}deg) saturate(${(1 + 0.25 * k).toFixed(2)})`); }
  return out.length ? out.join(' ') : undefined;
};
/** lamp glow sprites (the patched Video.tsx draws these instead of the grocery's): lobby pendants + the sconces by the floor-zero door */
export const FX_LAMPS: V3[] = [[148, 3.0, -2.5], [152, 3.0, -2.5], [150, 3.0, -4.6], [-1.15, 2.45, 4.32], [1.15, 2.45, 4.32]];
