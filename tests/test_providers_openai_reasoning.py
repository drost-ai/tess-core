from __future__ import annotations

from tests.support.tess_core_case import *

from tess_core_harness.fake_providers.server import openaiChatSseBody
from tests.test_providers_openai_wire import _args, _server


class ReasoningVisibilityTests(unittest.TestCase):
    def test_profile_reasoning_summary_reaches_responses_wire(self):
        server, requests = _server()
        try:
            run(
                core.send_openai_responses_request(
                    _args(
                        server,
                        config={
                            "providerProfile": {"openAiChatReasoningSummary": "auto"}
                        },
                        request={**_args(server)["request"], "effort": "high"},
                    )
                )
            )
        finally:
            server.close()
        self.assertEqual(
            requests[0]["body"]["reasoning"], {"effort": "high", "summary": "auto"}
        )

    def test_no_summary_without_profile_option(self):
        server, requests = _server()
        try:
            run(
                core.send_openai_responses_request(
                    _args(
                        server,
                        request={**_args(server)["request"], "effort": "high"},
                    )
                )
            )
        finally:
            server.close()
        self.assertEqual(requests[0]["body"]["reasoning"], {"effort": "high"})

    def test_chat_reasoning_content_emits_thinking_partials(self):
        chunks = [
            {
                "choices": [
                    {
                        "index": 0,
                        "delta": {"reasoning_content": "Let me think. "},
                        "finish_reason": None,
                    }
                ]
            },
            {
                "choices": [
                    {
                        "index": 0,
                        "delta": {"reasoning_content": "17*23 is 391."},
                        "finish_reason": None,
                    }
                ]
            },
            {
                "choices": [
                    {
                        "index": 0,
                        "delta": {"content": "391"},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {"prompt_tokens": 4, "completion_tokens": 8},
            },
        ]
        script = {
            "chat_completions": [
                {
                    "contentType": "text/event-stream",
                    "rawBody": openaiChatSseBody(chunks),
                }
            ]
        }
        server, _requests = _server(script)
        events: list[tuple[str, dict]] = []
        runtime = {
            "includePartialMessages": True,
            "emitEvent": lambda event, data: events.append((event, data)),
        }
        try:
            response = run(
                core.send_openai_chat_completions_request(_args(server, runtime=runtime))
            )
        finally:
            server.close()
        self.assertEqual(
            response["content"],
            [
                {
                    "type": "text",
                    "text": "391",
                    "provider_metadata": {"reasoning_content": "Let me think. 17*23 is 391."},
                }
            ],
        )
        thinking = [data for event, data in events if event == "message.assistant.thinking.partial"]
        self.assertEqual(len(thinking), 2)
        self.assertEqual(thinking[0]["thinking_delta"], "Let me think. ")
        self.assertEqual(thinking[1]["thinking"], "Let me think. 17*23 is 391.")
        self.assertEqual(thinking[1]["reasoning_kind"], "raw_thinking")

    def test_responses_streamed_and_terminal_reasoning_persists_on_content_blocks(self):
        from tess_core_harness.fake_providers.server import openaiResponsesSseBody

        stream_events = [
            {"type": "response.created", "response": {"id": "resp_r1"}},
            {"type": "response.output_item.added", "item": {"id": "rs_1", "type": "reasoning"}},
            {"type": "response.reasoning_summary_text.delta", "item_id": "rs_1", "delta": "Checking facts. "},
            {"type": "response.reasoning_summary_text.delta", "item_id": "rs_1", "delta": "Confirmed."},
            {"type": "response.output_item.done", "item": {"id": "rs_1", "type": "reasoning", "summary": [{"type": "summary_text", "text": "Checking facts. Confirmed."}]}},
            {"type": "response.output_item.added", "item": {"id": "msg_1", "type": "message", "role": "assistant", "content": []}},
            {"type": "response.output_text.delta", "item_id": "msg_1", "delta": "42"},
            {"type": "response.output_item.done", "item": {"id": "msg_1", "type": "message", "role": "assistant", "content": [{"type": "output_text", "text": "42"}]}},
            {
                "type": "response.completed",
                "response": {
                    "id": "resp_r1",
                    "status": "completed",
                    "output": [
                        {"id": "rs_1", "type": "reasoning", "summary": [{"type": "summary_text", "text": "Checking facts. Confirmed."}]},
                        {"id": "msg_1", "type": "message", "role": "assistant", "content": [{"type": "output_text", "text": "42"}]},
                    ],
                    "usage": {"input_tokens": 5, "output_tokens": 9},
                },
            },
        ]
        server, _requests = _server(
            {"responses": [{"contentType": "text/event-stream", "rawBody": openaiResponsesSseBody(stream_events)}]}
        )
        try:
            response = run(core.send_openai_responses_request(_args(server, runtime={"includePartialMessages": True})))
        finally:
            server.close()
        self.assertEqual(
            response["content"],
            [
                {
                    "type": "text",
                    "text": "42",
                    "provider_metadata": {
                        "reasoning_content": "Checking facts. Confirmed.",
                        "reasoning_kind": "summary",
                    },
                }
            ],
        )

    def test_extract_response_thinking_covers_all_four_provider_shapes(self):
        from tess_core.agent.providers import _extract_response_thinking

        anthropic_blocks = [
            {"type": "thinking", "thinking": "Claude chain", "signature": "sig"},
            {"type": "text", "text": "Answer"},
        ]
        google_blocks = [
            {
                "type": "text",
                "text": "Gemini answer",
                "provider_metadata": {
                    "google_thoughts": [{"type": "thought", "signature": "gsig", "summary": [{"type": "text", "text": "Gemini summary"}]}]
                },
            }
        ]
        chat_tool_blocks = [
            {"type": "tool_use", "id": "c1", "name": "Bash", "input": {}, "provider_metadata": {"reasoning_content": "Kimi step"}},
            {"type": "tool_use", "id": "c2", "name": "Read", "input": {}, "provider_metadata": {"reasoning_content": "Kimi step"}},
        ]
        responses_blocks = [
            {"type": "text", "text": "Done", "provider_metadata": {"reasoning_content": "Codex summary", "reasoning_kind": "summary"}}
        ]
        self.assertEqual(_extract_response_thinking(anthropic_blocks), [{"thinking": "Claude chain", "reasoning_kind": "raw_thinking"}])
        self.assertEqual(_extract_response_thinking(google_blocks), [{"thinking": "Gemini summary", "reasoning_kind": "summary"}])
        self.assertEqual(_extract_response_thinking(chat_tool_blocks), [{"thinking": "Kimi step", "reasoning_kind": "raw_thinking"}])
        self.assertEqual(_extract_response_thinking(responses_blocks), [{"thinking": "Codex summary", "reasoning_kind": "summary"}])



if __name__ == "__main__":
    unittest.main()
