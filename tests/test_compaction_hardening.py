from __future__ import annotations

from tests.support.tess_core_case import *


class CompactionHardeningTests(TessCoreTestCase):
    def test_legacy_working_context_projects_only_newest_bounded_trace(self):
        traces = [
            {"sourceRange": {"generation": 1}, "content": "old-one"},
            {"sourceRange": {"generation": 2}, "content": "old-two"},
            {
                "sourceRange": {"generation": 3},
                "tokenEstimate": 30_000,
                "tokenBudget": 30_000,
                "truncated": False,
                "content": "x" * 120_000,
            },
        ]

        projected = core.coerce_preserved_trace(traces)

        self.assertEqual(len(projected), 1)
        self.assertEqual(projected[0]["sourceRange"]["generation"], 3)
        self.assertNotIn("old-one", projected[0]["content"])
        self.assertLessEqual(projected[0]["tokenEstimate"], 20_000)
        self.assertEqual(projected[0]["tokenBudget"], 20_000)
        self.assertTrue(projected[0]["truncated"])

    def test_working_context_reinjects_only_the_latest_bounded_trace(self):
        session = core.create_empty_session(
            cwd="/tmp/workspace",
            provider="openai",
            model="gpt-5.4",
            effort="high",
            systemPrompt="s",
            permissionMode="default",
        )
        previous = {
            "preservedTrace": [
                {"sourceRange": {"generation": 1}, "content": "old-one"},
                {"sourceRange": {"generation": 2}, "content": "old-two"},
            ]
        }
        working_fields = {
            "project": {"description": "test", "facts": None, "keyFiles": []},
            "goals": {"active": ["continue"], "recentRequests": [], "constraints": [], "preferences": []},
            "currentState": {"completed": [], "inProgress": [], "blocked": []},
            "decisions": [],
            "discoveries": [],
            "activity": {"commands": [], "searches": [], "web": [], "failures": []},
            "nextSteps": [],
            "criticalContext": [],
        }
        source_range = {
            "generation": 3,
            "start": 20,
            "end": 40,
            "messageCount": 20,
            "createdAt": "2026-07-20T17:01:07.533Z",
        }

        document = core.build_working_context_document_from_candidate(
            {
                "previous": previous,
                "session": session,
                "generation": 3,
                "createdAt": "2026-07-20T17:01:07.533Z",
                "sourceRange": source_range,
                "candidate": {
                    "qualityClassification": "usable",
                    "qualityReason": "bounded",
                    "workingContext": working_fields,
                    "model": {"provider": "openai", "model": "gpt-5.6-terra", "effort": "medium"},
                },
                "preservedTraceEvidence": {
                    "entryCount": 1,
                    "includedEntryCount": 1,
                    "omittedEntryCount": 0,
                    "tokenEstimate": 30_000,
                    "tokenBudget": 30_000,
                    "truncated": False,
                    "transcript": "x" * 120_000,
                },
            }
        )

        self.assertEqual(len(document["preservedTrace"]), 1)
        trace = document["preservedTrace"][0]
        self.assertEqual(trace["sourceRange"]["generation"], 3)
        self.assertNotIn("old-one", trace["content"])
        self.assertLessEqual(trace["tokenEstimate"], 20_000)
        self.assertEqual(trace["tokenBudget"], 20_000)
        self.assertTrue(trace["truncated"])

    def test_malformed_synthesis_uses_evidence_fallback_and_accounts_for_all_calls(self):
        root, _home, workspace, previous = self.temp_context()

        class MalformedSynthesisClient:
            def __init__(self):
                self.calls = []

            async def complete(self, args):
                self.calls.append(args["model"]["purpose"])
                if args["model"]["purpose"] == "synthesis":
                    return {
                        "text": '{"shouldCheckpoint":true,"quality":{"classification":"rich"',
                        "usage": {"input_tokens": 10, "output_tokens": 20},
                        "model": args["model"],
                    }
                return {
                    "text": json.dumps(
                        {
                            "verdict": "accept",
                            "confidence": "medium",
                            "reason": "Evidence-backed fallback preserves the source trace.",
                            "issues": [],
                            "notes": ["Synthesis JSON fallback was used."],
                        }
                    ),
                    "usage": {"input_tokens": 11, "output_tokens": 21},
                    "model": args["model"],
                }

        try:
            session = core.create_empty_session(
                cwd=str(workspace),
                provider="openai",
                model="gpt-5.4",
                effort="high",
                systemPrompt="s",
                permissionMode="default",
            )
            for index in range(34):
                role = "user" if index % 2 == 0 else "assistant"
                session["messages"].append({"role": role, "content": f"{role} message {index}"})
            client = MalformedSynthesisClient()

            result = run(
                core.run_compaction(
                    {
                        "session": session,
                        "config": {"durableMemory": {"enabled": False}},
                        "trigger": "auto_hard_limit",
                        "force": True,
                        "modelClient": client,
                    }
                )
            )

            self.assertEqual(result["status"], "completed")
            self.assertEqual(client.calls, ["synthesis", "synthesis", "synthesis", "verification"])
            self.assertEqual(session["metadata"]["usage"]["inputTokens"], 41)
            self.assertEqual(session["metadata"]["usage"]["outputTokens"], 81)
            working = json.loads(Path(result["artifacts"]["workingContext"]).read_text())
            self.assertEqual(len(working["preservedTrace"]), 1)
            self.assertIn("Preserved trace is authoritative", "\n".join(working["criticalContext"]))
            self.assertIn("malformed JSON", "\n".join(working["activity"]["failures"]))
            state = json.loads(Path(result["artifacts"]["state"]).read_text())
            self.assertIn("shouldCheckpoint", state["synthesis"]["rawResponsePreview"])
        finally:
            self.restore_home(root, previous)

    def test_auto_compaction_skips_incremental_rewrite_that_cannot_relieve_threshold(self):
        root, _home, workspace, previous = self.temp_context()

        class UnexpectedClient:
            async def complete(self, _args):
                raise AssertionError("A non-beneficial incremental compaction must not call a model.")

        try:
            session = core.create_empty_session(
                cwd=str(workspace),
                provider="openai",
                model="gpt-5.4",
                effort="high",
                systemPrompt="s",
                permissionMode="default",
            )
            session["messages"] = [
                {"role": "user" if index % 2 == 0 else "assistant", "content": f"message {index}"}
                for index in range(50)
            ]
            session["metadata"]["compactionState"] = {
                "latestCompactionId": "checkpoint-1",
                "latestCompactionGeneration": 1,
                "latestCompactionAt": "2026-07-20T17:01:07.533Z",
                "compactedThroughMessageIndex": 20,
                "archiveMessageCount": 40,
                "rawTokenEstimate": 190_000,
                "compactedContextTokenEstimate": 100_000,
                "workingContextTokenEstimate": 130_000,
                "artifacts": {},
            }

            result = run(
                core.run_compaction(
                    {
                        "session": session,
                        "config": {},
                        "trigger": "auto_hard_limit",
                        "currentInputTokens": 226_000,
                        "compactionThresholdTokens": 200_000,
                        "modelClient": UnexpectedClient(),
                    }
                )
            )

            self.assertEqual(result["status"], "skipped")
            self.assertEqual(result["reason"], "insufficient_incremental_relief")
            self.assertGreater(result["candidateCutoff"], result["previousCutoff"])
            self.assertLess(result["targetEstimatedRelief"], 26_000)
        finally:
            self.restore_home(root, previous)

    def test_auto_hard_limit_verification_rejection_uses_evidence_fallback_instead_of_skipping(self):
        root, _home, workspace, previous = self.temp_context()

        class RejectingVerifierClient:
            def __init__(self):
                self.calls = []

            async def complete(self, args):
                self.calls.append(args["model"]["purpose"])
                if args["model"]["purpose"] == "synthesis":
                    return {
                        "text": json.dumps(
                            {
                                "shouldCheckpoint": True,
                                "quality": {"classification": "usable", "reason": "Synthesized structured state."},
                                "workingContext": {
                                    "project": {"description": "MECS Lattice", "keyFiles": [{"path": "README.md", "role": "modified"}]},
                                    "goals": {"active": ["Write README and docs/ user guides"]},
                                    "currentState": {"completed": ["Built library"], "inProgress": ["Writing docs"], "blocked": []},
                                    "decisions": ["Keep strict schema validation"],
                                    "discoveries": [],
                                    "activity": {"commands": ["lattice --help"], "searches": [], "web": [], "failures": []},
                                    "nextSteps": ["Link user guides in README.md"],
                                    "criticalContext": [],
                                },
                            }
                        ),
                        "usage": {"input_tokens": 100, "output_tokens": 50},
                        "model": args["model"],
                    }
                return {
                    "text": json.dumps(
                        {
                            "verdict": "reject",
                            "confidence": "high",
                            "reason": "Candidate summary shorter than 10% target.",
                            "issues": ["Summary shorter than 70000 tokens"],
                            "notes": [],
                        }
                    ),
                    "usage": {"input_tokens": 120, "output_tokens": 30},
                    "model": args["model"],
                }

        try:
            session = core.create_empty_session(
                cwd=str(workspace),
                provider="anthropic",
                model="claude-opus-5-5",
                effort="xhigh",
                systemPrompt="s",
                permissionMode="bypassPermissions",
            )
            for index in range(40):
                role = "user" if index % 2 == 0 else "assistant"
                session["messages"].append({"role": role, "content": f"{role} message {index}"})

            result = run(
                core.run_compaction(
                    {
                        "session": session,
                        "config": {"durableMemory": {"enabled": False}},
                        "trigger": "auto_hard_limit",
                        "currentInputTokens": 949_908,
                        "compactionThresholdTokens": 900_000,
                        "compactionTargetTokens": 675_000,
                        "modelClient": RejectingVerifierClient(),
                    }
                )
            )

            self.assertEqual(result["status"], "completed")
            working = json.loads(Path(result["artifacts"]["workingContext"]).read_text())
            self.assertEqual(len(working["preservedTrace"]), 1)
            self.assertIn("Keep strict schema validation", working["decisions"])
            self.assertIn("Preserved trace is authoritative", "\n".join(working["criticalContext"]))
        finally:
            self.restore_home(root, previous)

    def test_context_capacity_exhausted_reports_local_budget_message_and_explicit_watermarks(self):
        from tess_core.agent.context_budget import assess_context_headroom, enforce_context_headroom
        from tess_core.providers.errors import ProviderRequestError
        from tess_core.providers.token_budget import resolve_compaction_policy

        policy = resolve_compaction_policy(
            {
                "kind": "anthropic",
                "model": "claude-opus-5-5",
                "maxContextLength": 1_000_000,
                "compactionThresholdTokens": 900_000,
            }
        )
        self.assertEqual(policy["compactionThresholdTokens"], 900_000)
        self.assertEqual(policy["proactiveCompactionTokens"], 675_000)
        self.assertEqual(policy["compactionCheckpointBudgetTokens"], 90_000)

        assessment = assess_context_headroom(
            measurement={"source": "anthropic_count", "inputTokens": 949_908, "estimatedFixedInputTokens": 40_000},
            policy=policy,
            outputBudget={"insufficient": False, "effectiveMaxOutputTokens": 32_000, "minUsefulOutputTokens": 256},
            compactionOutcome={"status": "skipped", "reason": "verification_rejected"},
        )
        self.assertEqual(assessment["proactiveCompactionTokens"], 675_000)
        self.assertEqual(assessment["compactionCheckpointBudgetTokens"], 90_000)
        self.assertEqual(assessment["reason"], "compaction_verification_rejected")

        with self.assertRaises(ProviderRequestError) as raised:
            enforce_context_headroom(
                config={"provider": "anthropic", "providerProfileName": "anthropic-opus"},
                assessment=assessment,
            )
        self.assertNotIn("rejected the request as invalid", str(raised.exception))
        self.assertIn("compaction_verification_rejected", str(raised.exception))
