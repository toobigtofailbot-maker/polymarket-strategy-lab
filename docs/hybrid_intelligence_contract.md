# Hybrid Intelligence Contract (S10-XL-OPERATIONAL-CLOSURE-02)

This is the one home of the question which work goes to the ChatGPT plan, which to the small local model and which to neither, and of the room each may take on the host.
Rules of the parts stay where they are: [paper system](autonomous_paper_system_contract.md), [specialists](hermes_delegated_specialists_contract.md), [conversation](control_center_chat_contract.md).

## 1. The rule

**Every judgment that can change a result belongs to the ChatGPT plan or waits for it.** The local model only words figures that a program has counted. Numbers, limits, tests and simulated orders come from native code.
A stronger local model changes nothing here: a new route needs a decision of the owner and its own package.

## 2. Who does what

| Work | Done by | When it is not available |
|---|---|---|
| Finding markets and ideas (SCOUT, RESEARCHER) | ChatGPT plan | waits |
| Forecast and falsification (FORECASTER, FALSIFIER) | ChatGPT plan | waits; without a forecast there is no entry |
| Relations of markets, wallet evidence, execution economics (RELATIONS, WALLET, EXECUTION) | ChatGPT plan | waits |
| Learning, change of strategy, proposed improvements (LEARNING, IMPROVEMENT, IMPROVEMENT_REVIEWER) | ChatGPT plan | waits |
| Conversation with the owner | ChatGPT plan | the page says that it is off or waits |
| Choice of markets to record, fees, sizes, limits, simulated fills, settlement, backtests, checks of evidence | native code | the part stops with its code |
| Host telemetry, states, counts, checksums, release checks | native code | shown as not known |
| Words for host figures and service states | local model, checked by code | no new note; the figures stand on the page anyway |

**Waiting.** `models` gives open tasks back unasked as `DROPPED` with the reason. `step` makes them again later with fresh evidence. Nothing goes to another model, and an old question is not answered with old evidence.

**What the local model never gets:** a market, a price, a forecast, an idea, a source text, a trade or a result of one. Its note has the authority `WORDS_ONLY`. It lies outside the state of the paper system, and only the page reads it.
So it cannot reject an idea, leave out evidence or shorten what a role sees; the roles keep reading the originals.

## 3. The note

`tools/deployment/run_local_notes.py`, four times a day beside the hours of the research cycle:

1. It counts the figures itself from the host telemetry and the status file. Telemetry older than 15 minutes gives no note; of a status file older than 3 minutes only that is told: memory, CPU, disk, swap, states of the services, numbers of cycles and segments.
2. The model gets each figure with a name and returns sentences that name their figures.
3. A sentence is kept only when it says one to three of the figures it names, one after the other, each with all its words, numbers and units in their order. Between them stand only a few words that join (`JOIN` in the program: the, is, are, has, with, and their like). So a changed order,
   a part left away and every other word, state, sign, amount, trade, link or judgment take it out. A true sentence in other words is left out too. The page still shows the figures beside every sentence.
4. `state.json` holds the last note, how many sentences were left out and how the last 30 tries ended.

**The model unit** has a system user of its own, no network, no tool and no access to the data and settings of the bot. It answers one question at a time on a local socket. Its files are checked against `SHA256SUMS` before each start.
It starts only with the job and ends with it, so between two notes it takes no memory. The idle option of the server is not used, because a memory error is reported for it.

## 4. Room on the host

Order: native work, then the ChatGPT plan, then the local model.

| Before and during a note | Limit | Else |
|---|---|---|
| Research cycle and source broker | neither runs | `NATIVE_WORK_RUNS` |
| Task of a role pair of the ChatGPT plan | none running | `PREMIUM_WORK_RUNS` |
| Memory free beside the model | 4 GiB | `TOO_LITTLE_FREE_MEMORY` |
| Memory pressure, 10 seconds | 1 percent | `MEMORY_PRESSURE` |
| CPU pressure, 10 seconds, only before the start | 40 percent | `CPU_PRESSURE` |

The model unit looks at host, memory and native work before its program starts. It has no access to the state of the plan; the job looks at that as soon as the model begins to load, and ends it then. While the model loads or answers, the job
looks every two seconds; when a limit is broken it drops the answer, the job ends, and systemd ends the model. Loading may take 180 seconds and one answer 240. A cycle of the paper system itself runs inside its lasting service `polymarket-autonomous-step`, so it is seen only through memory and CPU pressure; the idle weight gives it the processor first. A question in the chat window is not seen: its answer is made at OpenAI and needs
almost nothing here. Beside the other parts of the bot the model gets only processor time that they do not want, and the least disk time; programs outside `polymarket.slice` share with it as usual. It may not swap, and it is the first program that
the kernel ends when memory runs out. Its files are read into memory of its own (`--load-mode dio`, past the file cache), so that the free memory of the host counts them. With the ordinary load the file cache fills the 8 GiB of the unit after each cold start, and the program took that for native work in need and wrote nothing (measured on 2026-12-29; now 6.8 GiB at most). A dropped note is a normal end and is not repeated before the next time.

### Measured, host with 6 processors and 15.62 GiB

| State | Memory used without the model | With the model | CPU |
|---|---|---|---|
| Idle, 8,129 minutes from 23 to 28 December 2026 | 0.49 GiB middle, 0.90 at most | 7.31 GiB | load 0.06 (95 %) without |
| Normal work, 186 minutes | 2.13 GiB middle, 2.35 at most | not measured together: a note does not start or go on then | 36 percent middle, 56 at most |
| Busy, made: 4 processes at full load | 0.60 GiB | 7.32 GiB, the model goes on | CPU pressure 13 percent with the model |
| Stress, made: a program takes 5.5 GiB | 6.12 GiB | the model is ended when less than 4 GiB stay free, 7.1 seconds after that program began | memory pressure 1.3 percent |

The model ended 0.1 seconds after native work began. It is ended with SIGKILL: with a normal signal the program first finished the piece it worked on and kept all its memory for up to ten seconds. In these tests nothing was swapped in and no program was ended for want of memory.
A real note took 82 seconds, 14 of them for loading, with 6.76 GiB at most. With 5 threads native work kept 97 to 100 percent of its speed beside this model. With 6 threads it kept as much, but the model read more slowly as soon as one other process worked, so 5 are set.

**What follows for the limits.** The research slice keeps 400 percent CPU, 6 GiB soft and 8 GiB hard: native work needed 2.35 GiB at most in normal use, and 1.6 GiB at most in one research cycle.
The model lies outside that slice, in `polymarket-local.slice` with idle weight. Inside it, a model of 6.8 GiB would pass the soft limit and push pages of the native programs to disk. Its own hard limit is 8 GiB.
Before a paper run 40 GiB of the disk must be free, in place of 70 GiB: two releases and a full paper run of 10 GiB need about 27 GiB. The check of the whole disk (70 GiB in size) stays.

### Models compared

36 frozen technical tasks with known answers; one model at a time, no network, no swap. Precision counts an answer as right only when every field is right.

| Model | Right | Memory, peak | Load | Middle / slow answer (95 %) | Reads / writes, tokens per second |
|---|---|---|---|---|---|
| K2-Horizon-7B Q8 | 29 | 9.65 GiB | 24 s | 19 / 27 s | 15 / 4.2 |
| **K2-Horizon-7B Q5_K_M** | **28** | **6.76 GiB** | **15 s** | **18 / 24 s** | **16 / 5.1** |
| Gemma 4-12B IT Q5_K_M | 27 | 8.59 GiB | 20 s | 36 / 53 s | 10 / 3.2 |
| Qwen3.5-9B Q6_K | 25 | 7.32 GiB | 15 s | 21 / 28 s | 15 / 5.0 |
| Qwen3.6-35B-A3B IQ2_M | 24 | 11.08 GiB | 39 s | 14 / 21 s | 24 / 8.2 |
| Qwen3-14B Q4_K_M | 23 | 9.16 GiB | 31 s | 26 / 45 s | 13 / 3.6 |
| GPT-OSS-20B MXFP4 | 20 | 11.57 GiB | 37 s | 13 / 16 s | 24 / 9.7 |
| Ling-3.0-tiny Q6_K | 16 | 7.61 GiB | 16 s | 6 / 8 s | 60 / 17 |
| Qwen3-4B Q4_K_M | 15 | 3.02 GiB | 9 s | 8 / 15 s | 46 / 10.5 |
| Qwen3.8-27B Q2_K_XL, 12 tasks only | 8 of 12 | 9.57 GiB | 28 s | 83 / 107 s | 5 / 1.1 |
| K2-Horizon-7B Q6_K | 29 | 7.63 GiB | 13 s | 18 / 24 s | 15 / 5.2 |
| gemma-4-26b-a4b IQ3_S | 28 | 13.00 GiB | 35 s | 16 / 23 s | 25 / 7.3 |
| Qwen3.6-35B-A3B IQ2_XXS | 26 | 10.37 GiB | 30 s | 13 / 21 s | 24 / 8.1 |
| Gemma 4-12B IT Q4_0, from training for this size | 25 | 9.97 GiB | 48 s | 31 / 45 s | 12 / 3.8 |
| Qwen3.5-9B Q5_K_M | 23 | 6.50 GiB | 14 s | 21 / 30 s | 16 / 5.0 |
| Ling-3.0-tiny Q5_K_M, 6 tasks only | 1 of 6 | 5.45 GiB | 22 s | 5 / 6 s | 67 / 18 |

**Choice: K2-Horizon-7B Q5_K_M.** One right answer more of the larger files (Q6_K, Q8) is no difference that 36 tasks can show, and they need 0.9 and 2.9 GiB more. It is the smallest file with 28 or more. No model above 11 GiB fits beside native work:
during the largest runs up to 176 MiB of other programs moved to disk. All model files were measured with the same program, one after the other, and removed again. Unloading took 0.4 to 1.4 seconds.

## 5. Tests

| Check | Where |
|---|---|
| The gate refuses for each reason of section 4, also when the host cannot be read; the needed room cannot be set to zero | `tests/deployment/test_local_notes.py` |
| A sentence that changes, leaves away, reorders or adds anything but a joining word is left out | the same |
| Loading and answer end for native work, for the plan and for memory, and after their time | the same |
| The model gets no market, amount, forecast or old state; no other program names the note | the same |
| The page refuses a changed note and keeps the earlier one apart from a failed try | the same |
