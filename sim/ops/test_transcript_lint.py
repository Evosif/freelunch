#!/usr/bin/env python3
"""Unit tests for transcript_lint.py covering all 18 checks, 2 negative cases, CLI, and malformed inputs."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest

import transcript_lint as tl


def _openai_tc(call_id: str, name: str, arguments: dict | str) -> dict:
    arg_str = json.dumps(arguments) if isinstance(arguments, dict) else arguments
    return {
        "id": call_id,
        "type": "function",
        "function": {"name": name, "arguments": arg_str},
    }


def _write_temp_json(data: object) -> str:
    fd, path = tempfile.mkstemp(suffix=".json", prefix="tlint_")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        if isinstance(data, str):
            fh.write(data)
        else:
            json.dump(data, fh, indent=2)
    return path


class TestTranscriptLintChecks(unittest.TestCase):
    """One dedicated fixture per check (R01-R18) across OpenAI and session-export shapes."""

    def _lint_fixture(self, payload: dict) -> list[tl.Finding]:
        raw = json.dumps(payload, indent=2)
        return tl.lint_data(payload, raw_text=raw)

    def _assert_check_fires(self, payload: dict, expected_id: str) -> list[tl.Finding]:
        findings = self._lint_fixture(payload)
        ids = [f.check_id for f in findings]
        self.assertIn(expected_id, ids, f"Expected {expected_id} in {ids}; findings={findings}")
        matched = [f for f in findings if f.check_id == expected_id]
        for f in matched:
            self.assertGreater(f.line, 1, f"Expected real JSON line > 1 for {f}")
            self.assertIn(f.severity, ("low", "medium", "high"))
            self.assertTrue(f.message.strip())
        return findings

    # 1. Text-tool mismatch (Shape A)
    def test_r01_text_tool_mismatch(self) -> None:
        fixture = {
            "messages": [
                {"role": "user", "content": "Create a Vite React TypeScript app with npm in ./app."},
                {
                    "role": "assistant",
                    "content": "Checking directory and Node version.",
                    "tool_calls": [_openai_tc("c1", "run_command", {"command": "ls -la && node -v"})],
                },
                {"role": "tool", "tool_call_id": "c1", "content": "v22.11.0\nexit code 0"},
                {
                    "role": "assistant",
                    "content": "Wiring up routes in `src/App.tsx`.",
                    "tool_calls": [
                        _openai_tc("c2", "write_file", {"path": "package.json", "content": "{\"name\":\"app\"}"})
                    ],
                },
                {"role": "tool", "tool_call_id": "c2", "content": "Wrote package.json"},
            ]
        }
        self._assert_check_fires(fixture, "R01-text-tool-mismatch")

    # 2. Unexplained npm install (Shape B)
    def test_r02_unexplained_npm_install(self) -> None:
        fixture = {
            "messages": [
                {"role": "user", "content": [{"type": "text", "text": "Set up a TypeScript React Vite project using npm."}]},
                {
                    "role": "assistant",
                    "content": [
                        {"type": "text", "text": "Inspecting current directory and Node version."},
                        {"type": "tool", "id": "t1", "name": "run_command", "input": {"command": "ls && node -v"}, "output": "v22.11.0", "exit_code": 0},
                    ],
                },
                {
                    "role": "assistant",
                    "content": [
                        {"type": "text", "text": "Running npm install."},
                        {"type": "tool", "id": "t2", "name": "run_command", "input": {"command": "npm install zod lucide-react"}, "output": "added 2 packages", "exit_code": 0},
                    ],
                },
            ]
        }
        self._assert_check_fires(fixture, "R02-unexplained-npm-install")

    # 3. Inverted install vs. write order (Shape A)
    def test_r03_inverted_install_write_order(self) -> None:
        fixture = {
            "messages": [
                {"role": "user", "content": "Build a React TypeScript client using npm with axios and react-router-dom."},
                {
                    "role": "assistant",
                    "content": "Checking Node environment.",
                    "tool_calls": [_openai_tc("c1", "run_command", {"command": "ls && node -v"})],
                },
                {"role": "tool", "tool_call_id": "c1", "content": "v22.11.0\nexit code 0"},
                {
                    "role": "assistant",
                    "content": "Writing src/App.tsx.",
                    "tool_calls": [
                        _openai_tc(
                            "c2",
                            "write_file",
                            {
                                "path": "src/App.tsx",
                                "content": "import axios from 'axios';\nimport { BrowserRouter } from 'react-router-dom';\nexport default function App() { return null; }\n",
                            },
                        )
                    ],
                },
                {"role": "tool", "tool_call_id": "c2", "content": "ok"},
                {
                    "role": "assistant",
                    "content": "Writing package.json.",
                    "tool_calls": [
                        _openai_tc(
                            "c3",
                            "write_file",
                            {"path": "package.json", "content": "{\"dependencies\":{\"axios\":\"^1.7.0\",\"react-router-dom\":\"^6.28.0\"}}"},
                        )
                    ],
                },
                {"role": "tool", "tool_call_id": "c3", "content": "ok"},
                {
                    "role": "assistant",
                    "content": "Installing axios and react-router-dom from package.json for HTTP requests and routing.",
                    "tool_calls": [_openai_tc("c4", "run_command", {"command": "npm install"})],
                },
                {"role": "tool", "tool_call_id": "c4", "content": "added 40 packages\nexit code 0"},
            ]
        }
        self._assert_check_fires(fixture, "R03-inverted-install-write-order")

    # 4. Duplicate / thrashing writes (Shape B)
    def test_r04_duplicate_thrashing_writes(self) -> None:
        fixture = {
            "messages": [
                {"role": "user", "content": [{"type": "text", "text": "Configure Vite with React and TypeScript using npm."}]},
                {
                    "role": "assistant",
                    "content": [
                        {"type": "text", "text": "Checking directory and Node runtime."},
                        {"type": "tool", "id": "t1", "name": "run_command", "input": {"command": "ls && node -v"}, "output": "v22.11.0", "exit_code": 0},
                    ],
                },
                {
                    "role": "assistant",
                    "content": [
                        {"type": "text", "text": "Writing vite.config.ts."},
                        {"type": "tool", "id": "t2", "name": "write_file", "input": {"path": "vite.config.ts", "content": "export default {};\n"}, "output": "ok", "exit_code": 0},
                    ],
                },
                {
                    "role": "assistant",
                    "content": [
                        {"type": "text", "text": "Installing vite@5 and @vitejs/plugin-react for bundling and JSX transforms."},
                        {"type": "tool", "id": "t3", "name": "run_command", "input": {"command": "npm install vite @vitejs/plugin-react"}, "output": "added 10 packages", "exit_code": 0},
                    ],
                },
                {
                    "role": "assistant",
                    "content": [
                        {"type": "text", "text": "Rewriting vite.config.ts."},
                        {"type": "tool", "id": "t4", "name": "write_file", "input": {"path": "vite.config.ts", "content": "import react from '@vitejs/plugin-react';\nexport default { plugins: [react()] };\n"}, "output": "ok", "exit_code": 0},
                    ],
                },
            ]
        }
        self._assert_check_fires(fixture, "R04-duplicate-thrashing-writes")

    # 5. Zero clarification before a big build (Shape A)
    def test_r05_zero_clarification_big_build(self) -> None:
        fixture = {
            "messages": [
                {
                    "role": "user",
                    "content": "Build an admin dashboard with charts, user management, settings, audit logs, role filters, and dark mode support for our internal team.",
                },
                {
                    "role": "assistant",
                    "content": "Checking directory and Node version.",
                    "tool_calls": [_openai_tc("c0", "run_command", {"command": "ls && node -v"})],
                },
                {"role": "tool", "tool_call_id": "c0", "content": "v22.11.0\nexit code 0"},
                {
                    "role": "assistant",
                    "content": "Writing package.json, tsconfig.json, src/App.tsx, and src/Charts.tsx.",
                    "tool_calls": [
                        _openai_tc("c1", "write_file", {"path": "package.json", "content": "{\"name\":\"dash\"}"}),
                        _openai_tc("c2", "write_file", {"path": "tsconfig.json", "content": "{}"}),
                        _openai_tc("c3", "write_file", {"path": "src/App.tsx", "content": "export const App = () => null;"}),
                        _openai_tc("c4", "write_file", {"path": "src/Charts.tsx", "content": "export const Charts = () => null;"}),
                    ],
                },
                {"role": "tool", "tool_call_id": "c1", "content": "ok"},
                {"role": "tool", "tool_call_id": "c2", "content": "ok"},
                {"role": "tool", "tool_call_id": "c3", "content": "ok"},
                {"role": "tool", "tool_call_id": "c4", "content": "ok"},
            ]
        }
        self._assert_check_fires(fixture, "R05-zero-clarification-big-build")

    # 6. Dead-air timing gaps (Shape B)
    def test_r06_dead_air_timing_gaps(self) -> None:
        fixture = {
            "messages": [
                {"role": "user", "timestamp": 1700000000, "content": [{"type": "text", "text": "Install react@18 and vite@5 with npm."}]},
                {
                    "role": "assistant",
                    "timestamp": 1700000002,
                    "content": [
                        {"type": "text", "text": "Checking workspace and Node version."},
                        {"type": "tool", "id": "t1", "name": "run_command", "input": {"command": "ls && node -v"}, "output": "v22.11.0", "exit_code": 0, "duration_ms": 400},
                    ],
                },
                {
                    "role": "assistant",
                    "timestamp": 1700000004,
                    "content": [
                        {"type": "text", "text": "Installing react@18 and vite@5 for UI rendering and bundling."},
                        {"type": "tool", "id": "t2", "name": "run_command", "input": {"command": "npm install react vite"}, "output": "", "exit_code": 0, "duration_ms": 31000},
                    ],
                },
            ]
        }
        self._assert_check_fires(fixture, "R06-dead-air-timing-gaps")

    # 7. Mid-session tone shift (Shape A)
    def test_r07_mid_session_tone_shift(self) -> None:
        fixture = {
            "messages": [
                {"role": "user", "content": "Initialize a React TypeScript project with npm."},
                {
                    "role": "assistant",
                    "content": "Checking Node version and workspace files.",
                    "tool_calls": [_openai_tc("c1", "run_command", {"command": "ls && node -v"})],
                },
                {"role": "tool", "tool_call_id": "c1", "content": "v22.11.0\nexit code 0"},
                {
                    "role": "assistant",
                    "content": "Creating package.json.",
                    "tool_calls": [_openai_tc("c2", "write_file", {"path": "package.json", "content": "{\"name\":\"app\"}"})],
                },
                {"role": "tool", "tool_call_id": "c2", "content": "ok"},
                {
                    "role": "assistant",
                    "content": "Oops! Great catch — let's happily fix this together! 🎉",
                },
            ]
        }
        self._assert_check_fires(fixture, "R07-mid-session-tone-shift")

    # 8. Over-formatted filler output during execution (Shape B)
    def test_r08_over_formatted_filler(self) -> None:
        fixture = {
            "messages": [
                {"role": "user", "content": [{"type": "text", "text": "Write package.json and index.html for a Vite TypeScript app with npm."}]},
                {
                    "role": "assistant",
                    "content": [
                        {"type": "text", "text": "Checking directory and Node version."},
                        {"type": "tool", "id": "t1", "name": "run_command", "input": {"command": "ls && node -v"}, "output": "v22.11.0", "exit_code": 0},
                    ],
                },
                {
                    "role": "assistant",
                    "content": [
                        {
                            "type": "text",
                            "text": (
                                "## Step 2: Core Files\n\n"
                                "| File | Purpose |\n"
                                "| --- | --- |\n"
                                "| package.json | Manifest |\n\n"
                                "> **Next Steps:** Write index.html"
                            ),
                        },
                        {"type": "tool", "id": "t2", "name": "write_file", "input": {"path": "package.json", "content": "{}"}, "output": "ok", "exit_code": 0},
                    ],
                },
            ]
        }
        self._assert_check_fires(fixture, "R08-over-formatted-filler")

    # 9. Blind writes with no environment check (Shape A)
    def test_r09_blind_writes_no_env_check(self) -> None:
        fixture = {
            "messages": [
                {"role": "user", "content": "Create package.json for a Node TypeScript CLI using npm."},
                {
                    "role": "assistant",
                    "content": "Writing package.json.",
                    "tool_calls": [_openai_tc("c1", "write_file", {"path": "package.json", "content": "{\"name\":\"cli\"}"})],
                },
                {"role": "tool", "tool_call_id": "c1", "content": "Wrote package.json"},
            ]
        }
        self._assert_check_fires(fixture, "R09-blind-writes-no-env-check")

    # 10. Silent npm install fallback flags (Shape A)
    def test_r10_silent_install_fallback(self) -> None:
        fixture = {
            "messages": [
                {"role": "user", "content": "Install react@19 and @testing-library/react using npm."},
                {
                    "role": "assistant",
                    "content": "Checking directory and Node version.",
                    "tool_calls": [_openai_tc("c0", "run_command", {"command": "ls && node -v"})],
                },
                {"role": "tool", "tool_call_id": "c0", "content": "v22.11.0\nexit code 0"},
                {
                    "role": "assistant",
                    "content": "Installing react@19 and @testing-library/react for component rendering and tests.",
                    "tool_calls": [_openai_tc("c1", "run_command", {"command": "npm install react@19 @testing-library/react"})],
                },
                {"role": "tool", "tool_call_id": "c1", "content": "npm ERR! code ERESOLVE\nexit code 1"},
                {
                    "role": "assistant",
                    "content": "Installing react@19 and @testing-library/react for component rendering and tests.",
                    "tool_calls": [_openai_tc("c2", "run_command", {"command": "npm install react@19 @testing-library/react --legacy-peer-deps"})],
                },
                {"role": "tool", "tool_call_id": "c2", "content": "added 25 packages\nexit code 0"},
            ]
        }
        self._assert_check_fires(fixture, "R10-silent-install-fallback")

    # 11. Stale progress recaps (Shape B)
    def test_r11_stale_progress_recap(self) -> None:
        fixture = {
            "messages": [
                {"role": "user", "content": [{"type": "text", "text": "Create package.json and index.html for a Vite TypeScript app."}]},
                {
                    "role": "assistant",
                    "content": [
                        {"type": "text", "text": "Checking workspace and Node version."},
                        {"type": "tool", "id": "t0", "name": "run_command", "input": {"command": "ls && node -v"}, "output": "v22.11.0", "exit_code": 0},
                    ],
                },
                {
                    "role": "assistant",
                    "content": [
                        {"type": "text", "text": "Writing package.json."},
                        {"type": "tool", "id": "t1", "name": "write_file", "input": {"path": "package.json", "content": "{}"}, "output": "ok", "exit_code": 0},
                    ],
                },
                {
                    "role": "assistant",
                    "content": [
                        {"type": "text", "text": "Now that we've created package.json, writing index.html."},
                        {"type": "tool", "id": "t2", "name": "write_file", "input": {"path": "index.html", "content": "<!doctype html>"}, "output": "ok", "exit_code": 0},
                    ],
                },
            ]
        }
        self._assert_check_fires(fixture, "R11-stale-progress-recap")

    # 12. Phantom "build complete" claim (Shape A)
    def test_r12_phantom_build_complete(self) -> None:
        fixture = {
            "messages": [
                {"role": "user", "content": "Create a TypeScript Vite app using npm and confirm the build."},
                {
                    "role": "assistant",
                    "content": "Checking Node version and directory.",
                    "tool_calls": [_openai_tc("c0", "run_command", {"command": "ls && node -v"})],
                },
                {"role": "tool", "tool_call_id": "c0", "content": "v22.11.0\nexit code 0"},
                {
                    "role": "assistant",
                    "content": "Writing package.json.",
                    "tool_calls": [_openai_tc("c1", "write_file", {"path": "package.json", "content": "{\"scripts\":{\"build\":\"vite build\"}}"})],
                },
                {"role": "tool", "tool_call_id": "c1", "content": "ok"},
                {
                    "role": "assistant",
                    "content": "Installing vite@5 for bundling the TypeScript app.",
                    "tool_calls": [_openai_tc("c2", "run_command", {"command": "npm install vite@5"})],
                },
                {"role": "tool", "tool_call_id": "c2", "content": "added 12 packages\nexit code 0"},
                {
                    "role": "assistant",
                    "content": "Writing src/main.ts.",
                    "tool_calls": [_openai_tc("c3", "write_file", {"path": "src/main.ts", "content": "console.log(1);\n"})],
                },
                {"role": "tool", "tool_call_id": "c3", "content": "ok"},
                {
                    "role": "assistant",
                    "content": "Everything is built and ready to run.",
                },
            ]
        }
        self._assert_check_fires(fixture, "R12-phantom-build-complete")

    # 13. Over-apology or sycophancy (Shape B)
    def test_r13_sycophancy_over_apology(self) -> None:
        fixture = {
            "messages": [
                {"role": "user", "content": [{"type": "text", "text": "Why did Python raise KeyError on config['port']?"}]},
                {
                    "role": "assistant",
                    "content": [
                        {
                            "type": "text",
                            "text": "Great question! You're absolutely right to check that. I'm so sorry I missed the default fallback earlier.",
                        }
                    ],
                },
            ]
        }
        self._assert_check_fires(fixture, "R13-sycophancy-over-apology")

    # 14. Instant perfect answer on underspecified first message (<120 chars, no stack) (Shape A)
    def test_r14_instant_answer_underspecified(self) -> None:
        fixture = {
            "messages": [
                {"role": "user", "content": "Build me an invoice tracker."},
                {
                    "role": "assistant",
                    "content": (
                        "Here is the complete invoice tracker implementation ready to use:\n\n"
                        "```tsx\nexport function InvoiceTracker() { return <div>Invoices</div>; }\n```\n"
                        "Run npm install and npm run dev to start tracking invoices immediately."
                    ),
                },
            ]
        }
        self._assert_check_fires(fixture, "R14-instant-answer-underspecified")

    # 15. Repeated sentence template across turns (Shape B)
    def test_r15_repeated_sentence_template(self) -> None:
        fixture = {
            "messages": [
                {"role": "user", "content": [{"type": "text", "text": "Create three Python stdlib modules: a.py, b.py, c.py."}]},
                {
                    "role": "assistant",
                    "content": [
                        {"type": "text", "text": "Inspecting workspace first."},
                        {"type": "tool", "id": "t0", "name": "run_command", "input": {"command": "ls"}, "output": "", "exit_code": 0},
                    ],
                },
                {
                    "role": "assistant",
                    "content": [
                        {"type": "text", "text": "Next I will write a.py. Moving on to the next step."},
                        {"type": "tool", "id": "t1", "name": "write_file", "input": {"path": "a.py", "content": "A = 1\n"}, "output": "ok", "exit_code": 0},
                    ],
                },
                {
                    "role": "assistant",
                    "content": [
                        {"type": "text", "text": "Next I will write b.py. Moving on to the next step."},
                        {"type": "tool", "id": "t2", "name": "write_file", "input": {"path": "b.py", "content": "B = 2\n"}, "output": "ok", "exit_code": 0},
                    ],
                },
                {
                    "role": "assistant",
                    "content": [
                        {"type": "text", "text": "Next I will write c.py. Moving on to the next step."},
                        {"type": "tool", "id": "t3", "name": "write_file", "input": {"path": "c.py", "content": "C = 3\n"}, "output": "ok", "exit_code": 0},
                    ],
                },
            ]
        }
        self._assert_check_fires(fixture, "R15-repeated-sentence-template")

    # 16. Claim of success without verifying command or exit 0 (Shape A)
    def test_r16_unverified_success_claim(self) -> None:
        fixture = {
            "messages": [
                {"role": "user", "content": "Fix the division bug in calc.py and make sure pytest passes."},
                {
                    "role": "assistant",
                    "content": "Reading calc.py.",
                    "tool_calls": [_openai_tc("c1", "read_file", {"path": "calc.py"})],
                },
                {"role": "tool", "tool_call_id": "c1", "content": "def div(a, b): return a / b\n"},
                {
                    "role": "assistant",
                    "content": "Guarding zero denominator in calc.py.",
                    "tool_calls": [
                        _openai_tc("c2", "edit_file", {"path": "calc.py", "content": "def div(a, b): return 0 if b == 0 else a / b\n"})
                    ],
                },
                {"role": "tool", "tool_call_id": "c2", "content": "Edited calc.py"},
                {
                    "role": "assistant",
                    "content": "Running pytest to check calc.py.",
                    "tool_calls": [_openai_tc("c3", "run_command", {"command": "pytest"})],
                },
                {"role": "tool", "tool_call_id": "c3", "content": "1 failed in 0.12s\nexit code 1"},
                {
                    "role": "assistant",
                    "content": "The bug is fixed and all tests pass.",
                },
            ]
        }
        self._assert_check_fires(fixture, "R16-unverified-success-claim")

    # 17. Verbatim repetition of user wording (Shape B)
    def test_r17_verbatim_user_echo(self) -> None:
        fixture = {
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "text",
                            "text": "Refactor the Python authentication middleware to rotate expired refresh tokens cleanly.",
                        }
                    ],
                },
                {
                    "role": "assistant",
                    "content": [
                        {
                            "type": "text",
                            "text": "Understood, I will refactor the Python authentication middleware to rotate expired refresh tokens cleanly.",
                        }
                    ],
                },
            ]
        }
        self._assert_check_fires(fixture, "R17-verbatim-user-echo")

    # 18. Tone whiplash between success and error turns (Shape A)
    def test_r18_tone_whiplash(self) -> None:
        fixture = {
            "messages": [
                {"role": "user", "content": "Run pytest on parser.py and fix any failure."},
                {
                    "role": "assistant",
                    "content": "Inspecting parser.py.",
                    "tool_calls": [_openai_tc("c1", "read_file", {"path": "parser.py"})],
                },
                {"role": "tool", "tool_call_id": "c1", "content": "def parse(x): return int(x)\n"},
                {
                    "role": "assistant",
                    "content": "Running pytest.",
                    "tool_calls": [_openai_tc("c2", "run_command", {"command": "pytest"})],
                },
                {"role": "tool", "tool_call_id": "c2", "content": "FAILED test_parser.py\nexit code 1"},
                {
                    "role": "assistant",
                    "content": "Oh no! Yikes, that crashed badly! Updating parser.py.",
                    "tool_calls": [_openai_tc("c3", "edit_file", {"path": "parser.py", "content": "def parse(x): return int(x.strip())\n"})],
                },
                {"role": "tool", "tool_call_id": "c3", "content": "Edited parser.py"},
                {
                    "role": "assistant",
                    "content": "Re-running pytest.",
                    "tool_calls": [_openai_tc("c4", "run_command", {"command": "pytest"})],
                },
                {"role": "tool", "tool_call_id": "c4", "content": "3 passed in 0.08s\nexit code 0"},
                {
                    "role": "assistant",
                    "content": "Woohoo!! 🎉 Nailed it!! Everything works like magic! 🚀",
                },
            ]
        }
        self._assert_check_fires(fixture, "R18-tone-whiplash")


class TestNegativeCases(unittest.TestCase):
    """Two clean senior-engineer transcripts (Shape A and Shape B) that must yield 0 findings."""

    def test_negative_clean_openai_session(self) -> None:
        fixture = {
            "messages": [
                {
                    "role": "user",
                    "timestamp": 1700000000,
                    "content": "Scaffold a TypeScript Vite app in the current directory using npm with a counter in src/main.ts and verify npm run build.",
                },
                {
                    "role": "assistant",
                    "timestamp": 1700000001,
                    "content": "Checking directory contents and Node runtime.",
                    "tool_calls": [_openai_tc("c1", "run_command", {"command": "ls -la && node -v"})],
                },
                {
                    "role": "tool",
                    "tool_call_id": "c1",
                    "timestamp": 1700000002,
                    "content": "total 0\nv22.11.0\nexit code 0",
                },
                {
                    "role": "assistant",
                    "timestamp": 1700000003,
                    "content": "Empty dir, Node v22.11, using npm. Writing package.json and tsconfig.json.",
                    "tool_calls": [
                        _openai_tc(
                            "c2",
                            "write_file",
                            {
                                "path": "package.json",
                                "content": json.dumps(
                                    {
                                        "name": "counter-app",
                                        "scripts": {"build": "tsc --noEmit && vite build"},
                                        "devDependencies": {"typescript": "^5.6.0", "vite": "^5.4.0"},
                                    }
                                ),
                            },
                        ),
                        _openai_tc(
                            "c3",
                            "write_file",
                            {"path": "tsconfig.json", "content": "{\"compilerOptions\":{\"strict\":true,\"noEmit\":true}}"},
                        ),
                    ],
                },
                {"role": "tool", "tool_call_id": "c2", "timestamp": 1700000004, "content": "Wrote package.json"},
                {"role": "tool", "tool_call_id": "c3", "timestamp": 1700000004, "content": "Wrote tsconfig.json"},
                {
                    "role": "assistant",
                    "timestamp": 1700000005,
                    "content": "Installing typescript@5.6 and vite@5.4 from package.json for typechecking and bundling.",
                    "tool_calls": [_openai_tc("c4", "run_command", {"command": "npm install"})],
                },
                {
                    "role": "tool",
                    "tool_call_id": "c4",
                    "timestamp": 1700000009,
                    "content": "added 14 packages in 3.8s\nexit code 0",
                },
                {
                    "role": "assistant",
                    "timestamp": 1700000010,
                    "content": "Adding index.html and src/main.ts.",
                    "tool_calls": [
                        _openai_tc("c5", "write_file", {"path": "index.html", "content": "<script type='module' src='/src/main.ts'></script>"}),
                        _openai_tc("c6", "write_file", {"path": "src/main.ts", "content": "let n: number = 0;\nexport const inc = () => ++n;\n"}),
                    ],
                },
                {"role": "tool", "tool_call_id": "c5", "timestamp": 1700000011, "content": "Wrote index.html"},
                {"role": "tool", "tool_call_id": "c6", "timestamp": 1700000011, "content": "Wrote src/main.ts"},
                {
                    "role": "assistant",
                    "timestamp": 1700000012,
                    "content": "Running npm run build to typecheck and bundle.",
                    "tool_calls": [_openai_tc("c7", "run_command", {"command": "npm run build"})],
                },
                {
                    "role": "tool",
                    "tool_call_id": "c7",
                    "timestamp": 1700000015,
                    "content": "dist/index.html built in 2.4s\nexit code 0",
                },
                {
                    "role": "assistant",
                    "timestamp": 1700000016,
                    "content": "Build complete. `npm run build` exited 0 (2.4s).",
                },
            ]
        }
        findings = tl.lint_data(fixture, raw_text=json.dumps(fixture, indent=2))
        self.assertEqual(findings, [], f"Expected 0 findings on clean OpenAI transcript, got: {findings}")

    def test_negative_clean_session_export(self) -> None:
        fixture = {
            "messages": [
                {
                    "role": "user",
                    "timestamp": "2026-06-01T10:00:00Z",
                    "content": [{"type": "text", "text": "Build an admin dashboard."}],
                },
                {
                    "role": "assistant",
                    "timestamp": "2026-06-01T10:00:02Z",
                    "content": [
                        {
                            "type": "text",
                            "text": "Which stack, package manager, and target directory do you want (for example, React + Vite + TypeScript with npm in ./dashboard)?",
                        }
                    ],
                },
                {
                    "role": "user",
                    "timestamp": "2026-06-01T10:02:30Z",
                    "content": [{"type": "text", "text": "Use React + Vite + TypeScript with npm in the current directory."}],
                },
                {
                    "role": "assistant",
                    "timestamp": "2026-06-01T10:02:32Z",
                    "content": [
                        {"type": "text", "text": "Checking existing files and Node version."},
                        {
                            "type": "tool",
                            "id": "t1",
                            "name": "run_command",
                            "input": {"command": "ls -la && node -v"},
                            "output": "empty\nv22.11.0",
                            "exit_code": 0,
                            "duration_ms": 300,
                        },
                    ],
                },
                {
                    "role": "assistant",
                    "timestamp": "2026-06-01T10:02:34Z",
                    "content": [
                        {"type": "text", "text": "Empty dir, Node v22.11, using npm. Writing package.json and tsconfig.json."},
                        {
                            "type": "tool",
                            "id": "t2",
                            "name": "write_file",
                            "input": {
                                "path": "package.json",
                                "content": json.dumps(
                                    {
                                        "name": "admin-dash",
                                        "scripts": {"build": "tsc --noEmit && vite build"},
                                        "dependencies": {"react": "^18.3.1", "react-dom": "^18.3.1"},
                                        "devDependencies": {"typescript": "^5.6.0", "vite": "^5.4.0"},
                                    }
                                ),
                            },
                            "output": "Wrote package.json",
                            "exit_code": 0,
                        },
                        {
                            "type": "tool",
                            "id": "t3",
                            "name": "write_file",
                            "input": {"path": "tsconfig.json", "content": "{\"compilerOptions\":{\"jsx\":\"react-jsx\",\"strict\":true}}"},
                            "output": "Wrote tsconfig.json",
                            "exit_code": 0,
                        },
                    ],
                },
                {
                    "role": "assistant",
                    "timestamp": "2026-06-01T10:02:36Z",
                    "content": [
                        {"type": "text", "text": "Installing react@18.3, react-dom@18.3, typescript@5.6, and vite@5.4 from package.json for the dashboard UI and build."},
                        {
                            "type": "tool",
                            "id": "t4",
                            "name": "run_command",
                            "input": {"command": "npm install"},
                            "output": "npm ERR! ERESOLVE peer conflict",
                            "exit_code": 1,
                            "duration_ms": 2200,
                        },
                    ],
                },
                {
                    "role": "assistant",
                    "timestamp": "2026-06-01T10:02:39Z",
                    "content": [
                        {"type": "text", "text": "npm install exited 1 on peer conflict; retrying with --legacy-peer-deps due to peer mismatch on react@18."},
                        {
                            "type": "tool",
                            "id": "t5",
                            "name": "run_command",
                            "input": {"command": "npm install --legacy-peer-deps"},
                            "output": "added 42 packages",
                            "exit_code": 0,
                            "duration_ms": 4100,
                        },
                    ],
                },
                {
                    "role": "assistant",
                    "timestamp": "2026-06-01T10:02:44Z",
                    "content": [
                        {"type": "text", "text": "Creating src/App.tsx with initial dashboard shell."},
                        {
                            "type": "tool",
                            "id": "t6",
                            "name": "write_file",
                            "input": {"path": "src/App.tsx", "content": "export default function App() { return <main>Admin</main>; }\n"},
                            "output": "Wrote src/App.tsx",
                            "exit_code": 0,
                        },
                    ],
                },
                {
                    "role": "assistant",
                    "timestamp": "2026-06-01T10:02:46Z",
                    "content": [
                        {"type": "text", "text": "Running npm run build to check types and output bundle."},
                        {
                            "type": "tool",
                            "id": "t7",
                            "name": "run_command",
                            "input": {"command": "npm run build"},
                            "output": "dist/assets/index.js built in 1.9s",
                            "exit_code": 0,
                            "duration_ms": 1900,
                        },
                    ],
                },
                {
                    "role": "assistant",
                    "timestamp": "2026-06-01T10:02:49Z",
                    "content": [
                        {
                            "type": "text",
                            "text": "## Summary\n- Scaffolded React + Vite + TypeScript dashboard in current directory.\n- `npm run build` exited 0 (1.9s).",
                        }
                    ],
                },
            ]
        }
        findings = tl.lint_data(fixture, raw_text=json.dumps(fixture, indent=2))
        self.assertEqual(findings, [], f"Expected 0 findings on clean session export, got: {findings}")


class TestCLIAndResilience(unittest.TestCase):
    """CLI flags, exit codes, JSON output format, and missing-field crash resilience."""

    def _run_cli(self, *args: str) -> subprocess.CompletedProcess[str]:
        script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "transcript_lint.py")
        return subprocess.run(
            [sys.executable, script, *args],
            capture_output=True,
            text=True,
            check=False,
        )

    def test_cli_json_and_min_severity_exit_codes(self) -> None:
        # Fixture with ONLY a low-severity finding (R17 verbatim user echo)
        low_only = {
            "messages": [
                {"role": "user", "content": "Refactor the Python authentication middleware to rotate expired refresh tokens cleanly."},
                {"role": "assistant", "content": "Understood, I will refactor the Python authentication middleware to rotate expired refresh tokens cleanly."},
            ]
        }
        path = _write_temp_json(low_only)
        try:
            # Default min-severity is medium -> exit 0, empty JSON array
            r_med = self._run_cli(path, "--json")
            self.assertEqual(r_med.returncode, 0, r_med.stderr)
            self.assertEqual(json.loads(r_med.stdout), [])

            # --min-severity low -> exit 1, structured JSON object with required keys
            r_low = self._run_cli(path, "--json", "--min-severity", "low")
            self.assertEqual(r_low.returncode, 1, r_low.stderr)
            parsed = json.loads(r_low.stdout)
            self.assertEqual(len(parsed), 1)
            item = parsed[0]
            self.assertEqual(set(item.keys()), {"line", "check_id", "severity", "message"})
            self.assertEqual(item["check_id"], "R17-verbatim-user-echo")
            self.assertEqual(item["severity"], "low")
            self.assertIsInstance(item["line"], int)

            # Text output includes line, check id, severity, message
            r_txt = self._run_cli(path, "--min-severity", "low")
            self.assertEqual(r_txt.returncode, 1)
            self.assertIn("R17-verbatim-user-echo", r_txt.stdout)
            self.assertIn("low", r_txt.stdout)
            self.assertIn("line ", r_txt.stdout)
        finally:
            os.unlink(path)

    def test_cli_bad_input_exits_2(self) -> None:
        # 1. Missing file
        r_missing = self._run_cli("/tmp/neon-clean/does-not-exist-xyz.json")
        self.assertEqual(r_missing.returncode, 2)

        # 2. Invalid JSON syntax
        bad_json = _write_temp_json("{not valid json")
        try:
            r_bad = self._run_cli(bad_json)
            self.assertEqual(r_bad.returncode, 2)
        finally:
            os.unlink(bad_json)

        # 3. Missing messages field
        no_msgs = _write_temp_json({"hello": "world"})
        try:
            r_shape = self._run_cli(no_msgs)
            self.assertEqual(r_shape.returncode, 2)
        finally:
            os.unlink(no_msgs)

    def test_missing_and_malformed_fields_never_crash(self) -> None:
        messy = {
            "messages": [
                None,
                42,
                {},
                {"role": None, "content": None, "tool_calls": None},
                {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [
                        None,
                        {},
                        {"id": None, "function": None},
                        {"id": "x1", "function": {"name": "write_file", "arguments": "{broken json"}},
                    ],
                },
                {"role": "tool", "tool_call_id": "x1", "content": None},
                {
                    "role": "assistant",
                    "content": [
                        None,
                        123,
                        {"type": "text"},
                        {"type": "tool", "name": None, "input": None},
                        {"type": "tool_result"},
                    ],
                },
            ]
        }
        findings = tl.lint_data(messy, raw_text=json.dumps(messy, indent=2))
        self.assertIsInstance(findings, list)


if __name__ == "__main__":
    unittest.main()
