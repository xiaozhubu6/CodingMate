/* Buck 资产出图：从 brand-workshop.html 切出无 DOM 的生成核，落成可嵌入文件。
   用法：node assets/mascot/buck/build.mjs [svg|png|icon|sheet|all]  */
import fs from 'node:fs';
import {execSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';
import path from 'node:path';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(HERE, '../../..');
const SRC = `${ROOT}/brand-workshop.html`;
const CHROME = process.env.CHROME || '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome';
const STATES = ['idle', 'working', 'waiting', 'approval', 'done', 'error'];
/* 挂载点 → 档位文件后缀：14 状态栏 / 20 会话头像 / 38 欢迎页 / 88 空态 */
const SLOTS = [[14, '--tiny'], [20, '--tiny'], [38, '--head'], [88, '']];

const html = fs.readFileSync(SRC, 'utf8');
const core = html.slice(html.indexOf('const STATES={'), html.indexOf('function famCtlsHTML'));
fs.writeFileSync('/tmp/buck-core.mjs',
  core.replace(/export \{[^}]+\};\s*$/, '') + '\nexport {STATES, C, character, tier, FAMS, PAWS, INK, CREAM, BROWN};\n');
const {character, FAMS, PAWS, C, STATES: SMAP} = await import('/tmp/buck-core.mjs');

function standalone(svg) {
  const [, , w, h] = svg.match(/viewBox="([\d.\- ]+)"/)[1].split(' ').map(Number);
  return svg.replace('width="100%" height="100%"', `width="${Math.ceil(w)}" height="${Math.ceil(h)}"`);
}
function shot(pageHtml, out, px) {
  fs.writeFileSync('/tmp/buck-shot.html', pageHtml);
  const win = Math.max(px, 64);
  execSync(`${CHROME.replace(/ /g, '\\ ')} --headless=new --disable-gpu --hide-scrollbars `
    + `--default-background-color=00000000 --force-device-scale-factor=1 `
    + `--window-size=${win},${win} --virtual-time-budget=6000 --screenshot=/tmp/buck-shot.png `
    + `file:///tmp/buck-shot.html`, {stdio: 'ignore'});
  execSync(`python3 -c "from PIL import Image;Image.open('/tmp/buck-shot.png').crop((0,0,${px},${px})).save('${out}')"`);
}
const page = (src, px) =>
  `<meta charset=utf-8><style>*{margin:0}body{background:transparent}img{width:${px}px;height:${px}px;display:block}</style><img src="file://${src}">`;

const what = process.argv[2] || 'all';

if (what === 'svg' || what === 'all') {
  fs.mkdirSync(`${HERE}/svg/states`, {recursive: true});
  fs.mkdirSync(`${HERE}/svg/mark`, {recursive: true});
  for (const [suf, o] of [['', {}], ['--head', {micro: true}], ['--tiny', {micro: true, tiny: true}]])
    for (const s of STATES)
      fs.writeFileSync(`${HERE}/svg/states/${s}${suf}.svg`, standalone(character(s, o)));

  const gdef = Object.assign({}, FAMS.beaver.def);
  const glyph = tk => ({
    inner: FAMS.beaver.glyph(gdef, tk),
    t: tk === 'full' ? ' transform="translate(32 32) scale(0.84) translate(-32 -32)"' : ''
  });
  for (const [tk, name] of [['full', 'mark'], ['mid', 'mark--mid'], ['micro', 'mark--micro']]) {
    const {inner, t} = glyph(tk);
    fs.writeFileSync(`${HERE}/svg/mark/${name}.svg`,
      `<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64" viewBox="0 0 64 64" `
      + `fill="currentColor" stroke="currentColor"><g${t}>${inner}</g></svg>`);
  }
  const {inner, t} = glyph('full');
  fs.writeFileSync(`${HERE}/svg/mark/icon-tile.svg`,
    `<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64" viewBox="0 0 64 64">`
    + `<defs><linearGradient id="bg" x1="0" y1="0" x2="1" y2="1" gradientTransform="rotate(135 .5 .5)">`
    + `<stop offset="0" stop-color="hsl(43 91% 57%)"/><stop offset="1" stop-color="hsl(28 88% 48%)"/></linearGradient></defs>`
    + `<rect x="3" y="3" width="58" height="58" rx="16" fill="url(#bg)"/>`
    + `<g fill="#fff" stroke="#fff"${t}>${inner}</g></svg>`);
  console.log('svg', 18 + 4);
}

if (what === 'png' || what === 'all') {
  for (const [size, suf] of SLOTS) {
    fs.mkdirSync(`${HERE}/png/${size}`, {recursive: true});
    for (const st of STATES) {
      const svg = `${HERE}/svg/states/${st}${suf}.svg`;
      for (const dpr of [1, 2])
        shot(page(svg, size * dpr), `${HERE}/png/${size}/${st}${dpr === 2 ? '@2x' : ''}.png`, size * dpr);
    }
    console.log('png', size);
  }
}

if (what === 'icon' || what === 'all') {
  fs.mkdirSync(`${HERE}/icon`, {recursive: true});
  for (const s of [16, 32, 64, 128, 256, 512, 1024])
    shot(page(`${HERE}/svg/mark/icon-tile.svg`, s), `${HERE}/icon/icon-${s}.png`, s);
  console.log('icon 7');
}

/* 状态表：六格全部由 character() 现算，形体参数一次传入，不存在逐张漂移 */
if (what === 'sheet' || what === 'all') {
  const EYE = {dot: '圆点', lid: '垂睑', small: '微眯', wide: '瞪圆', arc: '月牙', line: '平线'};
  const sg = n => `${n > 0 ? '+' : ''}${n}`;
  const cells = STATES.map(s => {
    const st = SMAP[s];
    return `<div class="cell"><div class="fig">${character(s, {})}</div>`
      + `<div class="nm">${st.label}<span class="k">${s}</span></div>`
      + `<div class="vr">眼 ${EYE[st.eye]} ／ 眉 ${sg(st.brow)}° ／ 倾 ${sg(st.tilt)}° ／ 掌 ${PAWS[st.arms]}<br>`
      + `<span class="ev">事件 ${st.ev}</span></div></div>`;
  }).join('');
  const W = 1124, H = 1048;
  fs.writeFileSync('/tmp/buck-sheet.html',
    `<!doctype html><meta charset=utf-8><style>`
    + `*{margin:0;box-sizing:border-box}html,body{width:${W}px;height:${H}px;overflow:hidden}`
    + `body{background:${'#17191F'};color:${'#F1E8D9'};font-family:"PingFang SC","Hiragino Sans GB",sans-serif}`
    + `.hd{padding:26px 32px 0}.hd b{font-size:25px;font-weight:600;letter-spacing:.03em}`
    + `.sub{font-size:12.5px;opacity:.6;margin-top:9px;line-height:1.75}`
    + `.grid{display:grid;grid-template-columns:repeat(3,340px);gap:8px 20px;padding:16px 32px 0}`
    + `.cell{border:1px solid rgba(241,232,217,.15);border-radius:16px;padding:8px 14px 12px}`
    + `.fig{height:298px}.nm{font-size:16px;font-weight:600;display:flex;align-items:baseline;gap:9px}`
    + `.k{font-size:10.5px;opacity:.42;font-family:ui-monospace,Menlo,monospace;font-weight:400}`
    + `.vr{font-size:11.5px;opacity:.74;line-height:1.75;margin-top:4px}`
    + `.ev{opacity:.62}.ft{padding:14px 32px 0;font-size:12px;opacity:.62;line-height:1.9}`
    + `</style><div class="hd"><b>Buck · 状态表</b>`
    + `<div class="sub">参数化矢量版 — 六格共用同一套形体（轮廓 ${C.sw} ／ 头宽 ${C.hw} ／ 身宽 ${C.bw}）、同一张嘴。<br>`
    + `状态只走四个变量：眼形 · 眉角 · 体倾 · 掌型。</div></div>`
    + `<div class="grid">${cells}</div>`
    + `<div class="ft">不照搬位图漂移：方巾蓝灰是色板外第 5 色，收回奶油白配棕结；吐舌与撇嘴两个嘴型不进矢量，`
    + `完成／失败改由眼形＋眉角＋掌型承担；挎包只在第 2 格出现，矢量版统一不挂，配饰只留方巾。</div>`);
  execSync(`${CHROME.replace(/ /g, '\\ ')} --headless=new --disable-gpu --hide-scrollbars `
    + `--default-background-color=00000000 --force-device-scale-factor=2 `
    + `--window-size=${W},${H} --virtual-time-budget=8000 --screenshot=${HERE}/states-sheet.png `
    + `file:///tmp/buck-sheet.html`, {stdio: 'ignore'});
  console.log('sheet', `${W}x${H}@2`);
}
