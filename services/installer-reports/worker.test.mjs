import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { execFileSync } from 'node:child_process';
import test from 'node:test';
import { Miniflare, Response } from 'miniflare';

const endpoint = 'https://installer-reports.infinityos.workers.dev/v1/installer';
const sample = JSON.parse(execFileSync('python3', ['-I', new URL(
    '../../root/usr/libexec/infinityos-installer-report', import.meta.url).pathname], {
    input: JSON.stringify({ backendException: {
        message: 'rsync could not read some files from the installation media (exit code 23). /home/PRIVATE',
    } }),
}));

test('installer to Worker to simulated GitHub, with real local D1', async t => {
    const calls = [];
    let status = 201;
    const worker = new Miniflare({
        modules: true, script: readFileSync(new URL('worker.mjs', import.meta.url), 'utf8'),
        compatibilityDate: '2026-05-01',
        d1Databases: ['REPORTS'], bindings: { GITHUB_TOKEN: 'test-secret' },
        outboundService: async request => {
            calls.push([request.url, request.method, request.headers, await request.json()]);
            return Response.json({ number: 42, detail: 'PRIVATE' }, { status });
        },
    });
    t.after(() => worker.dispose());
    const db = await worker.getD1Database('REPORTS');
    await db.prepare(readFileSync(new URL('schema.sql', import.meta.url), 'utf8')).run();
    const send = data => worker.dispatchFetch(endpoint, {
        method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Private': 'PRIVATE' },
        body: JSON.stringify(data),
    });
    assert.equal((await worker.dispatchFetch(endpoint)).status, 405);
    assert.equal((await send({ notes: 'x'.repeat(2048) })).status, 413);
    for (const bad of [{ text: 'PRIVATE' }, { build: 'user@example.com' }, { arch: ['x86_64'] },
        { signals: ['io-error', 'io-error'] }, { signals: ['@PRIVATE'] }, { failure: 'unknown\n@user' },
        { mediaCheck: 'payload-verified @PRIVATE' },
        { kernel: '192.168.1.1' }, { anaconda: '45.30\n' }, { infinityos: null }]) {
        assert.equal((await send({ ...sample, ...bad })).status, 422);
    }
    assert.equal(calls.length, 0);
    const results = await Promise.all([send(sample), send(sample)]);
    assert.equal(calls.length, 1);
    assert.ok(results.some(result => result.status === 201));
    assert.deepEqual(await (await send(sample)).json(), { issue: 42 });
    assert.equal(calls.length, 1);
    const [url, method, headers, issue] = calls[0];
    assert.equal(url, 'https://api.github.com/repos/InfinityOS-linux/infinityos/issues');
    assert.equal(method, 'POST');
    assert.equal(headers.get('Authorization'), 'Bearer test-secret');
    assert.equal(headers.get('X-Private'), null);
    assert.match(issue.title, /rsync-23/);
    assert.doesNotMatch(JSON.stringify(issue), /PRIVATE|test-secret/);
    assert.deepEqual(JSON.parse(issue.body.split('```json\n')[1].split('\n```')[0]), sample);

    const other = { ...sample, failure: 'rsync-2', mediaCheck: 'payload-verified',
        signals: ['system-files-read', 'boot-files-read'] };
    assert.equal((await send(other)).status, 429);
    await db.prepare('UPDATE reports SET created = created - 61').run();
    status = 403;
    const failed = await send(other);
    assert.equal(failed.status, 502);
    assert.deepEqual(await failed.json(), { error: 'unavailable' });
    await db.prepare('UPDATE reports SET created = created - 61').run();
    status = 201;
    assert.equal((await send(other)).status, 201);
    assert.equal(calls.length, 3);
});

test('GitHub App tokens are scoped and minted only when a report is accepted', async t => {
    const { generateKeyPairSync, verify } = await import('node:crypto');
    const { privateKey, publicKey } = generateKeyPairSync('rsa', { modulusLength: 2048 });
    const app = {
        installation: 123,
        client: 'test-client',
        key: privateKey.export({ type: 'pkcs8', format: 'der' }).toString('base64'),
    };
    let exchanges = 0;
    let submissions = 0;
    const worker = new Miniflare({
        modules: true, script: readFileSync(new URL('worker.mjs', import.meta.url), 'utf8'),
        compatibilityDate: '2026-05-01', d1Databases: ['REPORTS'],
        bindings: { GITHUB_APP: JSON.stringify(app) },
        outboundService: async request => {
            const auth = request.headers.get('authorization');
            assert.equal(request.method, 'POST');
            if (request.url === 'https://api.github.com/app/installations/123/access_tokens') {
                exchanges++;
                const [header, payload, sig] = auth.slice('Bearer '.length).split('.');
                const jwt = JSON.parse(Buffer.from(payload, 'base64url'));
                assert.equal(jwt.iss, app.client);
                assert.ok(jwt.exp - jwt.iat <= 600);
                assert.ok(verify('RSA-SHA256', Buffer.from(header + '.' + payload),
                    publicKey, Buffer.from(sig, 'base64url')));
                assert.deepEqual(await request.json(), {
                    repositories: ['infinityos'], permissions: { issues: 'write' },
                });
                return Response.json({
                    permissions: { issues: 'write' }, token: 'ephemeral',
                    repositories: [{ full_name: exchanges === 1 ? 'other/repo' : 'InfinityOS-linux/infinityos' }],
                }, { status: 201 });
            }
            assert.equal(request.url, 'https://api.github.com/repos/InfinityOS-linux/infinityos/issues');
            assert.equal(auth, 'Bearer ephemeral');
            submissions++;
            return Response.json({ number: 1234 }, { status: 201 });
        },
    });
    t.after(() => worker.dispose());
    const db = await worker.getD1Database('REPORTS');
    await db.prepare(readFileSync(new URL('schema.sql', import.meta.url), 'utf8')).run();
    const send = () => worker.dispatchFetch(endpoint, {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(sample),
    });
    assert.equal((await send()).status, 503);
    assert.equal(submissions, 0);
    assert.equal((await send()).status, 429);
    assert.equal(exchanges, 1);
    await db.prepare('UPDATE reports SET created = created - 61').run();
    assert.equal((await send()).status, 201);
    assert.deepEqual(await (await send()).json(), { issue: 1234 });
    assert.equal(submissions, 1);
    assert.equal(exchanges, 2);
});
