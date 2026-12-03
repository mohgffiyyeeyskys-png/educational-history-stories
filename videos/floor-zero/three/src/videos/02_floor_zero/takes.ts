// Floor Zero camera: 12 takes on the voice. 'youngman' = the first youngman in the staging list (Alex, or the whisperer in S09).
import {K, type Take, type Kick, type Whip, type Flash, type Props} from '../../engine/camera/takes_api';
import {T} from '../../engine/core/clock';
import {SHOT_REAL as R} from './timeline';
const FZ = 4.12;
export const PROPS: Props = {
  lift: [[150, 1.35, -6.0], [1.2, 1.5, 0.3]],        // lobby elevator: doors + dial
  panel: [[1.17, 1.3, FZ - 0.44], [0.02, 0.16, 0.12]],
  display: [[0, 2.28, FZ - 0.1], [0.24, 0.1, 0.02]],
  gap: [[0, 1.2, FZ], [0.18, 0.28, 0.1]],
  stare: [[0, 1.1, 9], [2.0, 0.9, 0.5]],           // the street seen out of the doors
  crowd: [[0, 0.9, 11], [3.6, 1, 2.5]],
  near: [[0.6, 1.2, 7.2], [1.1, 0.6, 0.4]],         // the nearest doubles, seen from the doorway
  door0: [[0, 1.5, FZ], [1.0, 1.6, 0.2]],
};
const cut = (name: string, ...k: Take['keys']): Take => ({name, keys: k});
export const TAKES: Take[] = [
  {name: 'S01', why: 'empty lobby at night, slow push on the elevator; the dial needle twitches to a floor that is not on it', keys: [
    K(R.S01, 'prop:lift', 'WS', 0, 6, 42, {push: 1.15, arc: 0}),
    K(T('S01', "shouldn't") - 0.3, 'prop:lift', 'MS', 0, 4, 40, {move: 'dolly', dur: 1.2, push: 1.04, arc: 0})]},
  {name: 'S02', why: 'Alex walks past the camera to the elevator; follow from behind, he turns in the cab', keys: [
    K(R.S02, 'youngman', 'FS', 8, 7, 42, {push: 1.05}),
    K(T('S02', 'entered'), 'youngman', 'FS', 0, 5, 40, {move: 'dolly', dur: 1.2, push: 1.06})]},
  {name: 'S03', why: 'insert: the finger presses 10', keys: [K(R.S03, 'prop:panel', 'CU', -62, 4, 40, {push: 1.08, arc: 0})]},
  {name: 'S04', why: 'Alex in the cab', keys: [K(R.S04, 'youngman', 'MCU', -22, 3, 42, {push: 1.06})]},
  cut('S04b', K(T('S04', 'down') - 0.1, 'prop:panel', 'CU', -62, 4, 40, {push: 1.06, arc: 0})),
  cut('S04c', K(T('S04', 'lights') - 0.05, 'youngman', 'MCU', -14, 2, 40, {push: 1.08})),
  {name: 'S05', why: 'the floor display above the doors: 1, glitch, ZERO', keys: [K(R.S05, 'prop:display', 'MCU', 180, -14, 40, {push: 1.1, arc: 0})]},
  cut('S05b', K(T('S05', 'ZERO') + 0.4, 'youngman', 'CU', 0, 0, 38, {push: 1.08})),
  {name: 'S06', why: 'behind Alex: the doors slowly open on floor zero', keys: [K(R.S06, 'prop:door0', 'MS', 180, 2, 44, {push: 1.08, arc: 0})]},
  {name: 'S07', why: 'out of the doors: his city at night', keys: [K(R.S07, 'prop:stare', 'MS', 180, 3, 50, {push: 1.12, arc: 0})]},
  cut('S07b', K(T('S07', 'but') - 0.05, 'prop:door0', 'WS', 8, 8, 42, {push: 1.08})),
  {name: 'S08', why: 'a passer-by: it is Alex', keys: [
    K(R.S08, 'youngman', 'MS', 6, 3, 40, {push: 1.05}),
    K(T('S08', 'exactly'), 'youngman', 'MCU', 10, 2, 38, {push: 1.08, move: 'dolly'})]},
  cut('S08b', K(T('S08', 'hundreds') - 0.05, 'prop:crowd', 'FS', 4, 24, 46, {crane: 14, push: 1.1})),
  {name: 'S09', why: 'one of them stops, looks up and whispers', keys: [
    K(R.S09, 'youngman', 'MS', 180, 4, 40, {push: 1.04, arc: 0}),
    K(T('S09', 'whispered'), 'youngman', 'CU', 180, 4, 38, {push: 1.1, move: 'dolly', dur: 0.9, arc: 0})]},
  {name: 'S10', why: 'from the doorway: every Alex turns toward him', keys: [K(R.S10, 'prop:stare', 'MS', 180, 2, 50, {push: 1.15, arc: 0})]},
  cut('S10b', K(T('S10', 'turned') - 0.1, 'prop:near', 'MS', 180, 2, 44, {push: 1.08, arc: 0})),
  {name: 'S11', why: 'the doors begin closing on his face', keys: [
    K(R.S11, 'youngman', 'MS', 0, 2, 40, {push: 1.08}),
    K(T('S11', 'just'), 'youngman', 'CU', 0, 0, 36, {push: 1.12, move: 'dolly', dur: 0.8})]},
  {name: 'S12', why: 'a hand in the gap', keys: [K(R.S12, 'prop:gap', 'MS', 180, 0, 42, {push: 1.06, arc: 0})]},
  cut('S12b', K(T('S12', 'own') - 0.05, 'youngman', 'MCU', 180, 0, 38, {push: 1.1, arc: 0})),
];
export const KICKS: Kick[] = [{t: T('S05', 'ZERO'), a: 0.6, z: 0.03}, {t: T('S10', 'turned'), a: 0.4, z: 0.02}, {t: T('S12', 'hand') + 0.2, a: 0.7, z: 0.03}];
export const WHIPS: Whip[] = [];
export const FLASHES: Flash[] = [];
