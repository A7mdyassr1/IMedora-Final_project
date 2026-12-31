# Linux validation - status and runbook (Stage 8.1)

**Status (2026-11-19): NOT RUN. Blocked: no safe Linux environment is available on the development machine.**

Checked on Windows 11 Pro 10.0.26200:
- WSL: not installed (`wsl.exe --status`: "The Windows Subsystem for Linux is not installed"). Installing it needs
  administrator rights, a reboot and a distribution download: a system change, not an environment that already exists.
- Docker: not installed (no `docker` on PATH, no Docker Desktop).
- CI: the repository has no CI configuration (no `.github/workflows`, GitLab, Azure, Jenkins or CircleCI files). A
  hosted CI run would also need a push to the public repository, which is withheld pending licensing review, and
  would expose the corpus. No hosted CI service was introduced.

What therefore remains unverified on Linux:
1. `tests/test_model_artifacts.py` symlink rejection - skipped on Windows ("symlinks not permitted on this system").
2. The POSIX memory path (`resources._posix_rss`, `resource.getrusage`, KiB on Linux). Only SIMULATED coverage exists
   (`tests/test_resources_posix.py`, stand-in `resource` module); real `ru_maxrss` values are unmeasured.
3. Installing `requirements-eval.lock` with `--require-hashes` (manylinux wheels are hashed in the universal lock, but
   no Linux install was performed).
4. The opt-in real-model tests on Linux.

## Runbook (when a safe Linux x86-64 machine with CPython 3.13 is approved)

Use a private machine or VM; do not use a hosted service that receives the corpus. From a copy of the repository:

```bash
python3.13 -m venv ~/xling-eval
~/xling-eval/bin/python -m pip install --require-hashes --no-deps \
    -r ai/evaluation/xling/setup/requirements-eval.lock \
    --index-url https://pypi.org/simple --extra-index-url https://download.pytorch.org/whl/cpu
~/xling-eval/bin/python -m pip check
~/xling-eval/bin/python -m pytest ai/evaluation/xling/tests -p no:cacheprovider -q -rs
#   expect: the symlink test RUNS (not skipped); test_resources_posix passes
# real models: copy the verified cache (hub/ + manifests/) privately, then
IMEDORA_XLING_REAL_MODELS=1 IMEDORA_XLING_MODEL_CACHE=/path/to/imedora-model-cache \
    ~/xling-eval/bin/python -m pytest ai/evaluation/xling/tests -p no:cacheprovider -q -rs
```

`test_search_contract.py` imports the production RAG tools and is skipped in the evaluation venv (it needs
`pydantic_settings`, a production dependency); run it in the production environment instead. Record the results
(OS, Python, pass/skip counts, peak RSS reported by the POSIX path) in this file.
