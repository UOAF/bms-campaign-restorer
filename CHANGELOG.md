# Changelog

## v0.2.2

- Keep the campaign-team selector in a fixed-height scroll area so loading a CAM
  does not push the Apply button out of view.
- Document support for Falcon BMS 4.38 Update 2 campaign containers reporting
  version 109 or 110; continue rejecting unknown container versions.

## v0.2.1

- Replace the GUI's fixed BLUFOR/REDFOR choices with one checkbox per campaign
  team.
- Preselect all teams identified as BLUFOR while allowing any exact combination.
- Display each team's campaign-defined name, numeric ID, and affiliation.
- Add `--teams` for exact comma-separated team selection on the command line.
- Retain `--side blufor|redfor|both` as optional coalition shortcuts.

## v0.2.0

- Limit default human-squadron restoration to BLUFOR.
- Add configurable BLUFOR, REDFOR, and both-side selection in the GUI.
- Add `--side blufor|redfor|both` to the command line; the default is BLUFOR.
- Make enemy-air and enemy-SAM restoration relative to the selected side.
- Record resolved coalition teams and selected sides in JSON audit reports.

## v0.1.0

- Initial public release.

