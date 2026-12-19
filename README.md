# daily-projects

**One real-world problem, one working tool.**

New open-source projects every week. Each one solves a concrete problem for real people, ships with tests, and keeps improving through daily commits.

## Projects

| # | Project | Problem it solves | Stack | Started |
|---|---------|-------------------|-------|---------|
| 1 | [stock-reconcile](projects/stock-reconcile/) | Small shops can't tell what stock is really missing because the stock sheet and the POS export spell products differently; reconciles them safely (sizes are identity, nothing is guessed silently) | Python (stdlib), pytest | 2026-12-19 |

## How this repo works

- **Two new projects a week** (Monday and Thursday, Asia/Karachi time). Each lives in its own folder under `projects/<name>/`.
- **A real commit every day.** Each day, an active project gets at least one genuine, tested improvement: a feature, a fix, better tests or better docs. No empty or cosmetic padding commits.
- **Every project includes** a README (the problem, who it is for, how to run it), tests, and a `ROADMAP.md` that drives the daily work.
- **Conventions** for new projects are in [`templates/project-readme.md`](templates/project-readme.md).

Projects are built with AI assistance (Claude). Commits carry a `Co-Authored-By` trailer saying so.

## License

[MIT](LICENSE). Individual projects may add their own notes, but nothing here is copied from other people's code.
