# Lern-Coach

**A local-first study coach for macOS that plans the day around school and trains for the Abitur.**

[![tests](https://github.com/wanya-polomarchuk/lern-coach/actions/workflows/tests.yml/badge.svg)](https://github.com/wanya-polomarchuk/lern-coach/actions/workflows/tests.yml)
![Python](https://img.shields.io/badge/Python-3.10+-3776AB?logo=python&logoColor=white)
![Dependencies](https://img.shields.io/badge/pip%20dependencies-none-success)
![License](https://img.shields.io/badge/license-MIT-green)

It reads the school timetable, finds free time, puts study blocks into its own calendar and keeps track of what
needs repeating. A language model explains and chats; **code does the planning and the grading**.

<table>
<tr>
<td width="50%" valign="top"><img src="docs/screenshots/today.png" alt="Today view with the next study block and the day plan"></td>
<td width="50%" valign="top"><img src="docs/screenshots/progress.png" alt="Progress view with skill levels and practice minutes"></td>
</tr>
<tr>
<td align="center">Today</td>
<td align="center">Progress</td>
</tr>
</table>

<sub>The interface is in German. Screenshots show demo data.</sub>

## Features

- **Planner:** study blocks after school based on the WebUntis timetable, homework and exam dates
- **Google Calendar:** reads all events, writes only into its own "Coach" calendar
- **Stochastics trainer:** twelve topics with generated exercises and spaced repetition (1, 2, 4, 9, 21 days)
- **Programming:** Python tasks checked by tests, optional AI feedback, LeetCode progress
- **AI chat:** a local model through Ollama, or the Claude Code CLI, which can record homework via tool calls
- **Mac app and web UI:** Swift wrapper around a small local server

## Design decisions

| Decision | Why |
|---|---|
| Exercises, solutions and grading live in code | Local models make mistakes, so they never grade |
| Standard library only | Nothing to install, nothing to break |
| Secrets in the macOS Keychain | No tokens in files or in the repository |
| Server bound to `127.0.0.1` with a random key | Not reachable from the network |
| Personal data in `data/`, ignored by git | The repository contains only the program |

## Quick start

Requires macOS and Python 3.10+.

```bash
git clone https://github.com/wanya-polomarchuk/lern-coach.git
cd lern-coach
./coach web                                # open the UI in the browser
python3 -m unittest discover -s tests -t .  # run the tests
```

Connecting the calendar, WebUntis and the model is described in the [German manual](docs/ANLEITUNG.md).
The WebUntis connection uses the unofficial interface of the Untis Mobile app and may change.

## License

[MIT](LICENSE)
