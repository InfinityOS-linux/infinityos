"""Provision mail settings from GNOME Online Accounts. Authentication stays with the client."""
import configparser
import fcntl
import json
import os
import re
import subprocess
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

from welcome_i18n import tr

MAIL_CLIENTS = {"GNOME Evolution": "org.gnome.Evolution", "Mozilla Thunderbird": "org.mozilla.thunderbird"}
THUNDERBIRD_IDS = ("org.mozilla.thunderbird", "org.mozilla.Thunderbird", "org.mozilla.thunderbird_esr")


def connected_mail(objects):
    """Snapshot public account settings while the proxies are on the GTK thread."""
    result = []
    for obj in objects:
        account, mail = obj.get_account(), obj.get_mail()
        if not account or not mail or account.props.mail_disabled or account.props.attention_needed:
            continue
        address = mail.props.email_address
        if not address:
            continue
        provider = account.props.provider_type
        record = dict(id=account.props.id, address=address, name=mail.props.name or address, provider=provider,
                      username=account.props.identity or address)
        for protocol in ("imap", "smtp"):
            for field in ("host", "user_name", "supported", "use_ssl", "use_tls"):
                key = f"{protocol}_{field}"
                record[key] = getattr(mail.props, key)
        record["smtp_use_auth"] = mail.props.smtp_use_auth
        record["smtp_auth_xoauth2"] = mail.props.smtp_auth_xoauth2
        exchange = obj.get_exchange()
        record["exchange_host"] = exchange.props.host if exchange else None
        result.append(record)
    return tuple(result)


def verify_mail_accounts(selected):
    import gi
    gi.require_version("Goa", "1.0")
    from gi.repository import Goa
    client = Goa.Client.new_sync(None)
    by_id = {obj.get_account().props.id: obj for obj in client.get_accounts() if obj.get_account()}
    verified = []
    for mail in selected:
        obj = by_id.get(mail["id"])
        if (not obj or not obj.get_mail() or obj.get_account().props.mail_disabled or
                obj.get_mail().props.email_address != mail["address"]):
            raise RuntimeError(tr("Reconnect your mail account in GNOME Online Accounts and retry."))
        obj.get_account().call_ensure_credentials_sync(None)
        verified.extend(connected_mail([obj]))
    if len(verified) != len(selected):
        raise RuntimeError(tr("Reconnect your mail account in GNOME Online Accounts and retry."))
    return verified


def _endpoint(host, ssl, starttls, protocol):
    uri = urlsplit("//" + host)
    if not uri.hostname or uri.username or uri.path or uri.query or uri.fragment:
        raise ValueError(tr("Invalid mail server address."))
    port = uri.port or ((993 if ssl else 143) if protocol == "imap" else (465 if ssl else 587))
    return uri.hostname, port, 3 if ssl else 2 if starttls else 0


def server_settings(mail):
    """Return incoming, outgoing and (for EWS) Exchange transport preferences."""
    address = mail["address"]
    if mail["provider"] == "exchange":
        host = mail["exchange_host"]
        if not host:
            raise ValueError(tr("GNOME did not provide an Exchange server."))
        endpoint = urlsplit("//" + host)
        if not endpoint.hostname or endpoint.username or endpoint.path or endpoint.query or endpoint.fragment:
            raise ValueError(tr("Invalid mail server address."))
        url = f"https://{endpoint.netloc}/EWS/Exchange.asmx"
        return (dict(type="ews", hostname=endpoint.hostname, userName=mail["username"],
                     authMethod=3, ews_url=url), dict(type="ews"),
                dict(username=mail["username"], auth_method=3, ews_url=url))

    if mail["provider"] == "ms_graph":
        # Microsoft's published IMAP and submission endpoints both use delegated OAuth.
        incoming = ("outlook.office365.com", 993, 3)
        outgoing = ("smtp.office365.com", 587, 2)
        imap_user = smtp_user = address
        imap_auth = smtp_auth = 10
    else:
        if not mail["imap_supported"] or not mail["smtp_supported"]:
            raise ValueError(tr("GNOME did not provide both incoming and outgoing mail settings."))
        incoming = _endpoint(mail["imap_host"], mail["imap_use_ssl"], mail["imap_use_tls"], "imap")
        outgoing = _endpoint(mail["smtp_host"], mail["smtp_use_ssl"], mail["smtp_use_tls"], "smtp")
        imap_user = mail["imap_user_name"] or address
        smtp_user = mail["smtp_user_name"] or address
        imap_auth = 10 if mail["provider"] == "google" else 3
        smtp_auth = (10 if mail["smtp_auth_xoauth2"] else 3) if mail["smtp_use_auth"] else 1
    return (dict(type="imap", hostname=incoming[0], port=incoming[1], socketType=incoming[2],
                 userName=imap_user, authMethod=imap_auth),
            dict(type="smtp", hostname=outgoing[0], port=outgoing[1], try_ssl=outgoing[2],
                 username=smtp_user, authMethod=smtp_auth), {})


def default_profile(app_dir):
    profiles = set()
    for root in (app_dir / "config/thunderbird", app_dir / ".thunderbird"):
        registry = root / "profiles.ini"
        if not registry.is_file():
            continue
        config = configparser.RawConfigParser()
        config.read(registry, encoding="utf-8")
        if not config.getboolean("General", "StartWithLastProfile", fallback=True):
            raise RuntimeError(tr("Select a default Thunderbird profile, close Thunderbird and retry."))
        defaults = [config[s]["Default"] for s in config.sections()
                    if s.startswith("Install") and config[s].get("Default")]
        if not defaults:
            defaults = [config[s]["Path"] for s in config.sections() if s.startswith("Profile")
                        and config[s].getboolean("Default", fallback=False)]
        for relative in defaults:
            profile = (root / relative).resolve()
            if profile.is_relative_to(app_dir.resolve()) and profile.is_dir():
                profiles.add(profile)
    if len(profiles) != 1:
        raise RuntimeError(tr("Welcome could not identify a single default Thunderbird profile."))
    return profiles.pop()


def provision_profile(profile, accounts):
    # Use Mozilla's Unix profile lock. Its own running process also holds this lock.
    with (profile / ".parentlock").open("a+b") as lock:
        try:
            fcntl.lockf(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise RuntimeError(tr("Close Thunderbird, then retry to finish mail setup.")) from exc
        prefs_file = profile / "prefs.js"
        original = prefs_file.read_text(encoding="utf-8") if prefs_file.exists() else ""
        prefs = {}
        for key, value in re.findall(r'^user_pref\("(mail\.[\w.\-]+)", (.+)\);$', original, re.M):
            # Thunderbird writes JSON-compatible scalars for these account settings.
            try:
                prefs[key] = json.loads(value)
            except ValueError:
                continue
        additions = {}

        def allocate(group, prefix):
            used = {key.split(".")[2] for key in prefs if key.startswith(f"mail.{group}.")}
            # Also reserve references whose target has no user-set preferences yet.
            for key, value in prefs.items():
                if isinstance(value, str) and key.rsplit(".", 1)[-1] in {
                    "accounts", "identities", "server", "smtpservers", "smtpServer",
                    "defaultaccount", "defaultserver", "localfoldersserver",
                }:
                    used.update(value.split(","))
            numbers = [int(key[len(prefix):]) for key in used
                       if key.startswith(prefix) and key[len(prefix):].isdigit()]
            if group == "account":
                numbers.append(prefs.get("mail.account.lastKey", 0))
            return f"{prefix}{max(numbers, default=0) + 1}"

        def put(prefix, values):
            for key, value in values.items():
                additions[prefix + key] = prefs[prefix + key] = value

        def listed(key):
            return [item for item in prefs.get(key, "").split(",") if item]

        for mail in accounts:
            email = mail["address"]
            active = listed("mail.accountmanager.accounts")
            identities = [identity for account in active for identity in listed(f"mail.account.{account}.identities")]
            if any(prefs.get(f"mail.identity.{i}.useremail", "").casefold() == email.casefold() for i in identities):
                continue
            incoming, outgoing, transport = server_settings(mail)
            account = allocate("account", "account")
            server = allocate("server", "server")
            identity = allocate("identity", "id")
            smtp = allocate("smtpserver", outgoing["type"])
            put(f"mail.server.{server}.", dict(incoming, name=email, login_at_startup=True, check_new_mail=True))
            put(f"mail.smtpserver.{smtp}.", outgoing)
            put(f"mail.outgoingserver.{smtp}.", transport)
            put(f"mail.identity.{identity}.", dict(fullName=mail["name"], useremail=email, smtpServer=smtp, valid=True))
            put(f"mail.account.{account}.", dict(server=server, identities=identity))
            put("mail.", {"account.lastKey": int(account.removeprefix("account")),
                          "accountmanager.accounts": ",".join([*active, account]),
                          "smtpservers": ",".join([*listed("mail.smtpservers"), smtp])})
            if not prefs.get("mail.accountmanager.defaultaccount"):
                put("mail.", {"accountmanager.defaultaccount": account})
            if not prefs.get("mail.smtp.defaultserver"):
                put("mail.", {"smtp.defaultserver": smtp})
        if not additions:
            return
        with tempfile.NamedTemporaryFile(dir=profile, mode="w", encoding="utf-8", delete=False) as output:
            temp = Path(output.name)
            try:
                output.write(original + "\n")
                for key, value in additions.items():
                    output.write(f"user_pref({json.dumps(key)}, {json.dumps(value, ensure_ascii=False)});\n")
                output.flush()
                os.fsync(output.fileno())
                os.replace(temp, prefs_file)
            finally:
                temp.unlink(missing_ok=True)


def configure_thunderbird(app_id, accounts):
    app_dir = Path.home() / ".var/app" / app_id
    if not any((app_dir / path / "profiles.ini").is_file() for path in ("config/thunderbird", ".thunderbird")):
        # Let Thunderbird create and select its own default profile for this installation.
        subprocess.run(["flatpak", "run", "--unshare=network", app_id, "--headless", "-offline", "-silent"],
                       check=True, timeout=60)
    provision_profile(default_profile(app_dir), accounts)
