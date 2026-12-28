// The branding step embeds this factory in WebUI 90, using its React and PatternFly.
function createInstallerReport(React, cockpit, Body, Footer, Button, ErrorDetails) {
    const h = React.createElement;
    const _ = cockpit.gettext;
    const endpoint = 'https://installer-reports.infinityos.workers.dev/v1/installer';

    async function prepare(exception) {
        const process = cockpit.spawn(['/usr/libexec/infinityos-installer-report'],
            { superuser: 'require', err: 'ignore' });
        // Only the local classifier sees the exception. Never use the stack or context.
        const { name, message } = exception.frontendException || exception.backendException || {};
        const type = exception.frontendException ? 'frontendException' : 'backendException';
        process.input(JSON.stringify({ [type]: { name, message } }));
        return JSON.parse(await process);
    }

    async function submit(report) {
        // Keep Cockpit's same-origin policy. No curl configuration, redirects or retries.
        const process = cockpit.spawn(['/usr/bin/curl', '-q', '--silent', '--max-time', '20',
            '--max-filesize', '1024', '--header', 'Content-Type: application/json',
            '--data-binary', '@-', endpoint], { err: 'ignore' });
        process.input(JSON.stringify(report));
        return JSON.parse(await process);
    }

    return function InstallerReport({ exception, idPrefix, buttons }) {
        const [report, setReport] = React.useState(null);
        const [state, setState] = React.useState('preparing');
        const [issue, setIssue] = React.useState(null);
        const sending = React.useRef(false);
        const [offline, setOffline] = React.useState(navigator.onLine === false);

        React.useEffect(() => {
            const update = () => setOffline(navigator.onLine === false);
            window.addEventListener('online', update);
            window.addEventListener('offline', update);
            update();
            return () => {
                window.removeEventListener('online', update);
                window.removeEventListener('offline', update);
            };
        }, []);

        React.useEffect(() => {
            let active = true;
            prepare(exception).then(value => {
                if (active) {
                    setReport(value);
                    setState('ready');
                }
            }).catch(() => {
                if (active)
                    setState('unavailable');
            });
            return () => { active = false; };
        }, []);

        async function send() {
            if (!report || offline || sending.current || issue)
                return;
            sending.current = true;
            setState('sending');
            try {
                const result = await submit(report);
                if (Number.isSafeInteger(result.issue) && result.issue > 0) {
                    setIssue(result.issue);
                    setState('sent');
                } else {
                    setState(result.error === 'busy' ? 'busy' : 'failed');
                }
            } catch {
                setState('failed');
            } finally {
                sending.current = false;
            }
        }

        const status = {
            preparing: _('Preparing report on this computer…'),
            unavailable: _('Could not prepare a safe report. Nothing was sent.'),
            busy: _('Too many reports. Wait a minute before trying again.'),
            failed: _('Delivery could not be confirmed. Check your connection and try again.'),
            sent: cockpit.format(_('Tracked on GitHub as issue #$0.'), issue),
        };

        const sourceReadFailed = report?.failure === 'rsync-23' &&
            report.signals.includes('rsync-sender') && !report.signals.includes('rsync-receiver');
        const checkFailed = ['payload-failed', 'failed'].includes(report?.mediaCheck);
        const usedRecovery = ['recovery-requested', 'payload-verified'].includes(report?.mediaCheck);

        return h(React.Fragment, null,
            h(Body, null,
                h('div', { className: 'infinity-report' },
                    h(ErrorDetails, { exception, idPrefix }),
                    (checkFailed || sourceReadFailed) &&
                        h('p', null, checkFailed || usedRecovery
                            ? _('Verify the ISO checksum and write it to another USB drive. If the error returns, test the memory and storage.')
                            : _('Restart from the USB drive and choose “Advanced Recovery Install”. Review the destination again before installing.')),
                    h('section', { className: 'infinity-report-notice' },
                        h('strong', null, _('This report will be public on GitHub.')),
                        h('p', null, _('Anyone can read it in InfinityOS-linux/infinityos. No account is needed. Only the data below is sent. Error text and logs stay on this computer.')),
                        h('p', null, _('The reporting service sees your IP address but leaves it out of the issue.')),
                        report && h('details', null,
                            h('summary', null, _('Review report')),
                            h('pre', { tabIndex: 0 }, JSON.stringify(report, null, 2)))),
                    h('div', { role: 'status' }, status[state]))),
            h(Footer, null,
                !issue && state !== 'unavailable' && h('div', {
                    id: 'infinity-report-internet', role: 'status',
                }, offline ? _('You’re offline. Connect to the internet to send this report.')
                    : _('An internet connection is required to send this report.')),
                !issue && state !== 'unavailable' && h(Button, {
                    id: 'infinity-report-send', variant: 'primary', onClick: send,
                    'aria-describedby': 'infinity-report-internet',
                    isDisabled: !report || offline || state === 'sending', isLoading: state === 'sending',
                }, state === 'sending' ? _('Sending…') : _('Send public report')),
                buttons));
    };
}
