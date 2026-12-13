"""Keep installed InfinityOS rebuilds on the signed distribution channel."""
import tempfile


def exclusions():
    """Return repository exclusions without fetching any available metadata.

    repoquery --upgrades compares versions even when DNF's vendor policy
    forbids that upgrade. Limit only the installed name.arch pairs, so Fedora
    variants, unrelated extensions and parallel multilib installs still work.
    """
    try:
        import libdnf5
    except ImportError:
        # Legacy systems without the bindings still have DNF vendor protection.
        return {}
    with tempfile.TemporaryDirectory(prefix='infinityos-rpm-policy-') as state:
        base = libdnf5.base.Base()
        base.load_config()
        base.get_config().system_state_dir = state
        base.setup()
        return system_exclusions(base, libdnf5)


def system_exclusions(base, libdnf5):
    sack = base.get_repo_sack()
    sack.create_repos_from_system_configuration()
    sack.load_repos(libdnf5.repo.Repo.Type_SYSTEM)
    installed = libdnf5.rpm.PackageQuery(base)
    installed.filter_installed()
    installed.filter_vendor(['InfinityOS'])
    repos = libdnf5.repo.RepoQuery(base)
    repos.filter_enabled(True)
    specs = sorted({f'{pkg.get_name()}.{pkg.get_arch()}' for pkg in installed})
    if not specs:
        return {}
    return {repo.get_id(): specs for repo in repos
            if repo.get_id() not in ('infinityos', 'infinityos-next', 'infinityos-beta', '@System')}


def options(policy):
    return [f'--setopt={repo}.excludepkgs={",".join(specs)}'
            for repo, specs in policy.items()]
