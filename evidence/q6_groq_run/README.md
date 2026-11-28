# Second Q6 run with another model (Groq, gpt-oss-120b)

Run 28 November 2026 (15:56 to 16:37) by Chris, with `openai/gpt-oss-120b` through Groq's free API, using the same AI instructions (system prompt) and the same orders 3000-3029 as the main run.

Differences from the main run (`evidence/q6_raw_test.jsonl`, gemini-3.5-flash):
- The 24 test messages are an **earlier version** of the test set (`agent_cases_used.json` in this folder); the main run uses the later version in `app/data/agent_cases.json`. The message results of the two runs are therefore not directly comparable.
- Groq's free daily limit stopped the order test after **23 of 30 orders**.

Results (rebuilt from `q6_raw_test.jsonl` with `app/q6_llm_eval.py --rebuild`):
- Messages: 22 of 24 correct (rules: 18 of 24). Both errors came from the Dutch word "dozen" (boxes), read as the English "dozen" (12): T03 asked "25 boxes or 25 dozen?", T11 planned 144 boxes instead of 12.
- Model without tool: every reply was **empty** for all 23 orders, so no usable plan. Most likely the model spent its whole answer on internal reasoning (not verified: the reply length limit was not logged).
- Model with tool: the exact order passed in 23 of 23, all 23 plans safe; 6.65 pallets per order against 10.17 for the rule of thumb (minimum 5.83).
