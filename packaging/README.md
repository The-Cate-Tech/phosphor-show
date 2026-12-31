# Packaging

One package (DECISIONS D20):

| package | for | built by |
|---|---|---|
| RPM | RHEL 10, Rocky 10, AlmaLinux 10 | `make rpm` |

Other formats come later; the RPM comes first (the suite's rule).

## Building on Rocky 10

    make deps
    make test
    make rpm

Files land in `dist/`. `make deps` is the only step that asks for your password. For a release,
the suite's `phosphor-release phosphor-show` runs the same steps from a clean clone and puts
the files on a draft release.

## How it works

1. `scripts/fetch-vendor.sh` downloads Python, Qt, the Python packages, the licence texts and the
   LibreOffice engine into `vendor/`, checking each against a SHA-256 kept in this repository.
   **This is the only step that uses the network.**
2. `scripts/build-bundle.sh` turns `vendor/` into one folder with a launcher, removes what the app
   never loads, writes the licence notices (and stops if one is missing), and runs the self-test.
3. The RPM puts that folder in `/usr/lib64/phosphor-show`.

`scripts/make-dist.sh` packs source and `vendor/` into the tarball the RPM is built from, which is
why the RPM builds with no network.

## Changing a version

- Python or Qt: `scripts/pins.sh`, and `packaging/bundle-requirements.txt` for the wheels.
- The engine: `scripts/fetch_engine.py`, the headers in `native/include/LibreOfficeKit`, and the
  `bundled(...)` lines in the spec.
- Show itself: `src/phosphor_show/__init__.py`, `pyproject.toml`, the spec, the metainfo
  file, the changelog and the README's install command. A test fails if they disagree.

After changing any of the first two, run `scripts/check-libs.sh BUNDLE` and compare its list with
the `Requires` in the spec.
