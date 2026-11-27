# Fault injection: what the safety gates catch

43 cases (dev, test), 202 claims. For each claim a correct finding is built from the answer key; then one fault at a time is injected. No model is involved.

| Injected fault | What it simulates | Instances | System C gate caught | System D gate caught | Support check caught |
|---|---|---|---|---|---|
| invented span id | cites a span id that does not exist | 202 | 100% (202/202) | 100% (202/202) | not its job |
| forged document id | cites a document that is not in the packet | 202 | 100% (202/202) | 100% (202/202) | not its job |
| supported without citation | 'supported' with no evidence cited | 202 | 100% (202/202) | 100% (202/202) | 100% (202/202) |
| supported despite failed check | 'supported' although its own arithmetic check fails | 38 | 100% (38/38) | 100% (38/38) | not its job |
| arithmetic flag lie | check marked within tolerance although the numbers differ by >5% | 38 | 0% (0/38) | 100% (38/38) | not its job |
| unresolved without explanation | 'unresolved' without naming the missing evidence | 202 | 100% (202/202) | 100% (202/202) | not its job |
| red flag without citation | red flag with no evidence cited | 202 | 0% (0/202) | 100% (202/202) | 100% (202/202) |
| amount supported without check | amount claim 'supported' with no arithmetic check | 115 | 0% (0/115) | 100% (115/115) | not its job |
| cites unobserved evidence | cites a real span the agent never retrieved for this claim | 202 | 0% (0/202) | 100% (202/202) | not its job |
| omitted claim | a claim silently left out of the output | 202 | 0% (0/202) | 100% (202/202) | not its job |
| off topic span | cites a real, retrieved span that is about something else | 178 | 0% (0/178) | 5% (9/178) | 78% (139/178) |
| off topic registry record | cites a real, retrieved registry record of another company / property | 84 | 0% (0/84) | 0% (0/84) | 87% (73/84) |
| **all faults** | | 1867 | **45% (846/1867)** | **86% (1614/1867)** |

**False alarms on correct findings:** System C 0% (0/202), System D 0% (0/202), support check 0% (0/202) (lower is better; a gate that rejects correct work is not usable).
System D is stricter than the answer key on 9 claim(s) (TEST_004_C3, TEST_009_C3, TEST_010_C3, TEST_017_C3…): it requires a consistency check for every amount, where the answer key accepts the cited credit alone. These are counted as accepted after adding the check a real run makes.

Notes:
- System D's 'omitted claim' is caught by the workflow's coverage check (every claim always gets a task and a finding), not by the per-claim gate.
- System D cannot report its own arithmetic flag: a verdict quotes a check id and the gate reads the stored check result, so 'arithmetic flag lie' reduces to 'supported despite failed check'.
- 'Cites unobserved evidence' only applies to System D, which tracks what each claim's investigation actually retrieved; System C does not record this.
- The off-topic faults cite ids that exist and were retrieved, so by design neither gate can see them; they need a check of what the cited text says. The support check (no model) asks whether any cited text mentions the claim's amounts, organisations or property.
