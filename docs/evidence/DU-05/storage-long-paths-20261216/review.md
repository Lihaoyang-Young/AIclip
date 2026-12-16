# Independent review status

Independent Reviewer has NOT executed this repair. This file is a Developer
handoff, not R1/R2 approval.

Reviewer should read DU-05, PRD R004/R006/R014 and ACCEPTANCE G-01..08;
compare baseline `5fbdd26774ea6bf8f42df3e1059464762c1ad30e` to the delivered
commit, inspect raw red/green/JUnit reports and run the reproducible commands.

Check in particular:

- `_io_path` is used only at storage I/O boundaries, never to weaken containment.
- Windows drive/UNC/already-prefixed forms, >300-character target paths and
  temporary-only MAX_PATH crossings; no target layout/key/root shortening.
- No replace in immutable publication. Concurrent different payloads have one
  winner; same payload replay returns False. Old successful bytes survive
  all injected pre-publication failures and staging is cleaned.
- ADS/traversal/non-clean keys rejected; actual Windows junction escapes
  rejected and internal aliases work. Symlink cases did NOT run successfully:
  OS privilege denied (WinError 1314); POSIX-host checks are also unexecuted.
- Existing DU02 backup fails on long review roots in unchanged SQLite code;
  longer-than-original review roots reveal unchanged media consumer I/O
  limitations. Neither is to be signed off as fixed.
- Compare all 43 original failed nodes individually, rather than declaring
  all old 500s one cause.

No DU-05/R2 or Human Checkpoint approval is claimed.
