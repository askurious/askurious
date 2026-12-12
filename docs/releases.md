# Releases

## Version numbers

- **The platform** (this repository) is released by calendar: `YYYY.MM.N`, for example `2026.10.0`. `YYYY.MM` is
  the month of the release, `N` counts the releases of that month from 0 (`2026.10.0`, `2026.10.1`, then
  `2026.11.0`). The git tag is the version itself, without a `v`. The platform has no version number in the code:
  the tag names a commit, and the server knows its commit (`app/deployed_at.txt`).
- **The diary app and add-on modules** keep semantic versions (`MAJOR.MINOR.PATCH`) in their own repositories: they
  have interfaces that others build against. A platform release names the versions it was tested with when they
  changed.

## When to tag

Only a commit that

1. is on `main`,
2. ran green with the whole test suite (`pytest tests --full` on that tree; `python tools/green_run.py` says so on
   the machine that ran it), and
3. runs on the RWTH server: the second line of `~/askurious/app/deployed_at.txt` is the commit. A `skipped=`
   line there means the deploy did not run the tests itself; then point 2 has to be shown on its own.

```bash
ssh queryous-rwth 'cat ~/askurious/app/deployed_at.txt'
```

Releases are not on a schedule: tag when a deployed state is worth citing (a paper, a course, a larger change).

## Release notes

The GitHub release carries the notes; they come from `log.md`, the entries since the previous tag, in short:

- **Changes** for researchers and participants, a few lines per area, no internal names.
- **Database:** the migration level (the newest revision in `migrations/versions/`, for example `0099`) and whether
  the release brings migrations. An installation updates with `deploy/docker/deploy-docker.sh`, which runs them.
- **Terms of use:** the `Version:` line of `licence.md`. If it changed since the previous release, researchers
  accept the terms again at their next sign-in.
- **Diary app and modules:** their versions, when they changed.

## Steps

```bash
git fetch origin main --tags
git log --oneline 2026.12.0..<commit>     # what came since the previous release
gh release create 2026.12.1 --target <commit> --title "Askurious 2026.11.0" --notes-file notes.md --draft
```

Before publishing, the release gets its signed manifest and source package (`tools/release_manifest.py`): servers
take updates from Administration > Server only from these three assets (`deploy/docker/update_service.py`).

```bash
git fetch origin --tags
python tools/release_manifest.py 2026.12.1 --commit <commit> --key ~/.ssh/askurious-release --out dist
gh release upload 2026.12.1 dist/askurious-2026.12.1.tar.gz dist/askurious-2026.12.1.manifest.json   dist/askurious-2026.12.1.manifest.json.sig
```

The manifest names the commit, the sha256 of the package (`git archive` of the commit with the files of
deploy-docker.sh's archive), the newest migration and each migration since the previous release (rolling or not), the
previous release, the interface of add-on modules, the tested PostgreSQL majors, the version of the terms of use,
whether the transcription image changed and the address of the notes. `ssh-keygen -Y sign -n askurious-release` signs it
with the release key, which stays with the people who publish releases (never on a server, never in this repository).
A server trusts the public half of that key in `~/askurious-env/release-signers`, one line:

```
askurious-release namespaces="askurious-release" ssh-ed25519 AAAA...
```

Without that file a server lists releases but offers none. A release published without the three assets is listed
there as "not signed" and is never offered.

Check the draft on GitHub, then publish it there; publishing creates the tag. Zenodo archives every published release and gives it a DOI of its own within minutes;
the DOI for all versions (10.5281/zenodo.23612928) stays the same. `CITATION.cff` names no version of its own;
after publishing, a small pull request adds the new DOI there, in the README's example and in the table below.

## Releases

| Version | Published | Commit | Migration | DOI |
|---|---|---|---|---|
| [2026.12.0](https://github.com/askurious/askurious/releases/tag/2026.12.0) | 2026-12-01 | a7295ce | 0132 | [10.5281/zenodo.24719934](https://doi.org/10.5281/zenodo.24719934) |
| [2026.10.0](https://github.com/askurious/askurious/releases/tag/2026.10.0) | 2026-10-24 | de677a7 | 0099 | [10.5281/zenodo.23612929](https://doi.org/10.5281/zenodo.23612929) |
