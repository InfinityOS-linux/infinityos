// SPDX-License-Identifier: GPL-3.0-or-later
// Half-height front panels. All coordinates, paths and labels are local;
// no controller or window strings are interpolated into the SVG.
const parts = `<defs>
<linearGradient id="shell" x2="0" y2="1"><stop stop-color="#6c6d7f"/><stop offset=".04" stop-color="#454754"/><stop offset=".26" stop-color="#323440"/><stop offset=".68" stop-color="#20222e"/><stop offset="1" stop-color="#10121b"/></linearGradient>
<linearGradient id="edge" x2=".24" y2=".97"><stop stop-color="#eee6ff"/><stop offset=".34" stop-color="#817e9a"/><stop offset=".8" stop-color="#3c3a4b"/></linearGradient>
<linearGradient id="white" x2=".25" y2=".95"><stop stop-color="#fff"/><stop offset=".45" stop-color="#d8dae4"/><stop offset="1" stop-color="#9393a6"/></linearGradient>
<linearGradient id="face" x2="0" y2="1"><stop stop-color="#535466"/><stop offset=".23" stop-color="#333441"/><stop offset="1" stop-color="#151623"/></linearGradient>
<radialGradient id="rubber" cx=".46" cy=".29" r=".7"><stop stop-color="#1b1c25"/><stop offset=".69" stop-color="#333541"/><stop offset=".78" stop-color="#171825"/><stop offset=".95" stop-color="#191b27"/><stop offset="1" stop-color="#070814"/></radialGradient>
<g id="stick"><circle r="49" fill="#0b0c13" stroke="#656574" stroke-width="2"/><circle r="45" fill="url(#face)"/><circle r="38" fill="url(#rubber)" stroke="#050611" stroke-width="3"/><circle r="34" fill="none" stroke="#777689" stroke-dasharray="1 3" stroke-width="2"/><circle r="28" fill="none" stroke="#545463" stroke-width="1.4"/></g>
<g id="cross"><path d="M-14 -42H14V-14H42V14H14V42H-14V14H-42V-14H-14Z" fill="url(#face)" stroke="#0a0a13" stroke-width="5" stroke-linejoin="round"/><path d="M-10 -38H10M18 -10H38M-38 -10H-18" fill="none" stroke="#737487" stroke-width="2" stroke-linecap="round"/><circle r="9" fill="#20202e"/></g>
<g id="view" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linejoin="round"><path d="M-5 3H-10V-8H4V-4"/><rect x="-4" y="-3" width="14" height="11" rx="1"/></g>
<path id="bars" d="M-7 -5H7M-7 0H7M-7 5H7" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>
<path id="share" d="M-7 5L-11 -3M0 3V-7M7 5L11 -3" stroke="currentColor" stroke-width="2.6" stroke-linecap="round"/>
<g id="steam"><circle r="21" fill="url(#face)" stroke="#0e0e17" stroke-width="3"/><g fill="none" stroke="#e0e2ed" stroke-width="2.5"><circle cx="5" cy="-5" r="5.7"/><circle cx="-6" cy="6" r="3.8"/><path d="M-18 1L-6 6L5 -5" stroke-width="4"/></g></g>
<g id="shoulders"><path d="M57 42L67 14Q70 8 81 7L139 9Q149 9 153 18L159 34Z" fill="url(#face)" stroke="#807d92" stroke-width="1.5"/><path d="M56 42L67 22Q77 17 95 17L153 19" fill="none" stroke="#0a0b12" stroke-width="3"/></g>
</defs>`;

const use = (id, x, y, scale = 1) =>
    `<use xlink:href="#${id}" transform="translate(${x} ${y}) scale(${scale})"/>`;
const group = (x, y, content) => `<g transform="translate(${x} ${y})">${content}</g>`;
const circle = (r, fill, stroke = '#0c0c14', width = 1.5) =>
    `<circle r="${r}" fill="${fill}" stroke="${stroke}" stroke-width="${width}"/>`;
const letter = (text, fill = 'currentColor') =>
    `<text fill="${fill}" text-anchor="middle" y="7.5" font-size="21" font-family="sans-serif" font-weight="700">${text}</text>`;
const menu = (x, y) => group(x, y, circle(15, 'url(#face)') + use('bars', 0, 0));
const shell = (d, light = false) =>
    `<path d="${d}" stroke="url(#edge)" stroke-width="2.1" fill="url(#${light ? 'white' : 'shell'})"/>`;

function svg(width, height, content, color = '#f2f0ff') {
    return `<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink"
        viewBox="0 0 ${width} ${height}" color="${color}">${parts}${content}</svg>`;
}

export function artwork(model) {
    const targets = [];
    function button(x, y, mark, color = '#f2f0ff') {
        const cap = circle(18, '#ccb0ff', '#fcf8ff', 2) + mark;
        targets.push({x, y, image: svg(44, 44, group(22, 22, cap), '#21103a')});
        return group(x, y, circle(18, 'url(#face)', '#11111a', 2.4) +
            `<g color="${color}">${mark}</g>`);
    }

    const ps = model === 'ps4' || model === 'ps5';
    const white = model === 'ps5';
    const nintendo = model === 'switch';
    const original = model === 'original';
    const shapes = ['M-8 6L0 -8L8 6Z', 'M-7 0a7 7 0 1 0 14 0a7 7 0 1 0-14 0',
        'M-6 -6L6 6M6 -6L-6 6', 'M-6 -6H6V6H-6Z'];
    const colors = ps ? ['#7de4cd', '#ff9e9d', '#96b6fd', '#ffabd2'] :
        ['#ffd146', '#fe7361', '#94e879', '#78baff'];
    function faces(x, y, gap) {
        return [[0, -1], [1, 0], [0, 1], [-1, 0]].map(([dx, dy], i) => {
            const color = white ? '#4b4d60' : model === 'xbox' || ps ? colors[i] : '#f0effa';
            const mark = ps ? `<path d="${shapes[i]}" fill="none" stroke="currentColor"
                stroke-width="2.6" stroke-linejoin="round"/>` : letter((nintendo ? 'XABY' : 'YBAX')[i]);
            const cx = x + gap * dx, cy = y + gap * dy;
            if (i === 3)
                return button(cx, cy, mark, color);
            const face = circle(original ? 15 : 18, white ? 'url(#white)' : 'url(#face)',
                white ? '#727181' : '#0a0a11', 2.4);
            return group(cx, cy, face + `<g color="${color}">${mark}</g>`);
        }).join('');
    }

    let body = use('shoulders', 0, 0) +
        '<g transform="translate(540 0) scale(-1 1)">' + use('shoulders', 0, 0) + '</g>';
    if (model === 'steam') {
        body += shell('M21 245Q20 137 42 57Q48 27 89 26L451 26Q492 27 498 57Q520 137 519 245L480 345H60Z');
        body += use('cross', 95, 100, .88) + use('stick', 204, 101, .88) +
            use('stick', 336, 101, .88) + use('steam', 270, 143, .85);
        body += `<path d="M266 52H274" stroke-linecap="round" stroke="#f8f6ff" stroke-width="4"/>
            <g stroke="#0a0b10" stroke-width="4" fill="url(#face)">
            <rect x="68" y="152" width="100" height="96" rx="14" transform="rotate(-13 118 200)"/>
            <rect x="372" y="152" width="100" height="96" rx="14" transform="rotate(13 422 200)"/></g>`;
        body += button(149, 53, use('view', 0, 0)) + menu(391, 53) + faces(441, 100, 35);
    } else if (original) {
        body += shell('M25 295Q3 208 33 80Q50 11 141 23Q270 39 399 23Q490 11 507 80Q537 208 515 295L330 330H210Z');
        for (const x of [108, 432])
            body += group(x, 106, circle(74, '#181923', '#5d5c6e', 2) + circle(68, 'url(#face)'));
        body += use('cross', 108, 106, 1.05) + use('steam', 270, 74, 1.25) + use('stick', 204, 157, .83);
        body += button(217, 71, '<path d="M-7 0L4 -7V7Z" fill="currentColor"/>') +
            menu(323, 71) + faces(317, 139, 29);
    } else if (ps) {
        body += shell('M17 267Q23 115 56 56Q72 26 112 26Q270 33 428 26Q468 26 484 56Q517 115 523 267L387 310H153Z', white);
        body += `<path d="M111 279L153 168Q176 137 179 78L176 29H364L361 78Q364 137 387 168L429 279" fill="#181924"/>
            <path d="M168 32L184 111Q186 126 201 127H339Q354 126 356 111L372 32" stroke="${white ? '#8290ff' : '#12121c'}" stroke-width="6" fill="none"/>`;
        body += shell('M166 29H374L352 107Q350 117 337 118H203Q190 117 188 107Z', white);
        for (let row = 0; row < 3; row++)
            for (let i = -3; i <= 3; i++)
                body += group(270 + 6 * i, 132 + 6 * row, circle(1.4, '#89899b', 'none'));
        body += use('stick', 187, 190, .93) + use('stick', 353, 190, .93) + use('cross', 101, 106, .87);
        body += button(147, 55, white ? use('share', 0, 0) :
            '<rect x="-4" y="-9" width="8" height="18" rx="4" fill="currentColor"/>') +
            menu(393, 55) + faces(439, 106, 35);
    } else if (model === 'deck') {
        body += shell('M10 250V65Q10 22 55 22H485Q530 22 530 65V250Z');
        body += '<rect x="158" y="30" width="224" height="194" rx="9" stroke="#090913" stroke-width="8" fill="#19182a"/>';
        body += use('cross', 50, 86, .68) + use('stick', 115, 92, .74) + use('stick', 425, 92, .74);
        body += button(93, 44, use('view', 0, 0)) + menu(447, 44) + faces(488, 86, 28);
    } else {
        body += shell('M15 277Q25 169 59 59Q68 23 119 23L210 31Q270 14 330 31L421 23Q472 23 481 59Q515 169 525 277L397 340H143Z');
        body += use('stick', 123, 97) + use('cross', 200, 169, .92) + use('stick', 340, 169, .91);
        if (model === 'xbox') {
            body += group(270, 63, circle(23, '#e1e3ee', '#0c101c', 4) +
                '<path d="M-19 10Q-17 1 0 -12Q9 -19 14 -16Q1 -10 -19 15M19 10Q17 1 0 -12Q-9 -19 -14 -16Q-1 -10 19 15" fill="#222633"/>');
        }
        body += nintendo ? button(210, 73, letter('−')) + group(330, 73, circle(15, 'url(#face)') + letter('+')) :
            button(226, 100, use('view', 0, 0)) + menu(314, 100);
        body += faces(417, 97, 37);
    }
    return {image: svg(540, 164, body), targets};
}

// Short, passive connection banner. Keep controller names and labels local.
const models = {
    ps5: ['DualSense', 'Create', '□', 'PS'],
    ps4: ['DualShock 4', 'Share', '□', 'PS'],
    steam: ['Steam Controller', 'View', 'X', 'Steam'],
    original: ['Steam Controller', 'Back', 'X', 'Steam'],
    deck: ['Steam Deck', 'View', 'X', 'Steam'],
    switch: ['Switch Controller', '−', 'Y', 'Home'],
    xbox: ['Xbox Controller', 'View', 'X', 'Xbox'],
    generic: ['Controller', 'View / Share', 'X', 'Guide'],
};

export function connectionCard(model, translate = text => text) {
    if (!Object.hasOwn(models, model)) return null;
    const [name, view, key, guide] = models[model];
    const pad = artwork(model).image.replace('<svg ', '<svg x="4" y="74" width="188" height="58" ');
    const cap = (x, y, w, text) => `<rect x="${x}" y="${y}" width="${w}" height="24" rx="8"
        fill="#39304f" stroke="#67577f"/><text x="${x+w/2}" y="${y+17}" text-anchor="middle"
        font-weight="600" font-size="14" fill="#efe5ff">${text}</text>`;
    const w = Math.max(50, view.length*8+16);
    return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 532 138">
      <defs>
        <linearGradient id="card"><stop stop-color="#322350"/><stop offset=".46" stop-color="#1b172c"/><stop offset="1" stop-color="#161423"/></linearGradient>
        <linearGradient id="line"><stop stop-color="#6ce8ff"/><stop offset=".51" stop-color="#c1a0ff"/><stop offset="1" stop-color="#ff85ba"/></linearGradient>
        <clipPath id="frame"><rect x="1" y="1" width="530" height="130" rx="24"/></clipPath>
      </defs>
      <rect x="1" y="1" width="530" height="130" rx="24" fill="url(#card)" stroke="#5d5078"/>
      <g clip-path="url(#frame)">
        <path d="M26 2 H506" stroke="url(#line)" stroke-width="2.5"/>
        <g font-family="IBM Plex Sans, sans-serif" fill="#fcfaff">
          <circle cx="27" cy="30" r="4.5" fill="#76f3bf"/>
          <text x="40" y="35" font-size="15" font-weight="600" fill="#93ebcc">${translate('Connected')}</text>
          <text x="22" y="60" font-size="18" font-weight="bold">${name}</text>
          <path d="M196 19V113" stroke="#49405d"/>
          <g font-size="16"><text x="216" y="38">${translate('Mouse mode')}</text><text x="216" y="72">${translate('Keyboard')}</text><text x="216" y="106">${translate('Open launcher')}</text></g>
          <g fill="#c6badb" font-size="14"><text x="504" y="37" text-anchor="end">${translate('Hold 1 s')}</text>
          <text x="504" y="105" text-anchor="end">${translate('Hold')}</text><text x="459" y="72">+</text></g>
          ${cap(444-w,20,w,view)}${cap(451-w,54,w,view)}${cap(476,54,30,key)}${cap(400,88,60,guide)}
        </g>${pad}
      </g></svg>`;
}
