// usage: VIDEO=02_floor_zero REMOTION_LOOK=full node scripts/stills_fz.mjs <outDir> <frames comma> [Preview|Video]
// one bundle, many stills (cloud sandbox: headless shell + swangle)
import {bundle} from '@remotion/bundler';
import {renderStill, selectComposition} from '@remotion/renderer';
import path from 'path'; import fs from 'fs'; import webpack from 'webpack';
const [out, frames, id = 'Preview'] = process.argv.slice(2);
fs.mkdirSync(out, {recursive: true});
const v = process.env.VIDEO || '01_example', full = process.env.REMOTION_LOOK === 'full';
const webpackOverride = (c) => {
  const plugins = full ? [...(c.plugins ?? []), new webpack.NormalModuleReplacementPlugin(/(^|\/)chars\/(rig|charparts|faceLight)$/, (r) => { r.request = r.request.replace(/chars\/(rig|charparts|faceLight)$/, 'chars_full/$1'); })] : c.plugins;
  return {...c, plugins, resolve: {...c.resolve, alias: {...(c.resolve?.alias ?? {}), '@story': path.resolve(process.cwd(), 'src/videos', v)}}};
};
const serveUrl = await bundle({entryPoint: path.resolve('src/index.ts'), webpackOverride, publicDir: path.resolve('public')});
const opts = {browserExecutable: '/opt/pw-browsers/chromium_headless_shell-1243/chrome-headless-shell-linux64/chrome-headless-shell', chromiumOptions: {gl: 'swangle'}, timeoutInMilliseconds: 600000, logLevel: 'error'};
const composition = await selectComposition({serveUrl, id, ...opts});
for (const f of frames.split(',').map(Number)) {
  const t = Date.now();
  await renderStill({composition, serveUrl, output: path.join(out, `f${String(f).padStart(4, '0')}.png`), frame: f, ...opts});
  console.log('frame', f, ((Date.now() - t) / 1000).toFixed(1) + 's');
}
