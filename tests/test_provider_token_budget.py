from __future__ import annotations

from tests.support.tess_core_case import *

from tess_core.providers.token_budget import (
    computeProviderTokenBudget,
    resolveCompactionPolicy,
    resolveCompactionRequestOutputTokens,
    resolveProviderTokenLimits,
)


class ProviderTokenBudgetTests(TessCoreTestCase):
    def test_model_family_limits_and_compaction_policy(self):
        codex = resolveProviderTokenLimits({"profileName": "codex", "kind": "openai", "apiMode": "codex", "model": "gpt-5.4"})
        self.assertEqual(codex, {"maxContextLength": 400_000, "maxOutputTokens": 128_000})

        anthropic = resolveProviderTokenLimits({"kind": "anthropic", "model": "claude-opus-4-8"})
        self.assertEqual(anthropic, {"maxContextLength": 1_000_000, "maxOutputTokens": 128_000})

        anthropic_v5 = resolveProviderTokenLimits({"kind": "anthropic", "model": "claude-opus-5-5"})
        self.assertEqual(anthropic_v5, {"maxContextLength": 1_000_000, "maxOutputTokens": 128_000})

        gpt6 = resolveProviderTokenLimits({"kind": "openai", "model": "gpt-6.1-sol"})
        self.assertEqual(gpt6, {"maxContextLength": 1_000_000, "maxOutputTokens": 128_000})

        kimi = resolveProviderTokenLimits({"profileName": "kimi", "kind": "anthropic", "model": "kimi-k2.6"})
        self.assertEqual(kimi, {"maxContextLength": 262_144, "maxOutputTokens": 262_144})

        minimax = resolveProviderTokenLimits({"profileName": "fireworks_minimax", "kind": "openai", "model": "accounts/fireworks/models/minimax-m2p7"})
        self.assertEqual(minimax, {"maxContextLength": 512_000, "maxOutputTokens": 512_000})

        policy = resolveCompactionPolicy({"kind": "openai", "model": "llamacpp", "maxContextLength": 32_000, "maxOutputTokens": 4_096})
        self.assertEqual(policy["compactionThresholdTokens"], 32_000)
        self.assertEqual(policy["compactionTargetTokens"], 24_000)
        self.assertEqual(policy["compactionOutputTokens"], 3_200)
        self.assertTrue(policy["thresholdClamped"])

    def test_runtime_output_budget_clamps_to_remaining_context(self):
        budget = computeProviderTokenBudget({"profile": {"maxContextLength": 32_000, "maxOutputTokens": 8_000}, "estimatedInputTokens": 29_000})
        self.assertEqual(budget["remainingOutputTokens"], -1_096)
        self.assertEqual(budget["effectiveMaxOutputTokens"], 0)
        self.assertTrue(budget["clamped"])
        self.assertTrue(budget["insufficient"])

        request_output = resolveCompactionRequestOutputTokens({"profile": {"maxOutputTokens": 10_000, "compactionOutputTokens": 4_000}, "sourceTokenEstimate": 80_000})
        self.assertEqual(request_output, 8_000)

    def test_provider_payloads_use_request_output_budget(self):
        request = {"model": "gpt-5.4", "maxOutputTokens": 4_321, "system": "s", "messages": [{"role": "user", "content": "hi"}], "tools": []}
        self.assertEqual(testing.build_responses_create_params({"request": request})["max_output_tokens"], 4_321)
        self.assertEqual(testing.build_chat_completions_create_params(request)["max_tokens"], 4_321)
        self.assertEqual(testing.build_anthropic_messages_payload({**request, "model": "claude-opus-4-8"})["max_tokens"], 4_321)

    def test_unmatched_profile_output_limit_falls_back_to_knob(self):
        from tess_core.config._knobs import configure_knobs, reset_configured_knobs

        try:
            limits = resolveProviderTokenLimits({"profileName": "custom", "kind": "openai", "model": "mystery-model"})
            self.assertEqual(limits["maxOutputTokens"], 16_384)
            configure_knobs({"provider": {"max_output_tokens": 32_768}})
            limits = resolveProviderTokenLimits({"profileName": "custom", "kind": "openai", "model": "mystery-model"})
            self.assertEqual(limits["maxOutputTokens"], 32_768)
        finally:
            reset_configured_knobs()

    def test_profile_max_output_tokens_threads_from_settings_to_wire_payloads(self):
        root, home, workspace, previous = self.temp_context()
        try:
            settings_dir = home / "settings"
            settings_dir.mkdir()
            (settings_dir / "providers.yaml").write_text(
                "provider: big-output\n"
                "providerProfiles:\n"
                "  big-output:\n"
                "    kind: openai\n"
                "    defaultModel: big-model\n"
                "    baseUrl: https://example.invalid/v1\n"
                "    maxContextLength: 1000000\n"
                "    maxOutputTokens: 128000\n"
                "    auth:\n"
                "      kind: openai_api_key\n"
                "      envVar: BIG_OUTPUT_TEST_KEY\n",
                encoding="utf-8",
            )
            (settings_dir / ".env").write_text("BIG_OUTPUT_TEST_KEY=sk-test\n", encoding="utf-8")
            config = run(core.resolve_config({}, str(workspace)))
            profile = config["providerProfile"]
            self.assertEqual(profile["maxOutputTokens"], 128_000)

            budget = computeProviderTokenBudget({"profile": profile, "estimatedInputTokens": 50_000})
            self.assertEqual(budget["effectiveMaxOutputTokens"], 128_000)

            request = core.apply_provider_token_budget(
                {"model": "big-model", "system": "s", "messages": [{"role": "user", "content": "hi"}], "tools": []},
                budget,
                config,
            )
            self.assertEqual(request["maxOutputTokens"], 128_000)

            self.assertEqual(testing.build_responses_create_params({"request": request})["max_output_tokens"], 128_000)
            self.assertEqual(testing.build_chat_completions_create_params(request)["max_tokens"], 128_000)
            self.assertEqual(testing.build_anthropic_messages_payload(request)["max_tokens"], 128_000)
        finally:
            self.restore_home(root, previous)


class ModelLimitRulesTests(TessCoreTestCase):
    def tearDown(self):
        from tess_core.providers.token_budget import reset_configured_model_limit_rules

        reset_configured_model_limit_rules()

    def test_configured_rules_beat_builtin_inference_and_lose_to_explicit_fields(self):
        from tess_core.providers.token_budget import (
            configure_model_limit_rules,
            resolve_provider_token_limits,
        )

        profile = {"kind": "openai", "profileName": "my-endpoint", "model": "deepseek-v4-flash"}
        builtin = resolve_provider_token_limits(profile)
        self.assertEqual(builtin["maxContextLength"], 1_000_000)  # builtin deepseek-v4 rule

        configure_model_limit_rules([{"match": "deepseek-v4", "maxContextLength": 65_536, "maxOutputTokens": 16_384}])
        ruled = resolve_provider_token_limits(profile)
        self.assertEqual(ruled, {"maxContextLength": 65_536, "maxOutputTokens": 16_384})

        explicit = resolve_provider_token_limits({**profile, "maxContextLength": 9_999})
        self.assertEqual(explicit["maxContextLength"], 9_999)  # explicit profile field still wins

        # A partial rule only supplies what it declares; the rest falls through.
        configure_model_limit_rules([{"match": "my-endpoint", "maxContextLength": 32_000}])
        partial = resolve_provider_token_limits({"kind": "openai", "profileName": "my-endpoint", "model": "unknown-model"})
        self.assertEqual(partial["maxContextLength"], 32_000)
        self.assertEqual(partial["maxOutputTokens"], 16_384)  # provider.max_output_tokens knob default

    def test_malformed_rules_fail_loud(self):
        from tess_core.providers.token_budget import configure_model_limit_rules

        for bad in (
            [{"maxContextLength": 1000}],
            [{"match": ""}],
            [{"match": "x"}],
            [{"match": "x", "maxContextLength": -5}],
            [{"match": "x", "maxContextLength": 1000, "surprise": 1}],
        ):
            with self.assertRaises(ValueError):
                configure_model_limit_rules(bad)

    def test_rules_load_from_providers_yaml_via_resolve_config(self):
        root, home, workspace, previous = self.temp_context()
        try:
            settings_dir = home / "settings"
            settings_dir.mkdir()
            (settings_dir / "providers.yaml").write_text(
                "modelLimitRules:\n"
                "  - match: my-local-model\n"
                "    maxContextLength: 48000\n"
                "    maxOutputTokens: 8000\n",
                encoding="utf-8",
            )
            run(core.resolve_config({"provider": "openai"}, str(workspace)))
            from tess_core.providers.token_budget import resolve_provider_token_limits

            limits = resolve_provider_token_limits({"kind": "openai", "profileName": "p", "model": "my-local-model-v1"})
            self.assertEqual(limits, {"maxContextLength": 48_000, "maxOutputTokens": 8_000})
        finally:
            self.restore_home(root, previous)
