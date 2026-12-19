# Releasing the first-party packages

The stable set contains 25 libraries and the two Rhift backend bindings. Their manifests, public dependency pins, README examples and affected lockfiles advance together. Local helper projects and examples are checked with the release compiler and are not separate registry uploads.

## Automatic releases

The default branch is master. A package change triggers the release planner in the resolver job. It uses the latest committed version, its packages-v tag and the intervening commits. A conventional feat commit advances the minor version. Breaking changes marked with an exclamation point or a BREAKING CHANGE footer advance the major version, or the minor before 1.0. The default increment is a patch. A prepared version with release notes but no corresponding tag uses that version. Changes confined to repository infrastructure do not advance an existing tagged release.

The static and resolver jobs must both succeed. The resolver builds the pinned compiler, checks all locks offline, verifies target profiles and prepares a Git tree for deployment. The publish job reconstructs that exact tree, rejects conflicting public versions and verifies the candidate is current before sending the branch and tag together. GitHub's built-in workflow token avoids recursive pushes. Only the publication step receives the AGNI_REGISTRY_TOKEN Actions secret.

## Verification and recovery

Run the following from the repository root for a local preview of the release.

```sh
python -IB scripts/bump_packages.py --check --version 0.3.0 --agni /path/to/agni
python -IB scripts/publish_package.py all --dry-run --tag packages-v0.3.0
python -IB scripts/publish_package.py all --check-registry --tag packages-v0.3.0
```

Use the version of the selected tag. The first two commands are local. The last reads the registry to compare archive digests and lengths. No preview command uploads anything.

If a publish stops partway through, select the existing packages-v tag in the workflow dispatch form or rerun its failed publish job. Matching registry archives are skipped. A digest mismatch requires investigation and a new version. Never move the tag or replace a published archive.
