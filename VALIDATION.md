# Release validation

The v0.2.1 Windows executable was tested on copies of every `7xx.cam` save in
the local stock-KTO Falcon BMS 4.38 `Data\Campaign` folder on 2026-08-30. No
installed campaign file was modified; SHA-256 hashes were checked before and
after the regression run. The live `743post.cam`, which contained subsequent
manual edits, was treated as read-only and separately hash-checked.

## Default BLUFOR human-squadron restoration

| Save | BLUFOR teams | Human squadrons targeted | Records modified | Result |
|---|---|---:|---:|---|
| 714post | 1, 2, 3 | 7 | 7 | Pass |
| 715post | 1, 2, 3 | 7 | 7 | Pass |
| 715pre | 1, 2, 3 | 7 | 7 | Pass |
| 717post | 1, 2, 3 | 10 | 10 | Pass |
| 718pre | 1, 2, 3 | 8 | 8 | Pass |
| 736post | 1, 2, 3 | 21 | 19 | Pass |
| 739post | 1, 2 | 4 | 3 | Pass |
| 739pre | 1, 2 | 4 | 3 | Pass |
| 740post | 1, 2 | 4 | 2 | Pass |
| 740pre | 1, 2 | 4 | 4 | Pass |
| 741pre | 1, 2 | 4 | 3 | Pass |
| 743post | 1, 2 | 10 | 8 | Pass |

## Side-selection regression

Using an untouched pre-maintenance copy of `743post`:

| Selection | Selected teams | Human squadrons | Opposing teams | Result |
|---|---|---:|---|---|
| BLUFOR | 1, 2 | 10 | 4 | Pass |
| REDFOR | 4 | 10 | 1, 2 | Pass |
| Both | 1, 2, 4 | 20 | 1, 2, 4 | Pass |

The individual-team selector was then tested against a read-only source copy of
`743post`. The GUI loaded the campaign-defined names for Teams 1–7 and
preselected only BLUFOR Teams 1 and 2.
Source and packaged-executable runs passed with exact selections of Team 4 and
Teams 1+4. Audit reports recorded the exact selected team IDs and derived enemy
teams. The installed source save's SHA-256 remained unchanged.

The packaged executable was also tested with human restoration, enemy-air
stores, and enemy-SAM supply enabled together for each side selection. Enemy
resources followed the selected side's hostile/at-war relationships.

## Safety checks

For every successful edit, the verifier reparsed the rebuilt campaign and
confirmed that:

- every non-target unit record remained byte-identical;
- every non-UNI embedded campaign entry remained byte-identical;
- the campaign posture sections were not touched;
- all source saves in the BMS installation retained their original SHA-256.

Three automated coalition-selection tests also passed with Python's standard
`unittest` runner.

Tested v0.2.1 executable SHA-256:

`9DF1EB2A086BF16AFB7CD60E7B5BD4477DABB2A97705C84F7900E9B37DFECC3E`
