# Publishing lintel-evals to PyPI

lintel is published to PyPI as `lintel-evals`, because the name `lintel` is already taken. People install it with `pip install lintel-evals` and run it with `lintel`.

Publishing runs from GitHub with PyPI's **trusted publishing**: PyPI trusts this repo's publish workflow directly, so no passwords or API tokens live in the repo. You set this up once.

## One-time setup (about 15 minutes)

1. **Create accounts** on [PyPI](https://pypi.org/account/register/) and [TestPyPI](https://test.pypi.org/account/register/). They're separate sites with separate accounts. Turn on two-factor authentication for both; PyPI requires it to publish.
2. **Add a pending publisher on TestPyPI.** Go to *Your account → Publishing → Add a new pending publisher* and enter:
   - PyPI project name: `lintel-evals`
   - Owner: `jkelleman`
   - Repository name: `lintel`
   - Workflow name: `publish.yml`
   - Environment name: `testpypi`
3. **Do the same on PyPI,** with environment name `pypi`.
4. **Create the two environments on GitHub.** In the repo, go to *Settings → Environments → New environment* and create `testpypi` and `pypi`. For `pypi`, you can add yourself under *Required reviewers*, so every real release waits for your approval.

## Practice run on TestPyPI

1. On GitHub, open *Actions → publish → Run workflow* and run it on `main`.
2. When it finishes, check [test.pypi.org/project/lintel-evals](https://test.pypi.org/project/lintel-evals/).
3. Try installing it in a fresh folder:

   ```bash
   python -m venv .venv && source .venv/bin/activate
   pip install --index-url https://test.pypi.org/simple/ --extra-index-url https://pypi.org/simple/ lintel-evals
   lintel init && lintel run runs/candidate.jsonl --baseline runs/baseline.jsonl
   ```

TestPyPI rejects a version number it has already seen, so bump the version before a second practice run.

## Real release

1. Update `__version__` in `lintel/__init__.py` and `version` in `pyproject.toml` (for example, to `0.2.0`).
2. Commit, then tag and push:

   ```bash
   git tag v0.2.0
   git push origin v0.2.0
   ```

3. The workflow runs the tests, checks that the tag matches the version, builds the package and publishes it. If you added a required reviewer, approve the run on the Actions tab.
4. Check [pypi.org/project/lintel-evals](https://pypi.org/project/lintel-evals/).

## If something goes wrong

- **"Tag doesn't match version":** the tag and `lintel/__init__.py` disagree. Fix the version, delete the tag (`git tag -d v0.2.0 && git push origin :v0.2.0`), and tag again.
- **"Invalid or non-existent authentication":** the publisher settings on PyPI don't exactly match the repo, workflow file name or environment name. Check all four fields.
- **A version is already on PyPI:** PyPI never lets you reuse a version number, even after deleting it. Bump to the next version.
