# Contributing to PeakRDL-etana

We welcome bug reports, discussions, and pull requests. This project is a fork of
[PeakRDL-regblock](https://github.com/SystemRDL/PeakRDL-regblock) with a flattened (and
optionally struct-wrapped) SystemVerilog interface.

## Open an issue

Use the [Issue Tracker](https://github.com/daxzio/PeakRDL-etana/issues).

* One topic per issue.
* Search for existing issues before filing.
* For bugs, include PeakRDL-etana version, SystemRDL snippet, CPUIF choice, and how to reproduce.
* Feature requests should stay faithful to the [SystemRDL 2.0 specification](http://accellera.org/downloads/standards/systemrdl).

## Pull requests

1. Fork the repo and branch from `main`.
2. Keep each PR focused on a single change.
3. Run the test suite relevant to your change (see `tests/README.md` and `docs/testing.rst`).
4. Ensure `make lint` and `make mypy` pass locally when you change Python under `src/`.
5. Use clear commit messages.

Pull requests are accepted under the same [LGPL-3.0 License](https://choosealicense.com/licenses/lgpl-3.0/) as the project.
