# Increment: actual process and test-consumer boundaries

First full matrix retained: default 10 failed, equal-length 12 failed,
deeper 63 failed. It is NOT accepted as a successful recovery.

CALLER-LP-04: real `NotADirectoryError [WinError 267]` at CreateProcess `cwd`
with extended/too-long temp directory, captured in `trace-export-first.log`.
CALLER-LP-05: real FFmpeg concat failure `Impossible to open '\\0001.mov'`
when its manifest URL has the Windows extended namespace. Captured in the
first default root log. These were introduced/exposed by propagating native
names into process/URL syntax; native filesystem and process syntax differ.

Repair: typed FFmpeg file operands use equivalent normal absolute slash paths;
concat can then resolve its relative entries. Renderers do not need cwd.
Subtitle filename is escaped for FFmpeg's option and filtergraph parsers,
not shell quoting. No global chdir, scratch-root relocation, basename/root
shortening or timeout change. Real deep export and legacy editor tests verify.

CALLER-LP-06: deeper tests' OWN glob/is_file/SQLite/corruption-fixture consumers
also use raw operands. `fixture-false-missing-first.json` shows a valid
13,080-byte cache after API 200 while the ordinary test Path says absent.
Workflow selection is waiting_approval but the test's recursive glob misses
existing analysis_meta.json (StopIteration). These are not product failures.

To retain the SAME full test collection under the original deeper root, permit
only local native I/O adaptation in existing test fixture helpers/corruption
inputs/restore connections. Do NOT change pytest tmp_path/configured roots,
global pathlib behavior, expected values, assertions, IDs or timeouts.
Snapshot comparison of original/current assertion AST must remain identical
except the explicitly recorded namespace-equivalence comparison below.
These adaptations must not mask any production input: all product settings,
logical roots, public responses and media/owner routes stay as before.

Also test actual deep orphan reclamation using independent native inspection,
so a false ordinary `exists()==False` cannot fake cleanup or fencing success.
Preserve the first fixture failures and their actual native file sizes.

Unicode/long-relative SR-STOR-01/02 remain assigned to the other Developer;
the shared helper interface is io_path(path, *, force_extended=False),
windows_io_name(value, *, force_extended=False), comparison_path(path).
This branch preserves those current semantics pending coordinated merge.

After Unicode integration, deep root produces negative padding in the original
238-code-point fixture. Keep exact 238/288 fixture on short roots; on deeper
roots construct a LONGER (never shorter) path under the SAME tmp_path,
require >=238 code points / >=288 UTF-16 units and identical 50-unit astral
gap and per-component <=255. Original short-root exact threshold vectors stay.
This is a test portability increment, not a new Unicode production fix.

Proxy producer path-parent equality now normalizes only equivalent extended
prefixes on BOTH sides after resolve(), mirroring storage containment.
It still compares the same project-specific parent and does not allow any
other directory. All other original assertions remain byte-equivalent AST.
