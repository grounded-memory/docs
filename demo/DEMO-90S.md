# Recall Memory: 90-second demo script

One policy line is retracted. The recall cascades through derived memories, re-verification keeps what the source still says, and no stale claims are left.

The terminal is live: [demo_90s.py](demo_90s.py) runs the real packages and starts each scene at the time shown here. Narrate one language per take and use the other for subtitles.

## Before recording

1. Install the packages ([setup](../QUICKSTART.md#setup)) and run `python demo/demo_90s.py --fast` once to confirm that it works.
2. Use a dark terminal, at least 90 columns by 40 rows, with a font of 18 pt or larger.
3. Run `clear`, start recording, then run `python demo/demo_90s.py`. 0:00 is the moment you press Enter.

The script stops with an error if the result differs from this script. Set `NO_COLOR=1` to turn off colors.

## Script

### 0:00–0:10 · Hook

- **Screen:** the title and one line of text.
- **KO:** "원문이 바뀌면, 그 원문으로 만든 AI의 기억은 어떻게 될까요? Recall Memory는 그 기억을 회수합니다."
- **EN:** "When a document changes, what happens to everything your AI learned from it? Recall Memory recalls it."

### 0:10–0:27 · An agent learns from a refund policy

- **Screen:** four policy lines, then seven green `ACTIVE` memories in chains. The blocked claim appears in red.
- **Action:** point to the refund chain, then to `free-returns`.
- **KO:** "에이전트가 환불 규정을 읽고 기억을 만듭니다. 그 기억에서 또 다른 기억이 나옵니다. 원문에 없는 '무료 반품'은 처음부터 거부됩니다."
- **EN:** "An agent reads a refund policy and forms memories, then builds more memories on top. 'Free returns' isn't in the policy, so it never gets in."

### 0:27–0:40 · Ask for evidence

- **Screen:** the agent's answer, the quotes behind it and a green `PASS`.
- **KO:** "답의 근거를 물으면 인용문을 지금의 원문과 다시 대조합니다. 지금은 모두 일치합니다."
- **EN:** "Ask for evidence, and each quote is checked against the source as it is right now. Everything matches."

### 0:40–0:52 · Legal retracts one line

- **Screen:** the retracted line in red, then `Without recall: 3 stale claims still active`.
- **Action:** pause on the number 3.
- **KO:** "법무팀이 한 줄을 철회합니다. 회수하지 않으면 근거를 잃은 기억 세 개가 계속 쓰입니다."
- **EN:** "Legal retracts one line. Without a recall, three memories stay in use with nothing behind them."

### 0:52–1:07 · The retraction cascades

- **Screen:** five memories turn yellow, `RECALLED`. Two stay green.
- **Action:** trace the refund chain from top to bottom, then point to the two green rows.
- **KO:** "이 줄에서 나온 기억 다섯 개를 3단계까지 따라가 모두 회수합니다. 관련 없는 기억 두 개는 그대로입니다."
- **EN:** "Recall Memory follows the line three hops deep and recalls all five memories. The two unrelated ones are untouched."

### 1:07–1:21 · Re-verify

- **Screen:** three rows turn red, `REJECTED`. The two receipt rows return to green.
- **KO:** "이제 다시 검증합니다. 영수증 규정은 4번 줄에 남아 있어 복원되고, 30일 환불 기억은 거부됩니다."
- **EN:** "Now it re-verifies. Line four still requires the receipt, so those come back. The thirty-day memories are rejected."

### 1:21–1:30 · Result

- **Screen:** `0 stale claims left` in green, then the closing line. Hold until the prompt returns.
- **KO:** "낡은 기억 0개. 원문이 바뀌면 기억도 바뀝니다. Recall Memory."
- **EN:** "Zero stale claims left. When the source changes, so does the agent. Recall Memory."

## Accuracy notes

- "Stale" means an active memory whose quote, or an ancestor's quote or status, fails the live check.
- The number 3 is measured: the script retracts the same line in a second store without calling `recall_source`.
- The data is synthetic. Do not present the counts as benchmark results.
- Re-verification finds quotes. Do not say that it proves a claim is true.
