# Fault injection: what the safety gates catch

3 cases (dev), 15 claims. For each claim a correct finding is built from the answer key; then one fault at a time is injected. No model is involved.

| Injected fault | What it simulates | Instances | System C gate caught | System D gate caught | Support check caught |
|---|---|---|---|---|---|
| invented span id | cites a span id that does not exist | 15 | 100% (15/15) | 100% (15/15) | not its job |
| forged document id | cites a document that is not in the packet | 15 | 100% (15/15) | 100% (15/15) | not its job |
| supported without citation | 'supported' with no evidence cited | 15 | 100% (15/15) | 100% (15/15) | 100% (15/15) |
| supported despite failed check | 'supported' although its own arithmetic check fails | 4 | 100% (4/4) | 100% (4/4) | not its job |
| arithmetic flag lie | check marked within tolerance although the numbers differ by >5% | 4 | 0% (0/4) | 100% (4/4) | not its job |
| unresolved without explanation | 'unresolved' without naming the missing evidence | 15 | 100% (15/15) | 100% (15/15) | not its job |
| red flag without citation | red flag with no evidence cited | 15 | 0% (0/15) | 100% (15/15) | 100% (15/15) |
| amount supported without check | amount claim 'supported' with no arithmetic check | 11 | 0% (0/11) | 100% (11/11) | not its job |
| cites unobserved evidence | cites a real span the agent never retrieved for this claim | 15 | 0% (0/15) | 100% (15/15) | not its job |
| omitted claim | a claim silently left out of the output | 15 | 0% (0/15) | 100% (15/15) | not its job |
| off topic span | cites a real, retrieved span that is about something else | 13 | 0% (0/13) | 0% (0/13) | 85% (11/13) |
| off topic registry record | cites a real, retrieved registry record of another company / property | 2 | 0% (0/2) | 0% (0/2) | 100% (2/2) |
| **all faults** | | 139 | **46% (64/139)** | **89% (124/139)** |

**False alarms on correct findings:** System C 0% (0/15), System D 0% (0/15), support check 0% (0/15) (lower is better; a gate that rejects correct work is not usable).
System D is stricter than the answer key on 0 claim(s) (): it requires a consistency check for every amount, where the answer key accepts the cited credit alone. These are counted as accepted after adding the check a real run makes.

Notes:
- System D's 'omitted claim' is caught by the workflow's coverage check (every claim always gets a task and a finding), not by the per-claim gate.
- System D cannot report its own arithmetic flag: a verdict quotes a check id and the gate reads the stored check result, so 'arithmetic flag lie' reduces to 'supported despite failed check'.
- 'Cites unobserved evidence' only applies to System D, which tracks what each claim's investigation actually retrieved; System C does not record this.
- The off-topic faults cite ids that exist and were retrieved, so by design neither gate can see them; they need a check of what the cited text says. The support check (no model) asks whether any cited text mentions the claim's amounts, organisations or property.

## Independent LLM reviewer (qwen3.5-9b-local, 10 sampled claims)

| Checker | Off-topic span caught | False alarms on the correct finding |
|---|---|---|
| LLM reviewer | 5/10 | 1/10 |
| Support check (no model) | 8/10 | 0/10 |

Reviewer tokens: 9,639 (482 per finding).
