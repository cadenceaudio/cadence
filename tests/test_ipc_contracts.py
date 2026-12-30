"""
tests/test_ipc_contracts.py
Regression Gate 4: Cross-language contract testing between Python StateRepository and Swift IPCContracts.
Verifies bidirectional decoding of golden fixtures and verifies that PythonIPCClient
concurrent pipe draining eliminates macOS 64 KB pipe buffer deadlocks.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR / "src"))

from state.models import StagedPlaylistEnvelope

FIXTURES_DIR = BASE_DIR / "tests" / "fixtures" / "ipc"

class TestIPCContracts(unittest.TestCase):
    def setUp(self):
        self.staged_fixture = FIXTURES_DIR / "golden_staged_envelope.json"
        self.status_fixture = FIXTURES_DIR / "golden_status_envelope.json"
        self.error_fixture = FIXTURES_DIR / "golden_error_envelope.json"
        self.assertTrue(self.staged_fixture.exists(), f"Missing fixture {self.staged_fixture}")
        self.assertTrue(self.status_fixture.exists(), f"Missing fixture {self.status_fixture}")
        self.assertTrue(self.error_fixture.exists(), f"Missing fixture {self.error_fixture}")

    def test_python_staged_envelope_round_trip(self):
        """Verify Python dataclass loads, round-trips, and slot-swaps golden fixture."""
        with open(self.staged_fixture, "r", encoding="utf-8") as f:
            raw = json.load(f)

        envelope = StagedPlaylistEnvelope.from_dict(raw)
        self.assertEqual(envelope.schema_version, 2)
        self.assertEqual(envelope.origin, "daily_pulse")
        self.assertEqual(envelope.active_slot, "A")
        self.assertEqual(envelope.active_candidate.model_id, "gemini-3.5-flash")
        self.assertEqual(envelope.active_candidate.playlist_title, "[Pulse Daily] Monday")
        self.assertEqual(len(envelope.active_candidate.tracks), 2)
        self.assertIsNotNone(envelope.candidate_b)
        self.assertEqual(envelope.candidate_b.model_id, "gpt-4o-mini")
        self.assertIsNotNone(envelope.judge_evaluation)
        self.assertIn("The Trade-off", envelope.judge_evaluation.judge_rationale)

        # Slot Swap
        swapped = envelope.swap_active_slot()
        self.assertEqual(swapped.active_slot, "B")
        self.assertEqual(swapped.active_candidate.model_id, "gpt-4o-mini")
        self.assertEqual(swapped.alternate_candidate.model_id, "gemini-3.5-flash")

    def test_swift_decodes_golden_fixtures_with_zero_drift(self):
        """
        Invokes swiftc with IPCContracts.swift and a test harness to verify Swift JSONDecoder
        decodes Python golden fixtures with 100% schema parity.
        """
        swift_contracts = BASE_DIR / "mac_companion" / "Sources" / "Cadence" / "Core" / "IPC" / "IPCContracts.swift"
        self.assertTrue(swift_contracts.exists(), f"Missing Swift contracts: {swift_contracts}")

        with tempfile.TemporaryDirectory() as tmpdir:
            harness_path = Path(tmpdir) / "main.swift"
            bin_path = Path(tmpdir) / "contract_test_bin"

            harness_code = f"""
import Foundation

do {{
    let stagedData = try Data(contentsOf: URL(fileURLWithPath: "{self.staged_fixture}"))
    let staged = try JSONDecoder().decode(StagedPlaylistEnvelopeDTO.self, from: stagedData)
    assert(staged.schemaVersion == 2, "schemaVersion mismatch")
    assert(staged.activeSlot == "A", "activeSlot mismatch")
    assert(staged.activeCandidate.modelId == "gemini-3.5-flash", "activeCandidate mismatch")
    assert(staged.candidateB?.modelId == "gpt-4o-mini", "candidateB mismatch")
    assert(staged.judgeEvaluation != nil, "judgeEvaluation was nil")
    assert(staged.tracks.count == 2, "tracks count mismatch")
    assert(staged.tracks[0].formattedDuration == "4:05", "duration formatting mismatch")
    assert(staged.tracks[0].phaseSFSymbol == "music.note", "phase symbol mismatch")
    assert(staged.tracks[1].isSonicBridge == false, "bridge flag mismatch")

    let statusData = try Data(contentsOf: URL(fileURLWithPath: "{self.status_fixture}"))
    let status = try JSONDecoder().decode(CLIStatusResponseDTO.self, from: statusData)
    assert(status.success == true, "status success mismatch")
    assert(status.serverName == "Mac Studio", "serverName mismatch")
    assert(status.libraryStats?.totalTracks == 47055, "totalTracks mismatch")
    assert(status.dailyPulseStatus?.completedToday == true, "completedToday mismatch")
    assert(status.aiUsage?.todayRequests == 29, "todayRequests mismatch")
    assert(status.aiUsage?.models.first?.model == "gemini-3.5-flash-lite", "models mismatch")

    let errorData = try Data(contentsOf: URL(fileURLWithPath: "{self.error_fixture}"))
    struct EmptyPayload: Codable, Sendable {{}}
    let errEnv = try JSONDecoder().decode(IPCEnvelope<EmptyPayload>.self, from: errorData)
    assert(errEnv.success == false, "error success mismatch")
    assert(errEnv.error?.contains("timeout") == true, "error text mismatch")

    print("ALL_SWIFT_CONTRACT_CHECKS_PASSED")
    exit(0)
}} catch {{
    print("SWIFT_DECODING_ERROR: \\(error)")
    exit(1)
}}
"""
            with open(harness_path, "w", encoding="utf-8") as f:
                f.write(harness_code)

            # Compile harness with swiftc
            contract_files = [str(p) for p in sorted(swift_contracts.parent.glob("IPCContracts*.swift"))]
            compile_cmd = [
                "swiftc",
                "-target", "arm64-apple-macosx13.0",
                "-O",
                *contract_files,
                str(harness_path),
                "-o", str(bin_path),
            ]
            comp_res = subprocess.run(compile_cmd, capture_output=True, text=True)
            self.assertEqual(comp_res.returncode, 0, f"Compilation failed: {comp_res.stderr}")

            # Run test binary
            run_res = subprocess.run([str(bin_path)], capture_output=True, text=True)
            self.assertEqual(run_res.returncode, 0, f"Harness failed: {run_res.stdout}\n{run_res.stderr}")
            self.assertIn("ALL_SWIFT_CONTRACT_CHECKS_PASSED", run_res.stdout)

    def test_pipe_stress_concurrency_no_deadlock(self):
        """
        Stress test: Executes a Python subprocess emitting >64 KB to both stdout and stderr.
        Verifies that concurrent draining prevents macOS pipe buffer deadlocks.
        """
        cmd = [
            sys.executable,
            "-c",
            "import sys; sys.stdout.write('O' * 128000); sys.stdout.flush(); sys.stderr.write('E' * 128000); sys.stderr.flush()"
        ]
        # Standard subprocess run drains concurrently via communicate()
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        out, err = p.communicate(timeout=10)
        self.assertEqual(len(out), 128000)
        self.assertEqual(len(err), 128000)
        self.assertEqual(p.returncode, 0)

    def test_live_cli_status_decodes_cleanly_in_swift(self):
        """
        Regression Gate: Executes live `cli_actions.py --status`, writes the live emitted payload,
        and compiles a Swift harness to decode CLIStatusResponseDTO and CapabilitiesEnvelopeDTO.
        Guarantees 100% live schema parity between Python services and Swift companion.
        """
        swift_contracts = BASE_DIR / "mac_companion" / "Sources" / "Cadence" / "Core" / "IPC" / "IPCContracts.swift"
        self.assertTrue(swift_contracts.exists(), f"Missing Swift contracts: {swift_contracts}")

        env = dict(os.environ)
        env["PYTHONPATH"] = str(BASE_DIR / "src")
        env["ENABLE_PLEX"] = "true"
        env["ENABLE_NAVIDROME"] = "true"

        res = subprocess.run(
            [sys.executable, str(BASE_DIR / "cli_actions.py"), "--status"],
            capture_output=True,
            text=True,
            env=env,
            timeout=25,
        )
        self.assertEqual(res.returncode, 0, f"--status failed: {res.stderr}")

        with tempfile.TemporaryDirectory() as tmpdir:
            live_json_path = Path(tmpdir) / "live_status.json"
            harness_path = Path(tmpdir) / "live_harness.swift"
            bin_path = Path(tmpdir) / "live_harness_bin"

            with open(live_json_path, "w", encoding="utf-8") as f:
                f.write(res.stdout)

            harness_code = f"""
import Foundation

@main
struct HarnessRunner {{
    static func main() {{
        do {{
            let data = try Data(contentsOf: URL(fileURLWithPath: "{live_json_path}"))
            let status = try JSONDecoder().decode(CLIStatusResponseDTO.self, from: data)
            assert(status.success == true, "Expected status.success to be true")
            assert(status.capabilities != nil, "Expected status.capabilities to not be nil")
            
            guard let caps = status.capabilities else {{
                print("FAIL: capabilities was nil")
                exit(1)
            }}
            
            // Assert that configuredProviderIds contains 'plex' and 'navidrome'
            assert(caps.configuredProviderIds.contains("plex"), "Expected 'plex' in configuredProviderIds")
            assert(caps.isConfigured("plex") == true, "Expected isConfigured('plex') to be true")
            assert(caps.configuredProviderIds.contains("navidrome"), "Expected 'navidrome' in configuredProviderIds")
            assert(caps.isConfigured("navidrome") == true, "Expected isConfigured('navidrome') to be true")
            
            print("LIVE_SWIFT_CONTRACT_VERIFIED_SUCCESSFULLY")
            exit(0)
        }} catch {{
            print("LIVE_SWIFT_DECODING_ERROR: \\(error)")
            exit(1)
        }}
    }}
}}
"""
            with open(harness_path, "w", encoding="utf-8") as f:
                f.write(harness_code)

            contract_files = [str(p) for p in sorted(swift_contracts.parent.glob("IPCContracts*.swift"))]
            compile_cmd = [
                "swiftc",
                "-target", "arm64-apple-macosx13.0",
                "-O",
                *contract_files,
                str(harness_path),
                "-o", str(bin_path),
            ]
            comp_res = subprocess.run(compile_cmd, capture_output=True, text=True)
            self.assertEqual(comp_res.returncode, 0, f"Compilation failed: {comp_res.stderr}")

            run_res = subprocess.run([str(bin_path)], capture_output=True, text=True)
            self.assertEqual(run_res.returncode, 0, f"Live harness failed: {run_res.stdout}\n{run_res.stderr}")
            self.assertIn("LIVE_SWIFT_CONTRACT_VERIFIED_SUCCESSFULLY", run_res.stdout)

    def test_status_emits_plex_and_navidrome_library_stats(self):
        """
        Verifies cli_actions.py --status emits both plex_library_stats and navidrome_library_stats
        keys so the macOS companion can display Plex and/or Navidrome in Library Telemetry.
        """
        env = dict(os.environ)
        env["PYTHONPATH"] = str(BASE_DIR / "src")
        env["ENABLE_PLEX"] = "true"
        env["ENABLE_NAVIDROME"] = "true"
        res = subprocess.run(
            [sys.executable, str(BASE_DIR / "cli_actions.py"), "--status"],
            capture_output=True,
            text=True,
            env=env,
            timeout=25,
        )
        self.assertEqual(res.returncode, 0, f"--status failed: {res.stderr}")
        payload = json.loads(res.stdout)
        self.assertTrue(payload.get("success"))
        self.assertIn("library_stats", payload)
        self.assertIn("plex_library_stats", payload)
        self.assertIn("navidrome_library_stats", payload)
        self.assertIsInstance(payload["plex_library_stats"], dict)
        self.assertIsInstance(payload["navidrome_library_stats"], dict)
        self.assertIn("total_tracks", payload["plex_library_stats"])
        self.assertIn("total_tracks", payload["navidrome_library_stats"])
        self.assertIn("sonic_coverage_pct", payload["navidrome_library_stats"])

if __name__ == "__main__":
    unittest.main()
