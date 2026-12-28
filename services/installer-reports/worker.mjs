// Cloudflare Worker. Treat every submission as untrusted, even from a released ISO.
const github = 'https://api.github.com';
const appHeaders = {
    'Accept': 'application/vnd.github+json',
    'Content-Type': 'application/json',
    'User-Agent': 'InfinityOS-installer-reports',
    'CF-Connecting-IP': '0.0.0.0',
    'X-GitHub-Api-Version': '2026-03-10',
};

function base64url(bytes) {
    return btoa(String.fromCharCode(...bytes)).replaceAll('+', '-').replaceAll('/', '_').replace(/=+$/, '');
}

// Exchange the dedicated GitHub App key only after D1 reserves a submission.
// The short-lived token is restricted to this repository, with Issues write.
async function botToken(config) {
    const { client, installation, key } = JSON.parse(config);
    if (!Number.isSafeInteger(installation) || installation < 1)
        throw new Error('Invalid installation');
    const algorithm = { name: 'RSASSA-PKCS1-v1_5', hash: 'SHA-256' };
    const pkcs8 = Uint8Array.from(atob(key), char => char.charCodeAt(0));
    const signingKey = await crypto.subtle.importKey('pkcs8', pkcs8, algorithm, false, ['sign']);
    const now = Math.floor(Date.now() / 1000);
    const encoder = new TextEncoder();
    const encode = obj => base64url(encoder.encode(JSON.stringify(obj)));
    const data = encode({ alg: 'RS256', typ: 'JWT' }) + '.' +
        encode({ iat: now - 60, exp: now + 300, iss: client });
    const signature = await crypto.subtle.sign(algorithm, signingKey, encoder.encode(data));
    const jwt = data + '.' + base64url(new Uint8Array(signature));
    const result = await fetch(github + '/app/installations/' + installation + '/access_tokens', {
        method: 'POST', redirect: 'manual', signal: AbortSignal.timeout(5000),
        headers: { ...appHeaders, Authorization: 'Bearer ' + jwt },
        body: JSON.stringify({ repositories: ['infinityos'], permissions: { issues: 'write' } }),
    });
    if (result.status !== 201)
        throw new Error('App authentication failed');
    const { token, permissions, repositories } = await result.json();
    if (!token || permissions?.issues !== 'write' || repositories?.length !== 1 ||
        repositories[0].full_name !== 'InfinityOS-linux/infinityos')
        throw new Error('Unexpected bot scope');
    return token;
}

const issues = 'https://api.github.com/repos/InfinityOS-linux/infinityos/issues';
const version = /^(?:unknown|[0-9]{1,3}(?:\.[0-9]{1,3}){1,2})$/;
const fields = {
    infinityos: version,
    build: /^(?:[a-f0-9]{12}|unknown)$/,
    arch: /^(?:x86_64|aarch64|unknown)$/,
    firmware: /^(?:uefi|bios)$/,
    kernel: version,
    anaconda: version,
    webui: /^90$/,
    liveFilesystem: /^(?:erofs|squashfs|ext4|unknown)$/,
    mediaCheck: /^(?:requested|not-requested|unknown|passed|failed|aborted|recovery-requested|payload-verified|payload-failed)$/,
    failure: /^(?:rsync-2|rsync-23|webui|payload|bootloader|storage|kickstart|unknown)$/,
};
const signals = [
    'rsync-sender', 'rsync-receiver', 'io-error', 'structure-needs-cleaning',
    'operation-unsupported', 'live-source-error', 'sos-read', 'infinity-icons-read',
    'boot-files-read', 'system-files-read', 'live-filesystem', 'usb-reset',
    'usb-disconnect', 'nvme-timeout', 'disk-full', 'read-only', 'permission-denied',
    'out-of-memory', 'checksum',
];

function validate(data) {
    if (!data || Object.keys(data).length !== Object.keys(fields).length + 1)
        return null;
    const report = {};
    for (const [field, rule] of Object.entries(fields)) {
        const value = data[field];
        if (typeof value !== 'string' || !rule.test(value))
            return null;
        report[field] = value;
    }
    if (!Array.isArray(data.signals))
        return null;
    report.signals = signals.filter(signal => data.signals.includes(signal));
    if (report.signals.length !== data.signals.length)
        return null;
    return report;
}

const reply = (status, data) => Response.json(data, {
    status, headers: { 'cache-control': 'no-store' },
});

async function publish(report, env) {
    // Canonical data only. No request headers, address, referrer or client identity.
    const signature = JSON.stringify(report);
    const db = env.REPORTS;
    // Serialize concurrent reservations in one D1 transaction. Keep successful
    // matches for a day and allow an uncertain delivery to cool down for a minute.
    const [, inserted, existing] = await db.batch([
        db.prepare('DELETE FROM reports WHERE created <= unixepoch() - 86400'),
        db.prepare(`INSERT INTO reports (signature, created)
            SELECT ?, unixepoch()
            WHERE NOT EXISTS (SELECT 1 FROM reports WHERE created > unixepoch() - 60)
              AND (SELECT count(*) FROM reports WHERE created > unixepoch() - 3600) < 15
              AND (SELECT count(*) FROM reports) < 30
            ON CONFLICT(signature) DO UPDATE SET created = excluded.created
              WHERE reports.issue IS NULL`).bind(signature),
        db.prepare('SELECT issue FROM reports WHERE signature = ?').bind(signature),
    ]);
    if (existing.results[0]?.issue)
        return reply(200, { issue: existing.results[0].issue });
    if (inserted.meta.changes !== 1)
        return reply(429, { error: 'busy' });

    const token = env.GITHUB_APP ? await botToken(env.GITHUB_APP) : env.GITHUB_TOKEN;
    const response = await fetch(issues, {
        method: 'POST',
        redirect: 'manual',
        signal: AbortSignal.timeout(12000),
        headers: { ...appHeaders, Authorization: 'Bearer ' + token },
        body: JSON.stringify({
            title: '[Installer] ' + report.failure + ' · InfinityOS ' + report.infinityos + ' · ' + report.arch,
            body: 'Anonymous installer diagnostics. Signals show symptoms only.\n\n' +
                '```json\n' + JSON.stringify(report, null, 2) + '\n```',
        }),
    });
    if (response.status !== 201)
        return reply(502, { error: 'unavailable' });
    const { number } = await response.json();
    if (!Number.isSafeInteger(number) || number < 1)
        return reply(502, { error: 'unavailable' });
    await db.prepare('UPDATE reports SET issue = ? WHERE signature = ?').bind(number, signature).run();
    return reply(201, { issue: number });
}

export default {
    async fetch(request, env) {
        const url = new URL(request.url);
        if (url.pathname !== '/v1/installer' || url.search)
            return reply(404, { error: 'missing' });
        if (request.method !== 'POST')
            return reply(405, { error: 'method' });
        if (request.headers.get('content-type') !== 'application/json')
            return reply(415, { error: 'type' });
        if (!request.body || request.headers.has('content-encoding'))
            return reply(400, { error: 'body' });
        let report;
        try {
            // Bound actual bytes, including requests without Content-Length.
            const bytes = new Uint8Array(1024);
            let used = 0;
            for await (const chunk of request.body) {
                if (used + chunk.length > bytes.length)
                    return reply(413, { error: 'size' });
                bytes.set(chunk, used);
                used += chunk.length;
            }
            report = validate(JSON.parse(new TextDecoder().decode(bytes.subarray(0, used))));
        } catch {
            return reply(400, { error: 'json' });
        }
        if (!report)
            return reply(422, { error: 'invalid' });
        try {
            if ((env.GITHUB_APP || env.GITHUB_TOKEN) && env.REPORTS)
                return await publish(report, env);
        } catch {
            // Keep credentials, upstream errors and request data out of responses and logs.
        }
        return reply(503, { error: 'unavailable' });
    },
};
