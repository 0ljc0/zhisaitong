# ZhiSaiTong (智赛通)

A campus competition planning and material-checking Agent Skill with a local Python pipeline.

[简体中文](README.md) · [Usage (Chinese)](docs/USAGE.md) · [Testing](docs/TESTING.md)

**Version:** 1.1.3 public-release candidate. Author attribution and the MIT license text are finalized. Redistribution rights for source, frozen copies and assets, and applicable competition restrictions, remain unverified. Keep this candidate private until these checks are complete.

## Features

- Competition Planner: agent-assisted notice analysis, eligibility review and evidence-linked workbooks.
- Task Manager: dependency analysis, scheduling, float and risk calculations.
- Material Compliance: file matching, missing items, optional ffprobe video checks and rechecks.
- Separate real/simulation modes, conservative deadline validation, and non-overwriting output directories.

The Python pipeline consumes an existing workbook and planner manifest; it does not automatically parse arbitrary notices without an Agent host. The original QwenWork plugin metadata is included. Compatibility with other hosts is not yet verified.

## Quick start

Install Python 3.9+ and optionally FFmpeg/ffprobe, then run from the repository root:

```bash
python -m pip install -r requirements.txt
python scripts/check_public.py
python scripts/run_pipeline.py --workbook "samples/newnotice-robo/计划表-机器人挑战赛.xlsx" --planner-manifest samples/newnotice-robo/planner-manifest.json --project-id public-demo --isolation simulation --materials-dir samples/newnotice-robo/materials --out runs/public-demo --today 2026-12-08
```

Inspect `runs/public-demo/pipeline-output.md`, `mc-report.md` and `summary.json`. Use a new output directory every run. All included samples are synthetic or test assets. Older full regression scripts need excluded private fixtures; the public smoke tests are not a substitute for them.

## Safety and limitations

The program does not submit applications, pay fees or upload materials. File matches and measured video checks do not establish actual submission or overall compliance. Source authenticity, anonymity, signatures and content require human review. Do not publish personal records, secrets or unauthorized documents.

## Contributing and license

See [CONTRIBUTING.md](CONTRIBUTING.md), [SECURITY.md](SECURITY.md) and [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Author and maintainer: [0ljc0](https://github.com/0ljc0). Intended repository: [0ljc0/zhisaitong](https://github.com/0ljc0/zhisaitong) (creation not verified). No public email is provided. The selected [MIT license](LICENSE) text is complete, but public redistribution remains subject to rights clearance; third-party terms still apply. See [CITATION.cff](CITATION.cff) for citation and the [release checklist](docs/RELEASE_CHECKLIST.md) before publication. No affiliation with a university, competition organizer or Agent platform is implied.
