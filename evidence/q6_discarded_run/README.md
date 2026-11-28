# Discarded first run of the Q6 test (kept for transparency)

Run 27 November 2026, 23:46, model `gemini-3.5-flash`. Google AI Studio was switching the key from the free tier to billing while it ran, so 7 of the 24 messages (T05, T07-T12) failed with **HTTP 402 (payment required)** before the model answered. These are API errors, not model answers, and counting them as wrong answers would misreport the agent. The whole test was therefore run again once billing was active (28 November 2026, 00:12); that run, with no API errors, is the one reported in Q6 (`evidence/q6_agent_test.csv`, `q6_planning_test.csv`, `q6_raw_test.jsonl`).

On the 17 messages that did get an answer, this run gave the same actions as the reported run. An earlier attempt with `gemini-3.8-flash` stopped at message 8 on that model's free-tier limit (20 requests per day) and its partial output was deleted.
