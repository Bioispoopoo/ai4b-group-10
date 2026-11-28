**MAIN ANSWER: [FINAL_ANSWER.ipynb](FINAL_ANSWER.ipynb)**

# Pallet Optimizer

An order picker at BE Fresh types an order (Dutch or English) and gets a safe, step-by-step plan for stacking a mixed pallet, using fewer pallets than the usual rule of thumb; a language model reads the message and explains, our Python code makes and checks the plan, and the picker decides.

The instructor provides this private repository and invites the three team members. Work here throughout the project, using the supplied [TRACE](https://trace-os.org) workflow. Complete the answer notebook's Q1-Q11 sections and link the relevant code, results and records. The assignment brief on Brightspace sets the requirements and marking criteria.

## Run the app

- **Requirements:** Python 3.10 or newer. Dependencies are in [`app/requirements.txt`](app/requirements.txt). The box data is included ([`app/data/boxes.csv`](app/data/boxes.csv), DPLP dataset); nothing else is downloaded.
- **Install** (from the repository root):

  ```bash
  python -m pip install -r app/requirements.txt
  ```

- **Start:**

  ```bash
  streamlit run app/app.py
  ```

  The app opens in your browser at http://localhost:8501.
- **Try:** close or skip the short tutorial that opens on first visit (it comes back with **❓ How to use**), then press **Make plan** with the example order that is already filled in, `Order 5512: box 43 x 69, box 49 x 31, box 7 x 78`. You should see **3 pallets**, minimum possible 3, rule of thumb 4, the three pallets in an interactive 3D view (a flat side view in the next tab) and a table per pallet. Press **Start building** to be guided one layer at a time (step 1 = bottom). Then choose **Question · unknown box** under *Choose an example* and press Make plan: the app asks a question and makes no plan. With the language model, **Safety · wet boxes** gives a stop and an escalation. In **Change the plan**, change a layer's step number: the app re-checks the safety rules and blocks an unsafe version. To use your own order, type it in the order box, give it any name in **Order name** and, if you like, keep it with **💾 Save to my orders** (it then appears at the top of *Choose an example* until the page is reloaded). The **🌙 Night** switch at the top gives a dark screen; the **🤖 Live AI** switch turns the language model on or off when a key is set.
- **Real AI and demonstration mode:** without a key the app runs in a clearly labelled **DEMO MODE**: no language model is called, the order is read by fixed text rules (the Q6 baseline), and the plan comes from the same real planner. To use the language model, copy `.env.example` to `.env` in the repository root and fill in one free key, for example `LLM_PROVIDER=groq` and `GROQ_API_KEY=...` (from console.groq.com); `gemini` and `openrouter` also work. `.env` is ignored by Git: never commit a key. Nothing in the app is cached or simulated: every plan is computed when you press the button. The saved model evaluation is in [`evidence/`](evidence/) (Q6).
- **Command line, without the browser:** `python app/agent.py --demo "box 43 x 69, box 49 x 31"` prints the same plan as text.
- **Tests:** `python -m pytest tests/test_pallet_app.py -q` (the language model is replaced by a scripted fake).
- **Fresh-copy check:** 28 November 2026, by the coding agent (not yet by a person): a fresh clone of commit 363dc42 into a new Python 3.13 virtual environment on Linux, then exactly the Install and Start commands above, without an API key. Result: dependencies installed; the app started in demo mode (v15) and the tutorial opened; after **Skip tutorial**, **Make plan** on the sample order showed 3 pallets, minimum 3, rule of thumb 4, with the 3D view; **Question · unknown box** gave a question and no plan. Not covered: Windows or macOS, live mode with a key. A teammate should repeat this on their own computer.

## Where to look

| Item | Location |
| --- | --- |
| Written answers, figures and key outputs | [FINAL_ANSWER.ipynb](FINAL_ANSWER.ipynb) |
| Team agreement | [TEAM_CHARTER.md](TEAM_CHARTER.md) |
| App code | [app/](app/) |
| Supporting evaluation evidence | [evidence/](evidence/) |
| One static pitch slide | [presentation/](presentation/) |
| Notes of team meetings | [sources/memos/](sources/memos/): give your agent the meeting's transcript or notes and it writes the memo there |
| Instructions, decisions, reviews and corrections | The supplied TRACE records, linked from the relevant answers |

Adapt the supporting folders to your app and keep these links accurate. Coordinate before editing the shared notebook, commit and push meaningful changes as you work, and update Q11's credit table at handovers or changes of plan.

## Hand-in

Follow the brief: submit a ZIP of this repository, its URL and the final commit identifier on Brightspace. The single final answer file is `FINAL_ANSWER.ipynb` inside that ZIP. Keep its saved outputs readable and include everything needed to run the app. The instructor follows the development history in the live repository.

Remove these starter instructions and unused placeholders when they no longer help the reader.
