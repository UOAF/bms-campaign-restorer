# Release validation

The v0.1.0 Windows executable was tested on copies of every `7xx.cam` save in
the local stock-KTO Falcon BMS 4.38 `Data\Campaign` folder on 2026-08-09.
No installed campaign file was modified; their SHA-256 hashes were checked
before and after the test.

## Default human-squadron restoration

| Save | Campaign version | Human squadrons targeted | Records modified | Result |
|---|---:|---:|---:|---|
| 714post | 109 | 15 | 15 | Pass |
| 715post | 109 | 15 | 15 | Pass |
| 715pre | 109 | 15 | 15 | Pass |
| 717post | 109 | 13 | 13 | Pass |
| 718pre | 109 | 11 | 11 | Pass |
| 736post | 110 | 47 | 44 | Pass |
| 739post | 109 | 4 | 3 | Pass |
| 739pre | 109 | 4 | 3 | Pass |
| 740post | 109 | 4 | 0 (already restored) | Pass |
| 740pre | 109 | 4 | 4 | Pass |

## All restoration options

The packaged executable was also tested with human restoration, enemy-air
stores, and enemy-SAM supply enabled together on `714post`, `736post`, and
`740pre`. All three passed the tool's structural and byte-preservation checks.

For every successful edit, the verifier reparsed the rebuilt campaign and
confirmed that all non-target unit records and every non-UNI embedded campaign
entry remained byte-identical.

Tested executable SHA-256:

`CDB1B67D2AE1BA971452AFDD3DFB73AE736B9B7791D57420361D56A8A887AC5B`
