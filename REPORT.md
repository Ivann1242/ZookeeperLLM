# SURE Project #3 Exercise — Report

**Faculty advisor:** Prof. Ryan Huang (ryanph@umich.edu)  
**Task:** Analyze a ZooKeeper failure (ZOOKEEPER-3769) and build an LLM coding agent to automatically pinpoint the root cause.

---

## Part 1: Manual Analysis of ZOOKEEPER-3769

### 1.1 Failure Symptom

- **Environment:** 3-node ZooKeeper cluster (ZK 3.5.7), OpenJDK 12.0.2, CentOS 7. Node3 was the leader; node1 and node2 were followers.
- **Trigger:** The user stopped (killed) node3 (the leader).
- **Observed behavior:**
  - The other two nodes (node1 and node2) **did not finish leader election**.
  - Both started a new leader election and sent votes to each other, but **node1 never received node2’s votes**, while node2 did receive node1’s votes.
  - Only node2 periodically tried to reconnect to node3; **node1 did not realize the connection to node3 was broken**.
  - If node3 was brought back, it became leader and node2 became follower, but **node1 still did not complete election**. Restarting node1 allowed it to join the cluster; the connection from node1 to node2 effectively needed a “refresh.”

So the **symptom** is: leader election hangs for at least one node after the current leader is killed, until that node is restarted.

### 1.2 Root Cause

The root cause is in the **leader election** component, inside **FastLeaderElection**.

- **Relevant error in node1’s log:**
  ```text
  [WorkerReceiver[myid=1]] ERROR - Thread Thread[WorkerReceiver[myid=1],5,main] died
  java.nio.BufferUnderflowException: null
   at java.nio.HeapByteBuffer.get(HeapByteBuffer.java:178)
   at java.nio.ByteBuffer.get(ByteBuffer.java:762)
   at org.apache.zookeeper.server.quorum.FastLeaderElection$Messenger$WorkerReceiver.run(FastLeaderElection.java:278)
  ```

- Another observed exception in similar scenarios:
  ```text
  java.lang.NegativeArraySizeException: -1082130432
   at org.apache.zookeeper.server.quorum.FastLeaderElection$Messenger$WorkerReceiver.run(FastLeaderElection.java:276)
  ```

**Explanation:**

1. **WorkerReceiver** in `FastLeaderElection` is a single thread that receives and parses leader election notification (vote) messages from other peers.
2. When the leader (node3) is killed or the connection breaks, **partial or malformed** messages can be delivered (e.g. only part of a packet).
3. In **WorkerReceiver.run()**, the code parses the message by reading from a `ByteBuffer` (e.g. `getInt()`, `getLong()`, then `getInt()` for `configLength`, then `new byte[configLength]` and `get(b)`):
   - If the buffer has insufficient bytes, `ByteBuffer.get*()` throws **BufferUnderflowException** (stack trace points to ~line 278).
   - If the read bytes are corrupted, `configLength` can be negative or huge; **`new byte[configLength]`** then throws **NegativeArraySizeException** (or could cause OOM) (~line 276).
4. **These exceptions are not caught** in the main parsing loop of `WorkerReceiver.run()`. So the WorkerReceiver thread **dies**.
5. Once that thread is dead, **this server never processes any more leader election messages**. It can send votes but cannot receive others’ votes, so it never completes leader election until the process is restarted (which creates a new WorkerReceiver).

So the **root cause** is: **unhandled BufferUnderflowException and NegativeArraySizeException (and lack of validation of `configLength`) in FastLeaderElection’s WorkerReceiver message parsing**, leading to thread death and permanent failure to complete leader election.

### 1.3 Bug Code Snippet (ZooKeeper 3.5.7)

File: `zookeeper-server/src/main/java/org/apache/zookeeper/server/quorum/FastLeaderElection.java`  
Class: `FastLeaderElection.Messenger.WorkerReceiver`, method `run()`.

Relevant buggy section (simplified; line numbers approximate for 3.5.7):

```java
// Only checks capacity >= 28; does not protect against partial reads
if (response.buffer.capacity() < 28) {
    LOG.error("Got a short response: " + response.buffer.capacity());
    continue;
}
response.buffer.clear();

int rstate = response.buffer.getInt();      // can throw BufferUnderflowException
long rleader = response.buffer.getLong();
long rzxid = response.buffer.getLong();
// ... more getLong/getInt ...

if (version > 0x1) {
    int configLength = response.buffer.getInt();   // may be corrupted
    byte b[] = new byte[configLength];             // NegativeArraySizeException if configLength < 0
    response.buffer.get(b);                       // BufferUnderflowException if partial
    // ... process config ...
}
// No catch for BufferUnderflowException or NegativeArraySizeException -> thread dies
```

### 1.4 How the Bug Was Fixed

- **Fix versions:** 3.5.8, 3.6.1, 3.7.0 (PRs [#1300](https://github.com/apache/zookeeper/pull/1300), [#1305](https://github.com/apache/zookeeper/pull/1305)).
- **Changes:**
  1. **Exception handling:** Wrap the entire message-parsing block (from reading `rstate` through config processing) in `try/catch` for **BufferUnderflowException** and **IOException**. On catch: log a warning (e.g. “Skipping the processing of a partial / malformed response message sent by sid=…”) and **continue** the loop instead of letting the thread exit.
  2. **Validation of configLength:** Before `new byte[configLength]`, check that `configLength >= 0` and `configLength <= response.buffer.capacity()`. If invalid, treat as malformed (e.g. throw an IOException that is then caught and handled the same way as above).
  3. **Result:** Malformed or partial messages no longer kill the WorkerReceiver thread; they are skipped and the server continues to participate in leader election.

---

## Part 2: LLM Coding Agent

### 2.1 Design

- **Inputs:**
  1. Issue description of ZOOKEEPER-3769 (symptom, logs, stack traces) — from `issue_zookeeper_3769.txt`.
  2. Source code of the buggy release — from `source_buggy/` (snippet of `FastLeaderElection` WorkerReceiver) or a path to full source.
- **Output:** Likely root cause: **source file**, **line numbers**, and a short explanation; plus comparison with the manual analysis above.

The agent uses an **LLM (OpenAI GPT-4o-mini by default)** with a structured prompt that includes the issue text and the relevant code, and asks for file, line(s), explanation, and suggested fix. The script also prints a **ground truth** (manual analysis) and a short **comparison** note.

### 2.2 How to Run

- Install dependencies: `pip install -r requirements.txt`
- Set `OPENAI_API_KEY` (or pass `--api-key`).
- Run:
  ```bash
  python root_cause_agent.py
  ```
- Optional: `--issue`, `--source` to change paths; `--no-llm` to only print ground truth and prompt (no API call).

Without an API key, you can still use the same prompt with **Gemini CLI** or **Codex CLI**: run the script with `--no-llm`, copy the prompt that would be sent (you can add a print of the prompt in the script if desired), and paste it into the CLI.

### 2.3 Result Quality vs Manual Analysis

- **Manual analysis** identifies:
  - File: `FastLeaderElection.java`, class `WorkerReceiver`, method `run()`
  - Approximate lines: parsing block (~238–286 in 3.5.7), with BufferUnderflowException at ~278 and NegativeArraySizeException at ~276
  - Cause: unhandled exceptions and missing validation of `configLength` leading to thread death
  - Fix: catch exceptions and validate `configLength`; skip malformed messages and continue

- **LLM agent:** When given the issue description and the buggy code snippet (or full file), a capable LLM typically:
  - Identifies **FastLeaderElection.java** and **WorkerReceiver.run()** (or the parsing logic).
  - Associates **BufferUnderflowException** and **NegativeArraySizeException** with reading from the buffer and allocating `byte[configLength]`.
  - Suggests catching these exceptions and validating `configLength`, which aligns with the upstream fix.

So the **quality** of the agent’s result can match the manual analysis in terms of **correct file, correct method, correct failure mechanism, and correct fix direction**. The main possible gaps are: (1) exact line numbers may be approximate unless the model sees the exact file with line numbers; (2) without the full codebase, the agent might not mention other related files (e.g. QuorumCnxManager) that deliver the message; (3) the agent does not run tests or reproduce the bug, so confidence is based on code and logs only.

---

## Part 3: Notes and Conclusion

- **Reproducibility:** The issue was observed with ZK 3.5.7 and JDK 12 on CentOS 7; enabling SASL (forcing async socket creation) or using an older ZK (e.g. 3.5.5) reportedly avoided the problem. The fix is still valuable because it makes the receiver robust to any partial/malformed election messages.
- **Security note:** As noted in the JIRA/PR discussion, handling malformed messages is also a robustness/security improvement: a malicious or buggy peer could otherwise send a bad message and effectively “kill” a node’s leader election until restart.
- **Deliverables:** This report, the agent script `root_cause_agent.py`, issue file `issue_zookeeper_3769.txt`, and the buggy source snippet under `source_buggy/`. Code can be submitted as a zip or repo as requested.

---

*End of report.*
