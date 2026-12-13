# ZIP Size Budget

Set a byte budget for a release ZIP. The JSON report includes the archive size, total uncompressed size from the ZIP directory, and the ten largest members. An optional baseline adds size deltas for release-to-release checks.

Requires Python 3.11 or newer. There are no runtime dependencies.

```sh
python -m zipfile -c demo.zip README.md zip_size_budget.py
python zip_size_budget.py demo.zip --max-archive-bytes 16384
python zip_size_budget.py candidate.zip --baseline previous.zip --max-archive-growth 20480 --max-uncompressed-bytes 1048576
python zip_size_budget.py candidate.zip --baseline previous.zip --max-uncompressed-growth 20480
```

`--max-uncompressed-growth BYTES` requires `--baseline` and limits the increase in total uncompressed bytes from that ZIP to the candidate.

The tool reads ZIP metadata without extracting or decompressing files. It checks the release size budget. Payload integrity can be checked separately with `python -m zipfile -t` for archives you trust. Limits are expressed in bytes and are inclusive. With no limits, the command reports sizes.

Exit codes are **0** when all supplied limits pass, **1** for a budget violation, and **2** for an invalid archive or command. Run `python -m unittest discover -v` to test changes. See [CONTRIBUTING.md](CONTRIBUTING.md) for bug reports and pull requests.
