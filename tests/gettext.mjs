import {readFileSync} from 'node:fs';

// The shell fixtures run in Node without GLib. Read the actual single-line
// catalog entries so translated assertions also exercise the shipped strings.
export function dgettextFor(locale) {
    return (domain, message) => {
        const lang = locale.split(/[_.@-]/)[0];
        if (lang === 'en') return message;
        const pkg = domain === 'infinityos-shell' ? 'infinityos-shell-extensions' : domain;
        const po = readFileSync(new URL(`../packages/${pkg}/po/${domain}/${lang}.po`, import.meta.url), 'utf8');
        const prefix = 'msgid ' + JSON.stringify(message) + '\nmsgstr ';
        const value = po.split(prefix)[1]?.split('\n')[0];
        return value ? JSON.parse(value) : message;
    };
}
