# Workflow log

Append dated notes describing the question, work performed, checks, limitations and next steps.

## 2026-11-27: Q6 code restored, Q7 app built (agent claude-opus-5-5)

- Asked: work on Q6 and Q7 using the course slides (S01-S07) and the team's Q6 code (supplied as one combined file, Q6_all_code.py).
- Done: split the combined file back into app/pallet.py, app/agent.py and app/q6_llm_eval.py unchanged; recreated app/data/agent_cases.json (the original was never committed); built the Streamlit app app/app.py; README Run the app; Q7 answer and two input-handling cells in FINAL_ANSWER.ipynb; tests/test_pallet_app.py.
- Checked: the restored planner reproduces the notebook's saved Q6 numbers exactly (5.565 vs 8.15 pallets, 2% crushed, 60% at minimum); notebook executes top to bottom; 6 tests pass; app driven in Chromium (plan, unknown box, unsafe manual edit blocked).
- Limits: no API key, so the live model was not run (Q6 «…» numbers still open); the recreated test messages give rules 17 of 24, not the 18 the draft said; README fresh-copy check not yet done by a teammate.

## 2026-11-27: Q7 live-mode check and fresh-copy check (agent claude-opus-5-5)

- Live mode (gemini-3.5-flash): five example messages correct in the browser; found the model claims "escalated to the shift lead" although the app contacts nobody; app now records the escalation and warns the picker. Rechecked in the browser.
- Fresh-copy check of README Run the app: clean clone of 80b6104, new venv, install, start, sample task gives 3 pallets as the README says. Agent check only; a person should repeat it.

## 2026-11-28 (night): Q6 results, Q8 groundwork, Q1-Q5, Q9, Q10 drafts (agent claude-opus-5-5)

- Q6: clean run with gemini-3.5-flash (agent 24/24, rules 17/24; tool 30/30, 6.40 vs 9.73 pallets; model alone 29/30 safe). First run discarded for HTTP 402 errors during the billing switch; kept in evidence/q6_discarded_run/.
- Q8: protocol and criteria set before user tests; ordinary-assistant run (plain chatbot 28/30 safe, 6.36 vs our 6.46 pallets, better on 3 orders; longer search reaches those). No user test run: placeholders.
- Q1-Q5 copied verbatim from the team's Word file with open points; Q5 EDA cell added. Q9 draft (248 words, needs S08-S10 check). Q10 slide generated from evidence/.
- Not done: user tests, teammate reviews, Q11, trace records (need the requester's name).
